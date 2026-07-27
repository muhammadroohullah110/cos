"""Dashboard: FastAPI + WebSocket, the product's main surface.

The scrape engine is synchronous (Playwright drives a real browser and wants
its own thread), while FastAPI is async. So runs execute on a background
worker thread and their progress events are bridged to connected WebSockets
through the asyncio loop captured at startup.

Only one run is active at a time (v1 is single-IP by design).
"""

from __future__ import annotations

import asyncio
import logging
import threading
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from cos.core.config import DATA_DIR, load_config, save_config
from cos.core.contracts import RunOptions
from cos.core.errors import CosError
from cos.core.events import bus
from cos.core.factory import build_orchestrator
from cos.modules.storage import SqliteStore

log = logging.getLogger("cos.dashboard")

STATIC_DIR = Path(__file__).parent / "static"


class RunManager:
    """Owns the single active run and bridges engine events to WebSockets."""

    def __init__(self) -> None:
        self.store = SqliteStore(DATA_DIR / "cos.db")
        self._thread: threading.Thread | None = None
        self._active_run_id: str | None = None
        self._orch = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._clients: set[asyncio.Queue] = set()
        bus.subscribe("*", self._on_event)

    # -- websocket plumbing --------------------------------------------------

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def add_client(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue()
        self._clients.add(q)
        return q

    def remove_client(self, q: asyncio.Queue) -> None:
        self._clients.discard(q)

    def _on_event(self, event) -> None:
        """Runs in the worker thread; hand off to the asyncio loop safely."""
        if self._loop is None:
            return
        payload = event.to_dict()
        self._loop.call_soon_threadsafe(self._fanout, payload)

    def _fanout(self, payload: dict) -> None:
        for q in list(self._clients):
            q.put_nowait(payload)

    # -- run control ---------------------------------------------------------

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self, options: RunOptions) -> str:
        if self.is_running:
            raise CosError("a run is already in progress",
                           user_message="A scrape is already running.",
                           hint="Wait for it to finish or cancel it first.")
        config = load_config()
        self._orch = build_orchestrator(config, self.store)

        # The run executes on a worker thread (Playwright's sync API needs its
        # own thread). The active run id reaches the UI via the run.started
        # event, which fires before any long browser work.
        def worker() -> None:
            self._orch.start_run(options)

        self._thread = threading.Thread(target=worker, daemon=True)
        self._thread.start()
        return "started"

    def cancel(self) -> None:
        if self._orch and self._active_run_id:
            self._orch.cancel(self._active_run_id)

    def note_active(self, run_id: str) -> None:
        self._active_run_id = run_id


def create_app() -> FastAPI:
    app = FastAPI(title="COS — Custom Outreach Scraper")
    manager = RunManager()

    # CORS so the PWA can live on one host and reach the engine on another
    # (e.g. PWA on Hostinger, engine on a VPS). Origins come from config.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=load_config().dashboard.allowed_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Track the active run id from the engine's own event.
    bus.subscribe("run.started", lambda e: manager.note_active(e.run_id))

    @app.on_event("startup")
    async def _startup() -> None:
        manager.bind_loop(asyncio.get_running_loop())

    # -- API ----------------------------------------------------------------

    @app.get("/api/health")
    async def health():
        return {"ok": True, "running": manager.is_running}

    @app.post("/api/runs")
    async def start_run(payload: dict):
        try:
            from cos.core.contracts import RunFilters
            options = RunOptions(
                keyword=payload["keyword"],
                location=payload["location"],
                max_results=int(payload.get("max_results", 300)),
                enrich=bool(payload.get("enrich", True)),
                expand_queries=bool(payload.get("expand_queries", False)),
                export_targets=payload.get("export_targets", ["csv"]),
                filters=RunFilters(**(payload.get("filters") or {})),
            )
        except (KeyError, ValueError) as exc:
            return JSONResponse({"error": f"invalid request: {exc}"}, status_code=400)
        try:
            manager.start(options)
        except CosError as exc:
            return JSONResponse(exc.to_dict(), status_code=409)
        return {"status": "started"}

    @app.post("/api/runs/cancel")
    async def cancel_run():
        manager.cancel()
        return {"status": "cancelling"}

    @app.get("/api/runs")
    async def list_runs():
        return [r.model_dump(mode="json") for r in manager.store.list_runs()]

    @app.get("/api/runs/{run_id}")
    async def get_run(run_id: str):
        report = manager.store.get_run(run_id)
        if not report:
            return JSONResponse({"error": "not found"}, status_code=404)
        return report.model_dump(mode="json")

    @app.get("/api/runs/{run_id}/leads")
    async def get_leads(run_id: str):
        from cos.modules.exporters import lead_to_row
        leads = manager.store.get_leads(run_id)
        return [lead_to_row(l) for l in leads]

    @app.get("/api/runs/{run_id}/export.csv")
    async def download_csv(run_id: str):
        # Generates the CSV in memory and returns it as a browser download.
        # Works when the engine is remote (Render/VPS) — the file lands in the
        # user's browser, not on the server's disk.
        import csv
        import io
        from fastapi.responses import Response
        from cos.modules.exporters.base import ROW_FIELDS, lead_to_row
        leads = manager.store.get_leads(run_id)
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=ROW_FIELDS)
        writer.writeheader()
        for lead in leads:
            writer.writerow(lead_to_row(lead))
        return Response(
            buf.getvalue(), media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="cos-{run_id}.csv"'})

    @app.post("/api/runs/{run_id}/export")
    async def export_run(run_id: str, payload: dict):
        from cos.modules.exporters import create_exporter
        target = payload.get("target", "csv")
        leads = manager.store.get_leads(run_id)
        if not leads:
            return JSONResponse({"error": "no leads to export"}, status_code=400)
        try:
            exporter = create_exporter(target, load_config())
            location = exporter.export(run_id, leads)
        except CosError as exc:
            return JSONResponse(exc.to_dict(), status_code=400)
        return {"location": location, "count": len(leads)}

    @app.get("/api/providers")
    async def list_providers():
        from cos.ai.providers import public_registry
        return public_registry()

    @app.get("/api/settings")
    async def get_settings():
        cfg = load_config()
        data = cfg.model_dump(mode="json")
        # never expose the raw API key to the browser
        if data.get("ai", {}).get("api_key"):
            data["ai"]["api_key"] = "***set***"
        # surface the service-account email for the Sheets wizard
        data["gsheets_service_account"] = _sheets_email(cfg)
        return data

    @app.post("/api/settings")
    async def update_settings(payload: dict):
        cfg = load_config()
        ai = payload.get("ai", {})
        if "provider" in ai and ai["provider"]:
            cfg.ai.provider = ai["provider"]
        if "model" in ai:
            cfg.ai.model = ai["model"] or None
        if "base_url" in ai:
            cfg.ai.base_url = ai["base_url"] or None
        if "api_key" in ai and ai["api_key"] and ai["api_key"] != "***set***":
            cfg.ai.api_key = ai["api_key"]
        if ai.get("clear_key"):
            cfg.ai.api_key = None
        # AI is "on" when the selected provider is usable (key present, or a
        # keyless provider like Ollama).
        from cos.ai.providers import get_provider
        spec = get_provider(cfg.ai.provider)
        cfg.ai.enabled = bool(spec and (cfg.ai.api_key or not spec.needs_key))
        exp = payload.get("export", {})
        if "gsheets_credentials_file" in exp:
            cfg.export.gsheets_credentials_file = exp["gsheets_credentials_file"] or None
        if "gsheets_spreadsheet_url" in exp:
            cfg.export.gsheets_spreadsheet_url = exp["gsheets_spreadsheet_url"] or None
        pac = payload.get("pacing", {})
        if "min_delay_s" in pac:
            cfg.pacing.min_delay_s = float(pac["min_delay_s"])
        if "max_delay_s" in pac:
            cfg.pacing.max_delay_s = float(pac["max_delay_s"])
        save_config(cfg)
        return {"status": "saved", "gsheets_service_account": _sheets_email(cfg)}

    @app.post("/api/settings/test-ai")
    async def test_ai():
        from cos.ai.provider import AiProvider
        ok, message = AiProvider(load_config()).test_connection()
        return {"ok": ok, "message": message}

    # -- WebSocket ----------------------------------------------------------

    @app.websocket("/ws")
    async def ws(websocket: WebSocket):
        await websocket.accept()
        q = manager.add_client()
        try:
            while True:
                payload = await q.get()
                await websocket.send_json(payload)
        except WebSocketDisconnect:
            pass
        finally:
            manager.remove_client(q)

    # -- static UI ----------------------------------------------------------

    @app.get("/")
    async def index():
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/sw.js")
    async def service_worker():
        # Served from root so the worker controls the whole "/" scope.
        return FileResponse(STATIC_DIR / "sw.js", media_type="application/javascript",
                            headers={"Service-Worker-Allowed": "/",
                                     "Cache-Control": "no-cache"})

    @app.get("/manifest.webmanifest")
    async def manifest():
        return FileResponse(STATIC_DIR / "manifest.webmanifest",
                            media_type="application/manifest+json")

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    app.state.manager = manager
    return app


def _sheets_email(cfg) -> str | None:
    if not cfg.export.gsheets_credentials_file:
        return None
    from cos.modules.exporters.gsheets_exporter import service_account_email
    from cos.core.config import APP_DIR
    path = Path(cfg.export.gsheets_credentials_file)
    if not path.is_absolute():
        path = APP_DIR / path
    return service_account_email(path)
