"""Thin CLI dev harness.

    python -m cos scrape "dentist" "Karachi, Pakistan" [--max 200] [--no-enrich]
    python -m cos runs
    python -m cos resume <run_id>

The dashboard is the real product surface; this exists to drive the engine
during development and for power users.
"""

from __future__ import annotations

import argparse
import logging
import sys

from cos.core.config import DATA_DIR, load_config
from cos.core.contracts import RunOptions
from cos.core.events import bus
from cos.modules.storage import SqliteStore


def _print_event(event) -> None:
    topic = event.topic
    d = event.data
    if topic == "tile.done":
        print(f"  tile {d['tile_id']}: {d['done']}/{d['total']} tiles, "
              f"{d['unique']} unique leads")
    elif topic == "enrich.progress":
        print(f"  enriched {d['enriched']} | emails {d['emails']}")
    elif topic == "run.finished":
        r = d["report"]
        print(f"\nDONE [{d['status']}] — unique={r['unique']} "
              f"enriched={r['enriched']} emails={r['emails_found']}")
    elif topic == "run.failed":
        print(f"\nFAILED: {d.get('user_message', d.get('detail'))}")


def _build_orchestrator(config, store):
    # Phase 2/3 wiring (geocoder, enricher) is injected here once those
    # modules land; Phase 1 runs a plain text search with no enrichment.
    from cos.core.orchestrator import Orchestrator
    geocoder = None
    enricher = None
    try:
        from cos.modules.strategist.geocoder import NominatimGeocoder
        geocoder = NominatimGeocoder(config)
    except Exception:                                           # noqa: BLE001
        pass
    try:
        from cos.modules.enricher import Enricher
        enricher = Enricher(config)
    except Exception:                                           # noqa: BLE001
        pass
    return Orchestrator(config, store, geocoder=geocoder, enricher=enricher)


def cmd_scrape(args) -> int:
    config = load_config()
    store = SqliteStore(DATA_DIR / "cos.db")
    bus.subscribe("*", _print_event)
    orch = _build_orchestrator(config, store)
    options = RunOptions(
        keyword=args.keyword,
        location=args.location,
        max_results=args.max,
        enrich=not args.no_enrich,
    )
    print(f"Scraping '{args.keyword}' in '{args.location}' (max {args.max})...")
    report = orch.start_run(options)
    store.close()
    return 0 if report.status.value == "completed" else 1


def cmd_runs(args) -> int:
    store = SqliteStore(DATA_DIR / "cos.db")
    for r in store.list_runs():
        print(f"{r.run_id}  [{r.status.value:9}]  "
              f"{r.options.keyword} @ {r.options.location}  "
              f"unique={r.unique} emails={r.emails_found}")
    store.close()
    return 0


def cmd_export(args) -> int:
    config = load_config()
    store = SqliteStore(DATA_DIR / "cos.db")
    from cos.modules.exporters import create_exporter
    from cos.core.errors import CosError
    leads = store.get_leads(args.run_id)
    store.close()
    if not leads:
        print(f"no leads found for run {args.run_id}")
        return 1
    try:
        exporter = create_exporter(args.target, config)
        location = exporter.export(args.run_id, leads)
    except CosError as exc:
        print(f"export failed: {exc.user_message}\n  hint: {exc.hint}")
        return 1
    print(f"exported {len(leads)} leads to {location}")
    return 0


def cmd_resume(args) -> int:
    config = load_config()
    store = SqliteStore(DATA_DIR / "cos.db")
    bus.subscribe("*", _print_event)
    orch = _build_orchestrator(config, store)
    report = orch.resume_run(args.run_id)
    store.close()
    if report is None:
        print(f"no run found with id {args.run_id}")
        return 1
    return 0


def main(argv=None) -> int:
    logging.basicConfig(level=logging.INFO,
                        format="%(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(prog="cos")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("scrape", help="run a new scrape")
    p.add_argument("keyword")
    p.add_argument("location")
    p.add_argument("--max", type=int, default=500)
    p.add_argument("--no-enrich", action="store_true")
    p.set_defaults(func=cmd_scrape)

    p = sub.add_parser("runs", help="list past runs")
    p.set_defaults(func=cmd_runs)

    p = sub.add_parser("export", help="export a run's leads")
    p.add_argument("run_id")
    p.add_argument("target", choices=["csv", "gsheets"], nargs="?", default="csv")
    p.set_defaults(func=cmd_export)

    p = sub.add_parser("resume", help="resume an interrupted run")
    p.add_argument("run_id")
    p.set_defaults(func=cmd_resume)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
