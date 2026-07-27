"""Orchestrator: the frame that bolts the bike parts together.

It owns the run lifecycle, checkpointing, resume, and the run ledger. It
knows the *sequence* of the pipeline but nothing about how any single
module does its job — every module is reached through its contract.

Pipeline:
    QueryBuilder -> Strategist -> Fetcher -> Extractor -> Validator
        -> Storage (dedupe)  [-> Enricher]  -> RunReport

Checkpointing: tile status and every lead are persisted as they complete,
so a crash resumes from the last unfinished tile / unenriched lead.
"""

from __future__ import annotations

import logging
import uuid

from cos.core.config import CosConfig
from cos.core.contracts import (
    Enrichment,
    EnrichmentStatus,
    Lead,
    RunOptions,
    RunReport,
    RunStatus,
    SearchQuery,
    SearchTile,
    TileStatus,
)
from cos.core.errors import CosError
from cos.core.events import bus
from cos.core.filters import record_passes
from cos.modules.extractor import Extractor
from cos.modules.fetcher import Governor, create_fetcher
from cos.modules.query_builder import QueryBuilder
from cos.modules.storage import SqliteStore
from cos.modules.strategist import Strategist
from cos.modules.validator import Validator
from cos.modules.validator.validator import region_from_location

log = logging.getLogger("cos.orchestrator")


class Orchestrator:
    def __init__(self, config: CosConfig, store: SqliteStore, *,
                 geocoder=None, query_expander=None, enricher=None):
        self.config = config
        self.store = store
        self.governor = Governor(config.pacing)
        self.query_builder = QueryBuilder(expander=query_expander)
        self.strategist = Strategist(config.strategist, geocoder=geocoder)
        self.extractor = Extractor()
        self.enricher = enricher                    # injected (Phase 3); may be None
        self._cancelled: set[str] = set()

    # -- public --------------------------------------------------------------

    def cancel(self, run_id: str) -> None:
        self._cancelled.add(run_id)

    def start_run(self, options: RunOptions) -> RunReport:
        run_id = uuid.uuid4().hex[:12]
        report = RunReport(run_id=run_id, options=options, status=RunStatus.CREATED)
        self.store.save_run(report)

        queries = self.query_builder.build(options)
        tiles = self.strategist.initial_tiles(options.location)
        for tile in tiles:
            self.store.save_tile(run_id, tile)
        report.tiles_total = len(tiles)
        report.status = RunStatus.SEARCHING
        self.store.save_run(report)
        bus.publish("run.started", run_id=run_id, options=options.model_dump())

        return self._drive(report, queries)

    def resume_run(self, run_id: str) -> RunReport | None:
        report = self.store.get_run(run_id)
        if report is None:
            return None
        queries = self.query_builder.build(report.options)
        log.info("resuming run %s from %s", run_id, report.status)
        return self._drive(report, queries)

    # -- pipeline ------------------------------------------------------------

    def _drive(self, report: RunReport, queries: list[SearchQuery]) -> RunReport:
        run_id = report.run_id
        validator = Validator(default_region=region_from_location(report.options.location))
        try:
            # Search runs inside the browser context; enrichment runs AFTER it
            # closes — the enricher only needs HTTP, and Playwright's sync API
            # holds its own event loop that would clash with the enricher's.
            with create_fetcher(self.config, self.governor) as fetcher:
                self._search_phase(report, queries, fetcher, validator)
            if (report.status not in (RunStatus.CANCELLED, RunStatus.FAILED)
                    and report.options.enrich and self.enricher is not None):
                self._enrich_phase(report)
            if report.status not in (RunStatus.CANCELLED, RunStatus.FAILED):
                self._prune_phase(report)
                self._score_phase(report)
            self._finish(report, RunStatus.COMPLETED)
        except CosError as exc:
            log.error("run %s failed: %s", run_id, exc)
            report.error = exc.user_message
            self._finish(report, RunStatus.FAILED)
            bus.publish("run.failed", run_id=run_id, **exc.to_dict())
        except Exception as exc:                                # noqa: BLE001
            log.exception("run %s crashed", run_id)
            report.error = str(exc)
            self._finish(report, RunStatus.FAILED)
            bus.publish("run.failed", run_id=run_id, detail=str(exc))
        return report

    def _search_phase(self, report, queries, fetcher, validator) -> None:
        run_id = report.run_id
        report.status = RunStatus.SEARCHING
        self.store.save_run(report)

        # Work queue = all not-yet-done tiles (supports resume). New tiles from
        # subdivision are appended and persisted as they are created.
        while True:
            if run_id in self._cancelled:
                self._finish(report, RunStatus.CANCELLED)
                return
            pending = self.store.get_tiles(run_id, TileStatus.PENDING)
            if not pending:
                break
            for tile in pending:
                if run_id in self._cancelled:
                    self._finish(report, RunStatus.CANCELLED)
                    return
                self._process_tile(report, queries, tile, fetcher, validator)

    def _process_tile(self, report, queries, tile: SearchTile, fetcher, validator) -> None:
        run_id = report.run_id
        tile_total = 0
        try:
            for query in queries:
                urls = fetcher.search_tile(query, tile, report.options.max_results)
                tile_total += len(urls)
                for url in urls:
                    capture = fetcher.fetch_place(url)
                    capture.tile_id = tile.tile_id
                    capture.keyword = query.keyword
                    record = self.extractor.extract(capture)
                    if record is None:
                        continue
                    record = validator.clean(record)
                    if record is None:
                        continue
                    if not record_passes(record, report.options.filters):
                        continue                    # doesn't match targeting filters
                    report.found += 1
                    is_new = self.store.upsert_lead(run_id, Lead(business=record))
                    if is_new:
                        report.unique += 1
                        bus.publish("lead.found", run_id=run_id,
                                    name=record.name, unique=report.unique)
                    self.store.save_run(report)     # checkpoint counters
            tile.result_count = tile_total
            tile.status = TileStatus.CAPPED if self.strategist.should_subdivide(tile) \
                else TileStatus.DONE
        except CosError:
            raise                                   # fatal (block) -> bubble up
        except Exception as exc:                    # noqa: BLE001
            log.exception("tile %s failed", tile.tile_id)
            tile.status = TileStatus.FAILED
            tile.error = str(exc)
            report.failed += 1

        self.store.save_tile(run_id, tile)

        if tile.status == TileStatus.CAPPED:
            children = self.strategist.subdivide(tile)
            for child in children:
                self.store.save_tile(run_id, child)
            report.tiles_total += len(children)
            log.info("tile %s capped (%d) -> %d children",
                     tile.tile_id, tile.result_count, len(children))

        report.tiles_done = len(
            [t for t in self.store.get_tiles(run_id)
             if t.status in (TileStatus.DONE, TileStatus.CAPPED, TileStatus.FAILED)])
        self.store.save_run(report)
        bus.publish("tile.done", run_id=run_id,
                    tile_id=tile.tile_id, done=report.tiles_done,
                    total=report.tiles_total, unique=report.unique)

    def _enrich_phase(self, report: RunReport) -> None:
        run_id = report.run_id
        report.status = RunStatus.ENRICHING
        self.store.save_run(report)
        pending = self.store.get_leads(run_id, EnrichmentStatus.PENDING)
        bus.publish("enrich.started", run_id=run_id, total=len(pending))

        for lead in self.enricher.enrich_many(pending):
            self.store.save_enrichment(run_id, lead.business.place_id, lead.enrichment)
            if lead.enrichment.status == EnrichmentStatus.DONE:
                report.enriched += 1
                report.emails_found += len(lead.enrichment.emails)
            self.store.save_run(report)
            bus.publish("enrich.progress", run_id=run_id,
                        enriched=report.enriched, emails=report.emails_found)

    def _prune_phase(self, report: RunReport) -> None:
        """Post-enrichment filter: drop leads that don't meet require_email.
        (Structural filters were already applied before storing.)"""
        if not report.options.filters.require_email:
            return
        for lead in self.store.get_leads(report.run_id):
            if not lead.enrichment.emails:
                self.store.delete_lead(report.run_id, lead.business.place_id)
        report.unique = self.store.count_leads(report.run_id)
        self.store.save_run(report)

    def _score_phase(self, report: RunReport) -> None:
        """Keyless heuristic scoring for every lead (reachability + social
        proof). Runs with no AI key; the optional AI re-rank is a separate,
        user-invoked step."""
        from cos.ai.lead_scorer import heuristic_score
        for lead in self.store.get_leads(report.run_id):
            lead.score = heuristic_score(lead)
            self.store.save_score(report.run_id, lead.business.place_id,
                                  lead.score, lead.tags)

    def _finish(self, report: RunReport, status: RunStatus) -> None:
        from cos.core.contracts import utcnow
        report.status = status
        report.finished_at = utcnow()
        self.store.save_run(report)
        bus.publish("run.finished", run_id=report.run_id,
                    status=status.value, report=report.model_dump(mode="json"))
