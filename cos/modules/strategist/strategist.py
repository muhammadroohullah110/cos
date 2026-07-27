"""Search Strategist: decides WHICH searches to run to beat the ~120-result
cap Google Maps puts on any single search.

Two mechanisms:
  * initial planning — either a single plain text search (v1 default) or a
    geo-grid of tiles over the location's bounding box.
  * adaptive subdivision — when a tile comes back "capped" (hit the ceiling),
    it is quadrisected so dense areas automatically get finer coverage.

Geocoding (location text -> bounding box) is delegated to a pluggable
`geocoder` callable so the network dependency stays swappable and testable.
Phase 2 wires in the Nominatim geocoder; without one, the strategist falls
back to a single text search that still works.
"""

from __future__ import annotations

import logging
from typing import Callable, Optional

from cos.core.config import StrategistConfig
from cos.core.contracts import BoundingBox, SearchTile, TileStatus

log = logging.getLogger("cos.strategist")

Geocoder = Callable[[str], Optional[BoundingBox]]


class Strategist:
    def __init__(self, config: StrategistConfig, geocoder: Geocoder | None = None):
        self.config = config
        self.geocoder = geocoder

    # -- initial plan --------------------------------------------------------

    def initial_tiles(self, location_text: str) -> list[SearchTile]:
        """Produce the starting tiles for a location.

        If a geocoder is available and returns a box, we grid it; otherwise
        we fall back to a single bbox-less tile (plain text search)."""
        bbox = None
        if self.geocoder is not None:
            try:
                bbox = self.geocoder(location_text)
            except Exception:                                   # noqa: BLE001
                log.exception("geocoder failed for %r; using text search", location_text)

        if bbox is None:
            return [SearchTile(tile_id="t0")]                   # plain text search

        return self._grid(bbox)

    def _grid(self, bbox: BoundingBox) -> list[SearchTile]:
        n = max(1, self.config.initial_grid)
        if n == 1:
            return [SearchTile(tile_id="t0", bbox=bbox)]
        tiles: list[SearchTile] = []
        lat_step = (bbox.north - bbox.south) / n
        lng_step = (bbox.east - bbox.west) / n
        for i in range(n):
            for j in range(n):
                child = BoundingBox(
                    south=bbox.south + i * lat_step,
                    north=bbox.south + (i + 1) * lat_step,
                    west=bbox.west + j * lng_step,
                    east=bbox.west + (j + 1) * lng_step,
                )
                tiles.append(SearchTile(tile_id=f"t0-{i}-{j}", bbox=child))
        return tiles

    # -- adaptive subdivision ------------------------------------------------

    def should_subdivide(self, tile: SearchTile) -> bool:
        return (
            tile.bbox is not None
            and tile.result_count >= self.config.cap_threshold
            and tile.depth < self.config.max_tile_depth
        )

    def subdivide(self, tile: SearchTile) -> list[SearchTile]:
        """Split a capped tile into 4 children one depth level down."""
        if tile.bbox is None:
            return []
        children = []
        for k, child_bbox in enumerate(tile.bbox.split()):
            children.append(SearchTile(
                tile_id=f"{tile.tile_id}.{k}",
                bbox=child_bbox,
                depth=tile.depth + 1,
                status=TileStatus.PENDING,
            ))
        return children
