"""Nominatim geocoder: location text -> BoundingBox.

Uses OpenStreetMap's free Nominatim service (no API key). Rate-limited to
1 req/sec per their usage policy, with a descriptive User-Agent. Results
are cached on disk so repeated runs for the same city cost nothing.

Failure returns None rather than raising, so the Strategist falls back to a
plain text search and the run still succeeds.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from pathlib import Path

import httpx

from cos.core.config import DATA_DIR, CosConfig
from cos.core.contracts import BoundingBox
from cos.core.errors import GeocodeError

log = logging.getLogger("cos.geocoder")

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "COS-LeadScraper/0.1 (contact: set-in-config)"


class NominatimGeocoder:
    _last_call = 0.0
    _lock = threading.Lock()

    def __init__(self, config: CosConfig | None = None):
        self.cache_path = DATA_DIR / "geocode_cache.json"
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self._cache = self._load_cache()

    def _load_cache(self) -> dict:
        if self.cache_path.exists():
            try:
                return json.loads(self.cache_path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                return {}
        return {}

    def _save_cache(self) -> None:
        try:
            self.cache_path.write_text(json.dumps(self._cache), encoding="utf-8")
        except OSError:
            log.warning("could not write geocode cache")

    def __call__(self, location_text: str) -> BoundingBox | None:
        key = location_text.strip().lower()
        if key in self._cache:
            data = self._cache[key]
            return BoundingBox(**data) if data else None

        with self._lock:                       # respect Nominatim 1 req/s policy
            wait = 1.0 - (time.monotonic() - NominatimGeocoder._last_call)
            if wait > 0:
                time.sleep(wait)
            NominatimGeocoder._last_call = time.monotonic()
            bbox = self._query(location_text)

        self._cache[key] = bbox.model_dump() if bbox else None
        self._save_cache()
        return bbox

    def _query(self, location_text: str) -> BoundingBox | None:
        try:
            resp = httpx.get(
                NOMINATIM_URL,
                params={"q": location_text, "format": "json", "limit": 1},
                headers={"User-Agent": USER_AGENT},
                timeout=15.0,
            )
            resp.raise_for_status()
            results = resp.json()
        except (httpx.HTTPError, json.JSONDecodeError) as exc:
            raise GeocodeError(f"geocoding request failed: {exc}") from exc

        if not results:
            return None
        # Nominatim boundingbox = [south, north, west, east] as strings
        bb = results[0].get("boundingbox")
        if not bb or len(bb) != 4:
            return None
        south, north, west, east = (float(x) for x in bb)
        return BoundingBox(south=south, west=west, north=north, east=east)
