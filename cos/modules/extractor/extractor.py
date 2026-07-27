"""Extractor: RawCapture (HTML + URL) -> BusinessRecord.

All DOM knowledge lives in selectors.yaml (fallback chains per field).
The extractor also tracks per-field null rates so drift in Google's DOM
is *detected*, not silently swallowed — the AI Selector Healer consumes
these stats later.
"""

from __future__ import annotations

import logging
import re
from collections import defaultdict
from pathlib import Path
from urllib.parse import unquote

import yaml

from cos.core.contracts import BusinessRecord, GeoPoint, RawCapture

try:
    from selectolax.lexbor import LexborHTMLParser as HTMLParser
except ImportError:                                             # pragma: no cover
    from selectolax.parser import HTMLParser

log = logging.getLogger("cos.extractor")

SELECTORS_PATH = Path(__file__).parent / "selectors.yaml"

# Stable signals embedded in the place URL itself (not DOM-dependent):
PLACE_SIG_RE = re.compile(r"!1s(0x[0-9a-f]+:0x[0-9a-f]+)")      # dedupe key
COORDS_RE = re.compile(r"!3d(-?\d+\.\d+)!4d(-?\d+\.\d+)")
NAME_FROM_URL_RE = re.compile(r"/maps/place/([^/@]+)")


class Extractor:
    def __init__(self, selectors_path: Path | None = None):
        raw = yaml.safe_load((selectors_path or SELECTORS_PATH).read_text(encoding="utf-8"))
        self.rules: dict[str, list[dict]] = raw["fields"]
        self.version: int = raw.get("version", 0)
        # drift stats: field -> {"hit": n, "miss": n}
        self.stats: dict[str, dict[str, int]] = defaultdict(lambda: {"hit": 0, "miss": 0})

    # -- low-level rule application -----------------------------------------

    @staticmethod
    def _apply_rule(tree, rule: dict) -> str | None:
        node = tree.css_first(rule["selector"])
        if node is None:
            return None
        attr = rule.get("attr", "text")
        value = node.text(strip=True) if attr == "text" else node.attributes.get(attr)
        if not value:
            return None
        value = value.strip()
        if pattern := rule.get("regex"):
            match = re.search(pattern, value)
            if not match:
                return None
            value = match.group(1).strip()
        return value or None

    def _field(self, tree, field: str) -> str | None:
        for rule in self.rules.get(field, []):
            try:
                value = self._apply_rule(tree, rule)
            except Exception:                                   # noqa: BLE001
                log.exception("bad selector rule for field %s", field)
                continue
            if value is not None:
                self.stats[field]["hit"] += 1
                return value
        self.stats[field]["miss"] += 1
        return None

    # -- public API ----------------------------------------------------------

    def extract(self, capture: RawCapture) -> BusinessRecord | None:
        """Returns None when the page has no recognizable place identity."""
        tree = HTMLParser(capture.html)
        url = unquote(capture.url)

        sig = PLACE_SIG_RE.search(url)
        name = self._field(tree, "name")
        if name is None and (m := NAME_FROM_URL_RE.search(url)):
            name = unquote(m.group(1)).replace("+", " ")
        if not name:
            return None
        place_id = sig.group(1) if sig else f"name:{name.lower()}"

        coords = None
        if m := COORDS_RE.search(url):
            coords = GeoPoint(lat=float(m.group(1)), lng=float(m.group(2)))

        rating = _to_float(self._field(tree, "rating"))
        review_count = _to_int(self._field(tree, "review_count"))

        return BusinessRecord(
            place_id=place_id,
            name=name,
            category=self._field(tree, "category"),
            address=self._field(tree, "address"),
            phone=self._field(tree, "phone"),
            website=self._field(tree, "website"),
            rating=rating,
            review_count=review_count,
            coords=coords,
            plus_code=self._field(tree, "plus_code"),
            source_url=capture.url,
            keyword=capture.keyword,
            tile_id=capture.tile_id,
        )

    def drift_report(self) -> dict[str, float]:
        """field -> miss rate (0..1). High miss rates on core fields signal
        that Google changed its DOM and selectors.yaml needs healing."""
        out = {}
        for field, s in self.stats.items():
            total = s["hit"] + s["miss"]
            if total:
                out[field] = round(s["miss"] / total, 3)
        return out


def _to_float(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return float(value.replace(",", "."))
    except ValueError:
        return None


def _to_int(value: str | None) -> int | None:
    if not value:
        return None
    digits = re.sub(r"[^\d]", "", value)
    return int(digits) if digits else None
