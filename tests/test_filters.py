"""Tests for lead-targeting filters (pure logic + end-to-end prune)."""

import pytest

from cos.core.contracts import BusinessRecord, RunFilters, RunOptions
from cos.core.filters import record_passes


def _rec(**kw):
    base = dict(place_id="p", name="Biz")
    base.update(kw)
    return BusinessRecord(**base)


# -- website presence (the headline filter) ---------------------------------

def test_without_website_keeps_only_no_site():
    f = RunFilters(website="without")
    assert record_passes(_rec(website=None), f) is True
    assert record_passes(_rec(website="https://x.pk"), f) is False


def test_with_website_keeps_only_has_site():
    f = RunFilters(website="with")
    assert record_passes(_rec(website="https://x.pk"), f) is True
    assert record_passes(_rec(website=None), f) is False


def test_any_website_passes_both():
    f = RunFilters(website="any")
    assert record_passes(_rec(website=None), f) is True
    assert record_passes(_rec(website="https://x.pk"), f) is True


# -- rating / reviews: present-and-fails rejects, missing passes -------------

def test_min_rating():
    f = RunFilters(min_rating=4.0)
    assert record_passes(_rec(rating=4.5), f) is True
    assert record_passes(_rec(rating=3.2), f) is False
    assert record_passes(_rec(rating=None), f) is True      # unknown -> keep


def test_max_rating_for_reputation_help_leads():
    f = RunFilters(max_rating=3.5)
    assert record_passes(_rec(rating=3.0), f) is True
    assert record_passes(_rec(rating=4.8), f) is False


def test_review_bounds():
    assert record_passes(_rec(review_count=5), RunFilters(max_reviews=10)) is True
    assert record_passes(_rec(review_count=500), RunFilters(max_reviews=10)) is False
    assert record_passes(_rec(review_count=None), RunFilters(min_reviews=10)) is True


def test_require_phone():
    f = RunFilters(require_phone=True)
    assert record_passes(_rec(phone_e164="+92300"), f) is True
    assert record_passes(_rec(phone=None, phone_e164=None), f) is False


def test_combined_filters():
    f = RunFilters(website="without", min_rating=4.0, require_phone=True)
    good = _rec(website=None, rating=4.6, phone_e164="+92300")
    assert record_passes(good, f) is True
    assert record_passes(_rec(website="https://x", rating=4.6, phone_e164="+92300"), f) is False


# -- end-to-end: website filter + require_email prune -----------------------

@pytest.fixture
def store(tmp_path):
    from cos.modules.storage import SqliteStore
    s = SqliteStore(tmp_path / "cos.db")
    yield s
    s.close()


class FilterFetcher:
    """Two places: one with a website, one without."""
    def __init__(self, config, governor): pass
    def start(self): pass
    def stop(self): pass
    def __enter__(self): return self
    def __exit__(self, *e): pass

    def search_tile(self, query, tile, max_results):
        return ["with", "without"]

    def fetch_place(self, url):
        from cos.core.contracts import RawCapture
        site = "<a data-item-id='authority' href='https://has-site.pk'>w</a>" if url == "with" else ""
        sig = "0xaaaa:0x1" if url == "with" else "0xbbbb:0x2"
        html = f"<h1 class='DUwDvf'>Biz {url}</h1>{site}"
        return RawCapture(url=f"https://www.google.com/maps/place/Biz/data=!1s{sig}!3d24!4d67",
                          html=html)


def test_orchestrator_without_website_filter(monkeypatch, store):
    import cos.core.orchestrator as orch_mod
    from cos.core.config import CosConfig
    monkeypatch.setattr(orch_mod, "create_fetcher",
                        lambda config, governor: FilterFetcher(config, governor))
    orch = orch_mod.Orchestrator(CosConfig(), store)
    report = orch.start_run(RunOptions(
        keyword="x", location="Karachi", enrich=False,
        filters=RunFilters(website="without")))
    assert report.status.value == "completed"
    leads = store.get_leads(report.run_id)
    assert len(leads) == 1
    assert leads[0].business.website is None     # only the no-website business kept
