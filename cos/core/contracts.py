"""Module contracts — the only shared language between COS modules.

Modules never import each other. They accept and return the models in this
file, so any module can be rewritten or swapped without touching its
neighbours (the "bike parts" rule).
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------------------
# Geography
# ---------------------------------------------------------------------------

class GeoPoint(BaseModel):
    lat: float
    lng: float


class BoundingBox(BaseModel):
    south: float
    west: float
    north: float
    east: float

    @property
    def center(self) -> GeoPoint:
        return GeoPoint(lat=(self.south + self.north) / 2,
                        lng=(self.west + self.east) / 2)

    def split(self) -> list["BoundingBox"]:
        """Quadrisect into 4 child boxes (used when a tile maxes out)."""
        c = self.center
        return [
            BoundingBox(south=self.south, west=self.west, north=c.lat, east=c.lng),
            BoundingBox(south=self.south, west=c.lng, north=c.lat, east=self.east),
            BoundingBox(south=c.lat, west=self.west, north=self.north, east=c.lng),
            BoundingBox(south=c.lat, west=c.lng, north=self.north, east=self.east),
        ]


# ---------------------------------------------------------------------------
# Search planning (Query Builder / Strategist -> Fetcher)
# ---------------------------------------------------------------------------

class TileStatus(str, Enum):
    PENDING = "pending"
    DONE = "done"
    CAPPED = "capped"       # hit the ~120 result ceiling -> subdivide
    FAILED = "failed"


class SearchTile(BaseModel):
    tile_id: str
    bbox: Optional[BoundingBox] = None  # None => plain text search ("keyword in city")
    depth: int = 0                      # subdivision depth
    status: TileStatus = TileStatus.PENDING
    result_count: int = 0
    error: Optional[str] = None


class SearchQuery(BaseModel):
    keyword: str                        # "dentist"
    location_text: str                  # "Karachi, Pakistan"


class SearchPlan(BaseModel):
    run_id: str
    queries: list[SearchQuery]
    tiles: list[SearchTile] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utcnow)


# ---------------------------------------------------------------------------
# Raw page material (Fetcher -> Extractor)
# ---------------------------------------------------------------------------

class RawCapture(BaseModel):
    url: str                            # final URL of the place detail page
    html: str
    tile_id: Optional[str] = None
    keyword: Optional[str] = None
    fetched_at: datetime = Field(default_factory=utcnow)


# ---------------------------------------------------------------------------
# Business data (Extractor -> Validator -> Enricher -> Storage)
# ---------------------------------------------------------------------------

class BusinessRecord(BaseModel):
    place_id: str                       # Google's stable id — dedupe key
    name: str
    category: Optional[str] = None
    address: Optional[str] = None
    phone: Optional[str] = None         # as shown on Maps
    phone_e164: Optional[str] = None    # normalized by Validator
    website: Optional[str] = None
    rating: Optional[float] = None
    review_count: Optional[int] = None
    coords: Optional[GeoPoint] = None
    hours: Optional[dict[str, str]] = None
    plus_code: Optional[str] = None
    source_url: Optional[str] = None    # Maps URL of the detail page
    keyword: Optional[str] = None       # query that surfaced this business
    tile_id: Optional[str] = None
    scraped_at: datetime = Field(default_factory=utcnow)


class EnrichmentStatus(str, Enum):
    PENDING = "pending"
    DONE = "done"
    NO_WEBSITE = "no_website"
    FAILED = "failed"
    SKIPPED = "skipped"


class Enrichment(BaseModel):
    emails: list[str] = Field(default_factory=list)
    whatsapp: Optional[str] = None
    socials: dict[str, str] = Field(default_factory=dict)   # platform -> url
    status: EnrichmentStatus = EnrichmentStatus.PENDING
    error: Optional[str] = None
    enriched_at: Optional[datetime] = None


class Lead(BaseModel):
    """A business plus its enrichment — the unit exporters consume."""
    business: BusinessRecord
    enrichment: Enrichment = Field(default_factory=Enrichment)
    score: Optional[float] = None       # optional AI lead score
    tags: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Runs (Orchestrator <-> Storage <-> Dashboard)
# ---------------------------------------------------------------------------

class RunStatus(str, Enum):
    CREATED = "created"
    SEARCHING = "searching"
    ENRICHING = "enriching"
    EXPORTING = "exporting"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class RunFilters(BaseModel):
    """Lead-targeting filters. Structural filters (website/rating/reviews/phone)
    are checked from Maps data before storing — so enrichment isn't wasted on
    businesses you don't want. `require_email` is applied after enrichment."""
    website: str = "any"                # any | without | with
    min_rating: Optional[float] = None
    max_rating: Optional[float] = None
    min_reviews: Optional[int] = None
    max_reviews: Optional[int] = None
    require_phone: bool = False
    require_email: bool = False          # post-enrichment prune


class RunOptions(BaseModel):
    keyword: str
    location: str
    max_results: int = 500
    enrich: bool = True
    expand_queries: bool = False        # AI/synonym query expansion
    export_targets: list[str] = Field(default_factory=lambda: ["csv"])
    filters: RunFilters = Field(default_factory=RunFilters)


class RunReport(BaseModel):
    run_id: str
    options: RunOptions
    status: RunStatus = RunStatus.CREATED
    tiles_total: int = 0
    tiles_done: int = 0
    found: int = 0                      # raw extractions
    unique: int = 0                     # after dedupe
    enriched: int = 0
    emails_found: int = 0
    failed: int = 0
    started_at: datetime = Field(default_factory=utcnow)
    finished_at: Optional[datetime] = None
    error: Optional[str] = None
