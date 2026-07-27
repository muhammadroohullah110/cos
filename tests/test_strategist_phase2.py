"""Phase 2 tests: geocoder (mocked HTTP) and adaptive subdivision driven
end-to-end through the orchestrator with a fake fetcher (no network)."""

import pytest

from cos.core.config import CosConfig
from cos.core.contracts import RawCapture, RunOptions, TileStatus
from cos.modules.storage import SqliteStore


# -- geocoder (mocked) ------------------------------------------------------

def test_geocoder_parses_bbox_and_caches(monkeypatch, tmp_path):
    from cos.modules.strategist import geocoder as gc_mod

    calls = {"n": 0}

    class FakeResp:
        def raise_for_status(self): pass
        def json(self):
            return [{"boundingbox": ["24.7", "25.0", "66.9", "67.3"]}]

    def fake_get(url, **kw):
        calls["n"] += 1
        return FakeResp()

    monkeypatch.setattr(gc_mod.httpx, "get", fake_get)
    monkeypatch.setattr(gc_mod, "DATA_DIR", tmp_path)
    monkeypatch.setattr(gc_mod.NominatimGeocoder, "_last_call", 0.0)

    geo = gc_mod.NominatimGeocoder()
    box = geo("Karachi, Pakistan")
    assert box.south == 24.7 and box.north == 25.0
    assert box.west == 66.9 and box.east == 67.3

    geo2 = gc_mod.NominatimGeocoder()          # fresh instance reads disk cache
    box2 = geo2("Karachi, Pakistan")
    assert box2.north == 25.0
    assert calls["n"] == 1                      # second lookup served from cache


def test_geocoder_empty_result_returns_none(monkeypatch, tmp_path):
    from cos.modules.strategist import geocoder as gc_mod

    class FakeResp:
        def raise_for_status(self): pass
        def json(self): return []

    monkeypatch.setattr(gc_mod.httpx, "get", lambda url, **kw: FakeResp())
    monkeypatch.setattr(gc_mod, "DATA_DIR", tmp_path)
    monkeypatch.setattr(gc_mod.NominatimGeocoder, "_last_call", 0.0)
    assert gc_mod.NominatimGeocoder()("Nowhere Land XYZ") is None


# -- adaptive subdivision end-to-end ---------------------------------------

def _capture(sig):
    html = f"<h1 class='DUwDvf'>Biz {sig}</h1>"
    url = f"https://www.google.com/maps/place/Biz/data=!1s{sig}!3d24.8!4d67.0"
    return RawCapture(url=url, html=html)


class GridFakeFetcher:
    """Parent tile returns >cap unique places (forces subdivision); each of the
    4 child tiles returns 3 more unique places. Proves grid tiling collects
    far more than a single capped search would."""

    def __init__(self, config, governor):
        self.cap = config.strategist.cap_threshold

    def start(self): pass
    def stop(self): pass
    def __enter__(self): return self
    def __exit__(self, *e): pass

    def search_tile(self, query, tile, max_results):
        if tile.depth == 0:
            return [f"root-{i}" for i in range(self.cap)]        # caps -> subdivide
        return [f"{tile.tile_id}-{i}" for i in range(3)]         # children add more

    def fetch_place(self, url):
        return _capture(f"0x{abs(hash(url)) % (16**8):08x}:0x0")


@pytest.fixture
def store(tmp_path):
    s = SqliteStore(tmp_path / "cos.db")
    yield s
    s.close()


def test_capped_tile_subdivides_and_collects_more(monkeypatch, store):
    import cos.core.orchestrator as orch_mod

    monkeypatch.setattr(orch_mod, "create_fetcher",
                        lambda config, governor: GridFakeFetcher(config, governor))

    cfg = CosConfig()
    cfg.strategist.cap_threshold = 12
    cfg.strategist.max_tile_depth = 1           # one level of subdivision

    # geocoder returns a real bbox so the initial tile has geography to split
    def geocoder(_):
        from cos.core.contracts import BoundingBox
        return BoundingBox(south=24.7, west=66.9, north=25.0, east=67.3)

    orch = orch_mod.Orchestrator(cfg, store, geocoder=geocoder)
    report = orch.start_run(RunOptions(keyword="dentist", location="Karachi",
                                       enrich=False))

    assert report.status.value == "completed"
    tiles = store.get_tiles(report.run_id)
    parent = [t for t in tiles if t.depth == 0][0]
    children = [t for t in tiles if t.depth == 1]
    assert parent.status == TileStatus.CAPPED
    assert len(children) == 4                    # quadrisected
    assert all(t.status == TileStatus.DONE for t in children)
    # 12 from parent + 4*3 from children = 24 unique places collected
    assert report.unique == 24
