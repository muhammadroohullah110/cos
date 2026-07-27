"""Phase 0 tests: contracts, event bus, config, storage."""

import pytest

from cos.core.config import CosConfig, _deep_merge, load_config
from cos.core.contracts import (
    BoundingBox,
    BusinessRecord,
    Enrichment,
    EnrichmentStatus,
    Lead,
    RunOptions,
    RunReport,
    RunStatus,
    SearchTile,
    TileStatus,
)
from cos.core.errors import CosError, FetchBlockedError
from cos.core.events import EventBus
from cos.modules.storage import SqliteStore


# -- contracts --------------------------------------------------------------

def test_bbox_split_covers_parent():
    bbox = BoundingBox(south=24.0, west=66.0, north=25.0, east=67.0)
    children = bbox.split()
    assert len(children) == 4
    assert min(c.south for c in children) == bbox.south
    assert max(c.north for c in children) == bbox.north
    assert min(c.west for c in children) == bbox.west
    assert max(c.east for c in children) == bbox.east


def test_lead_roundtrip_json():
    lead = Lead(business=BusinessRecord(place_id="abc123", name="Test Dental"))
    restored = Lead.model_validate_json(lead.model_dump_json())
    assert restored.business.place_id == "abc123"
    assert restored.enrichment.status == EnrichmentStatus.PENDING


# -- errors -----------------------------------------------------------------

def test_error_carries_user_message_and_hint():
    err = FetchBlockedError("429 from google")
    d = err.to_dict()
    assert d["error"] == "FetchBlockedError"
    assert "limiting requests" in d["user_message"]
    assert d["hint"]
    assert isinstance(err, CosError)


# -- events -----------------------------------------------------------------

def test_event_bus_topic_and_wildcard():
    bus = EventBus()
    seen = []
    bus.subscribe("tile.done", lambda e: seen.append(("topic", e.data["n"])))
    bus.subscribe("*", lambda e: seen.append(("wild", e.topic)))
    bus.publish("tile.done", run_id="r1", n=5)
    bus.publish("other", run_id="r1")
    assert ("topic", 5) in seen
    assert ("wild", "tile.done") in seen
    assert ("wild", "other") in seen


def test_event_bus_handler_error_isolated():
    bus = EventBus()
    seen = []
    bus.subscribe("x", lambda e: 1 / 0)
    bus.subscribe("x", lambda e: seen.append(1))
    bus.publish("x")               # must not raise
    assert seen == [1]


# -- config -----------------------------------------------------------------

def test_config_defaults_and_merge():
    cfg = CosConfig()
    assert cfg.pacing.min_delay_s > 0
    assert cfg.dashboard.port == 8321
    merged = _deep_merge({"a": {"b": 1, "c": 2}}, {"a": {"b": 9}})
    assert merged == {"a": {"b": 9, "c": 2}}


def test_load_config_with_overrides():
    cfg = load_config({"fetcher": {"headless": False}})
    assert cfg.fetcher.headless is False


# -- storage ----------------------------------------------------------------

@pytest.fixture
def store(tmp_path):
    s = SqliteStore(tmp_path / "cos.db")
    yield s
    s.close()


def _report(run_id="run1"):
    return RunReport(run_id=run_id,
                     options=RunOptions(keyword="dentist", location="Karachi"))


def test_run_save_and_resume(store):
    report = _report()
    report.status = RunStatus.SEARCHING
    store.save_run(report)
    assert store.get_run("run1").options.keyword == "dentist"
    assert store.find_resumable_run().run_id == "run1"
    report.status = RunStatus.COMPLETED
    store.save_run(report)
    assert store.find_resumable_run() is None


def test_tile_checkpointing(store):
    bbox = BoundingBox(south=0, west=0, north=1, east=1)
    store.save_tile("run1", SearchTile(tile_id="t1", bbox=bbox))
    store.save_tile("run1", SearchTile(tile_id="t2", bbox=bbox, status=TileStatus.DONE))
    pending = store.get_tiles("run1", TileStatus.PENDING)
    assert [t.tile_id for t in pending] == ["t1"]
    assert len(store.get_tiles("run1")) == 2


def test_lead_dedupe_and_enrichment(store):
    lead = Lead(business=BusinessRecord(place_id="p1", name="A"))
    assert store.upsert_lead("run1", lead) is True
    assert store.upsert_lead("run1", lead) is False          # duplicate
    assert store.count_leads("run1") == 1

    enr = Enrichment(emails=["a@b.com"], status=EnrichmentStatus.DONE)
    store.save_enrichment("run1", "p1", enr)
    done = store.get_leads("run1", EnrichmentStatus.DONE)
    assert len(done) == 1
    assert done[0].enrichment.emails == ["a@b.com"]
    assert store.get_leads("run1", EnrichmentStatus.PENDING) == []
