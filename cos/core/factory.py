"""Shared assembly point: build a fully-wired Orchestrator.

Both the CLI and the dashboard use this so the module wiring (geocoder,
enricher, AI expander) is defined in exactly one place.
"""

from __future__ import annotations

import logging

from cos.core.config import CosConfig
from cos.core.orchestrator import Orchestrator
from cos.modules.storage import SqliteStore

log = logging.getLogger("cos.factory")


def build_orchestrator(config: CosConfig, store: SqliteStore) -> Orchestrator:
    geocoder = None
    enricher = None
    query_expander = None

    try:
        from cos.modules.strategist.geocoder import NominatimGeocoder
        geocoder = NominatimGeocoder(config)
    except Exception:                                           # noqa: BLE001
        log.warning("geocoder unavailable; falling back to text search")

    try:
        from cos.modules.enricher import Enricher
        enricher = Enricher(config)
    except Exception:                                           # noqa: BLE001
        log.warning("enricher unavailable")

    # AI query expander is optional and only active when a usable provider is
    # configured (a key, or a keyless provider like Ollama).
    if config.ai.enabled:
        try:
            from cos.ai.query_expander import make_expander
            query_expander = make_expander(config)
        except Exception:                                       # noqa: BLE001
            log.warning("AI query expander unavailable")

    return Orchestrator(config, store, geocoder=geocoder,
                        enricher=enricher, query_expander=query_expander)
