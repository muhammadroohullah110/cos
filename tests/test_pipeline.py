"""Phase 1 tests: extractor, validator, strategist, and an end-to-end
orchestrator run driven by a fake fetcher (no network)."""

import pytest

from cos.core.config import CosConfig
from cos.core.contracts import (
    BoundingBox,
    BusinessRecord,
    RawCapture,
    RunOptions,
    SearchTile,
    TileStatus,
)
from cos.modules.extractor import Extractor
from cos.modules.strategist import Strategist
from cos.modules.validator import Validator
from cos.modules.validator.validator import region_from_location


# A trimmed but structurally faithful Google Maps place page.
SAMPLE_HTML = """
<html><body><div role="main">
  <h1 class="DUwDvf">Bright Smile Dental Clinic</h1>
  <button jsaction="pane.rating.category">Dental clinic</button>
  <div class="F7nice">
    <span aria-hidden="true">4.6</span>
    <span aria-label="1,234 reviews"></span>
  </div>
  <button data-item-id="address" aria-label="Address: 12 Shahrah-e-Faisal, Karachi">
    12 Shahrah-e-Faisal, Karachi</button>
  <button data-item-id="phone:tel:+922134567890" aria-label="Phone: +92 21 3456 7890">
    +92 21 3456 7890</button>
  <a data-item-id="authority" href="https://brightsmile.example.pk">Website</a>
</div></body></html>
"""

SAMPLE_URL = ("https://www.google.com/maps/place/Bright+Smile+Dental/"
              "data=!4m2!3m1!1s0x3eb33e06:0x1a2b3c4d!3d24.86!4d67.02")


# -- extractor --------------------------------------------------------------

def test_extractor_reads_all_fields():
    rec = Extractor().extract(RawCapture(url=SAMPLE_URL, html=SAMPLE_HTML))
    assert rec is not None
    assert rec.name == "Bright Smile Dental Clinic"
    assert rec.category == "Dental clinic"
    assert rec.place_id == "0x3eb33e06:0x1a2b3c4d"
    assert rec.rating == 4.6
    assert rec.review_count == 1234
    assert rec.phone == "+922134567890"
    assert rec.website == "https://brightsmile.example.pk"
    assert rec.coords.lat == 24.86 and rec.coords.lng == 67.02


def test_extractor_returns_none_without_identity():
    assert Extractor().extract(RawCapture(url="https://x.test", html="<html></html>")) is None


def test_extractor_drift_report_flags_missing_fields():
    ex = Extractor()
    ex.extract(RawCapture(url=SAMPLE_URL, html="<h1 class='DUwDvf'>Only Name</h1>"))
    drift = ex.drift_report()
    assert drift["name"] == 0.0          # name hit
    assert drift["phone"] == 1.0         # phone missed


# -- validator --------------------------------------------------------------

def test_validator_normalizes_phone_to_e164():
    v = Validator(default_region="PK")
    rec = v.clean(BusinessRecord(place_id="p", name="Clinic", phone="021 3456 7890"))
    assert rec.phone_e164 == "+922134567890"


def test_validator_rejects_junk():
    assert Validator().clean(BusinessRecord(place_id="p", name=" ")) is None


def test_region_from_location():
    assert region_from_location("Karachi, Pakistan") == "PK"
    assert region_from_location("London, UK") == "GB"
    assert region_from_location("Atlantis") is None


# -- strategist -------------------------------------------------------------

def test_strategist_text_fallback_without_geocoder():
    tiles = Strategist(CosConfig().strategist).initial_tiles("Nowhere")
    assert len(tiles) == 1 and tiles[0].bbox is None


def test_strategist_subdivides_capped_tile():
    cfg = CosConfig().strategist
    strat = Strategist(cfg)
    bbox = BoundingBox(south=24.7, west=66.9, north=25.0, east=67.2)
    tile = SearchTile(tile_id="t0", bbox=bbox, result_count=cfg.cap_threshold, depth=0)
    assert strat.should_subdivide(tile) is True
    kids = strat.subdivide(tile)
    assert len(kids) == 4
    assert all(k.depth == 1 for k in kids)


def test_strategist_stops_at_max_depth():
    cfg = CosConfig().strategist
    strat = Strategist(cfg)
    bbox = BoundingBox(south=0, west=0, north=1, east=1)
    deep = SearchTile(tile_id="t", bbox=bbox,
                      result_count=cfg.cap_threshold, depth=cfg.max_tile_depth)
    assert strat.should_subdivide(deep) is False


# -- orchestrator end-to-end (fake fetcher, no network) ---------------------

class FakeFetcher:
    """Returns 3 place URLs, one of which is a duplicate place_id."""
    def __init__(self, config, governor):
        pass

    def start(self): pass
    def stop(self): pass
    def __enter__(self): return self
    def __exit__(self, *e): pass

    def search_tile(self, query, tile, max_results):
        return ["u1", "u2", "u3"]

    def fetch_place(self, url):
        html = SAMPLE_HTML
        sig = {"u1": "0xaaaa:0x1111", "u2": "0xbbbb:0x2222", "u3": "0xaaaa:0x1111"}[url]
        url_full = f"https://www.google.com/maps/place/Biz/data=!1s{sig}!3d24.8!4d67.0"
        return RawCapture(url=url_full, html=html)


@pytest.fixture
def store(tmp_path):
    from cos.modules.storage import SqliteStore
    s = SqliteStore(tmp_path / "cos.db")
    yield s
    s.close()


def test_orchestrator_end_to_end_dedupes(monkeypatch, store):
    import cos.core.orchestrator as orch_mod
    monkeypatch.setattr(orch_mod, "create_fetcher",
                        lambda config, governor: FakeFetcher(config, governor))

    orch = orch_mod.Orchestrator(CosConfig(), store)
    report = orch.start_run(RunOptions(keyword="dentist", location="Karachi, Pakistan",
                                       enrich=False))
    assert report.status.value == "completed"
    assert report.found == 3          # 3 fetched
    assert report.unique == 2         # 1 duplicate collapsed
    assert store.count_leads(report.run_id) == 2
