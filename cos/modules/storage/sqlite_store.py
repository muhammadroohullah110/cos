"""SQLite storage — the single source of truth for runs, tiles, and leads.

Contracts are stored as JSON columns so the schema evolves with the
Pydantic models instead of requiring migrations; hot fields (status,
place_id) are real columns for indexing. All writes are checkpoint-safe:
a crash mid-run loses at most the current in-flight record.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path

from cos.core.contracts import (
    Enrichment,
    EnrichmentStatus,
    Lead,
    RunReport,
    RunStatus,
    SearchTile,
    TileStatus,
)
from cos.core.errors import StorageError

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    run_id      TEXT PRIMARY KEY,
    status      TEXT NOT NULL,
    report      TEXT NOT NULL,
    created_at  TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS tiles (
    run_id      TEXT NOT NULL,
    tile_id     TEXT NOT NULL,
    status      TEXT NOT NULL,
    tile        TEXT NOT NULL,
    PRIMARY KEY (run_id, tile_id)
);
CREATE TABLE IF NOT EXISTS leads (
    run_id      TEXT NOT NULL,
    place_id    TEXT NOT NULL,
    business    TEXT NOT NULL,
    enrichment  TEXT NOT NULL,
    enrich_status TEXT NOT NULL DEFAULT 'pending',
    score       REAL,
    tags        TEXT NOT NULL DEFAULT '[]',
    PRIMARY KEY (run_id, place_id)
);
CREATE INDEX IF NOT EXISTS idx_leads_run ON leads (run_id);
CREATE INDEX IF NOT EXISTS idx_tiles_run_status ON tiles (run_id, status);
"""


class SqliteStore:
    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        try:
            self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.executescript(SCHEMA)
            self._conn.commit()
        except sqlite3.Error as exc:
            raise StorageError(f"cannot open database at {self.db_path}: {exc}") from exc

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def _execute(self, sql: str, params: tuple = ()) -> sqlite3.Cursor:
        with self._lock:
            try:
                cur = self._conn.execute(sql, params)
                self._conn.commit()
                return cur
            except sqlite3.Error as exc:
                raise StorageError(str(exc)) from exc

    # -- runs ---------------------------------------------------------------

    def save_run(self, report: RunReport) -> None:
        self._execute(
            "INSERT INTO runs (run_id, status, report) VALUES (?, ?, ?) "
            "ON CONFLICT(run_id) DO UPDATE SET status=excluded.status, report=excluded.report",
            (report.run_id, report.status.value, report.model_dump_json()),
        )

    def get_run(self, run_id: str) -> RunReport | None:
        row = self._execute("SELECT report FROM runs WHERE run_id=?", (run_id,)).fetchone()
        return RunReport.model_validate_json(row[0]) if row else None

    def list_runs(self, limit: int = 50) -> list[RunReport]:
        rows = self._execute(
            "SELECT report FROM runs ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
        return [RunReport.model_validate_json(r[0]) for r in rows]

    def find_resumable_run(self) -> RunReport | None:
        """Most recent run that was interrupted mid-flight, if any."""
        row = self._execute(
            "SELECT report FROM runs WHERE status IN (?, ?) ORDER BY created_at DESC LIMIT 1",
            (RunStatus.SEARCHING.value, RunStatus.ENRICHING.value),
        ).fetchone()
        return RunReport.model_validate_json(row[0]) if row else None

    # -- tiles (checkpoint state) ------------------------------------------

    def save_tile(self, run_id: str, tile: SearchTile) -> None:
        self._execute(
            "INSERT INTO tiles (run_id, tile_id, status, tile) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(run_id, tile_id) DO UPDATE SET status=excluded.status, tile=excluded.tile",
            (run_id, tile.tile_id, tile.status.value, tile.model_dump_json()),
        )

    def get_tiles(self, run_id: str, status: TileStatus | None = None) -> list[SearchTile]:
        if status is None:
            rows = self._execute("SELECT tile FROM tiles WHERE run_id=?", (run_id,)).fetchall()
        else:
            rows = self._execute(
                "SELECT tile FROM tiles WHERE run_id=? AND status=?",
                (run_id, status.value),
            ).fetchall()
        return [SearchTile.model_validate_json(r[0]) for r in rows]

    # -- leads --------------------------------------------------------------

    def upsert_lead(self, run_id: str, lead: Lead) -> bool:
        """Insert a lead; returns False when the place_id already exists
        (i.e. this was a duplicate). An existing enrichment is preserved."""
        cur = self._execute(
            "INSERT INTO leads (run_id, place_id, business, enrichment, enrich_status, score, tags) "
            "VALUES (?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(run_id, place_id) DO NOTHING",
            (
                run_id,
                lead.business.place_id,
                lead.business.model_dump_json(),
                lead.enrichment.model_dump_json(),
                lead.enrichment.status.value,
                lead.score,
                json.dumps(lead.tags),
            ),
        )
        return cur.rowcount > 0

    def save_enrichment(self, run_id: str, place_id: str, enrichment: Enrichment) -> None:
        self._execute(
            "UPDATE leads SET enrichment=?, enrich_status=? WHERE run_id=? AND place_id=?",
            (enrichment.model_dump_json(), enrichment.status.value, run_id, place_id),
        )

    def save_score(self, run_id: str, place_id: str,
                   score: float | None, tags: list[str]) -> None:
        self._execute(
            "UPDATE leads SET score=?, tags=? WHERE run_id=? AND place_id=?",
            (score, json.dumps(tags), run_id, place_id),
        )

    def get_leads(self, run_id: str,
                  enrich_status: EnrichmentStatus | None = None) -> list[Lead]:
        if enrich_status is None:
            rows = self._execute(
                "SELECT business, enrichment, score, tags FROM leads WHERE run_id=?",
                (run_id,),
            ).fetchall()
        else:
            rows = self._execute(
                "SELECT business, enrichment, score, tags FROM leads "
                "WHERE run_id=? AND enrich_status=?",
                (run_id, enrich_status.value),
            ).fetchall()
        return [
            Lead(
                business=json.loads(r[0]),
                enrichment=json.loads(r[1]),
                score=r[2],
                tags=json.loads(r[3]),
            )
            for r in rows
        ]

    def delete_lead(self, run_id: str, place_id: str) -> None:
        self._execute("DELETE FROM leads WHERE run_id=? AND place_id=?",
                      (run_id, place_id))

    def count_leads(self, run_id: str) -> int:
        row = self._execute(
            "SELECT COUNT(*) FROM leads WHERE run_id=?", (run_id,)
        ).fetchone()
        return int(row[0])
