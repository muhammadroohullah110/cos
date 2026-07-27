"""Phase 6 tests: the AI layer degrades gracefully without a key, and each
feature parses AI output correctly when a (faked) provider is present."""

from cos.core.config import CosConfig
from cos.core.contracts import BusinessRecord, Enrichment, Lead
from cos.ai.lead_scorer import LeadScorer, heuristic_score
from cos.ai.query_expander import make_expander, _offline
from cos.ai.selector_healer import SelectorHealer


class FakeProvider:
    """Stands in for AiProvider; returns a scripted completion."""
    def __init__(self, reply):
        self.ready = reply is not None
        self._reply = reply

    def complete(self, system, prompt, *, max_tokens=1024):
        return self._reply


def _lead(name="Biz", email=True, phone=True, website=True, rating=4.5):
    return Lead(
        business=BusinessRecord(place_id=name, name=name,
                                phone_e164="+92300" if phone else None,
                                website="https://x.pk" if website else None,
                                rating=rating),
        enrichment=Enrichment(emails=["a@x.pk"] if email else []),
    )


# -- graceful degradation (no key) -----------------------------------------

def test_offline_expander_without_key(monkeypatch):
    import cos.ai.query_expander as qe
    monkeypatch.setattr(qe, "AiProvider", lambda config: FakeProvider(None))
    expander = make_expander(CosConfig())
    assert "dental clinic" in expander("dentist")
    assert expander("nonexistent-niche") == []


def test_offline_synonyms_table():
    assert "crossfit box" in _offline("gym")
    assert _offline("GYM") == _offline("gym")           # case-insensitive


def test_healer_disabled_without_key(monkeypatch):
    import cos.ai.selector_healer as sh
    monkeypatch.setattr(sh, "AiProvider", lambda config: FakeProvider(None))
    healer = SelectorHealer(CosConfig())
    assert healer.ready is False
    assert healer.propose({"phone": 1.0}, ["<html></html>"]) is None


# -- heuristic scoring (no key) --------------------------------------------

def test_heuristic_score_rewards_reachability():
    strong = heuristic_score(_lead(email=True, phone=True, website=True))
    weak = heuristic_score(_lead(email=False, phone=False, website=False, rating=None))
    assert strong > weak
    assert 0 <= weak <= strong <= 1


def test_scorer_sets_scores_without_key(monkeypatch):
    import cos.ai.lead_scorer as ls
    monkeypatch.setattr(ls, "AiProvider", lambda config: FakeProvider(None))
    leads = LeadScorer(CosConfig()).score([_lead(), _lead(email=False)])
    assert all(l.score is not None for l in leads)


# -- AI paths (faked provider) ---------------------------------------------

def test_ai_expander_parses_json(monkeypatch):
    import cos.ai.query_expander as qe
    reply = 'Sure: ["fitness center", "crossfit", "health club"]'
    monkeypatch.setattr(qe, "AiProvider", lambda config: FakeProvider(reply))
    expander = make_expander(CosConfig())
    assert expander("gym") == ["fitness center", "crossfit", "health club"]


def test_ai_scorer_blends_fit(monkeypatch):
    import cos.ai.lead_scorer as ls
    reply = '[{"i": 0, "fit": 100, "tag": "hot"}]'
    monkeypatch.setattr(ls, "AiProvider", lambda config: FakeProvider(reply))
    scorer = LeadScorer(CosConfig(), offer="web design for clinics")
    (lead,) = scorer.score([_lead()])
    assert lead.score > 0
    assert "hot" in lead.tags


def test_healer_parses_and_filters_proposal(monkeypatch):
    import cos.ai.selector_healer as sh
    reply = ('{"phone": [{"selector": "a.new-phone", "attr": "href", '
             '"regex": "tel:(.+)"}], "bogus": [{"no_selector": 1}]}')
    monkeypatch.setattr(sh, "AiProvider", lambda config: FakeProvider(reply))
    healer = SelectorHealer(CosConfig())
    proposal = healer.propose({"phone": 1.0, "name": 0.0}, ["<html>x</html>"])
    assert "phone" in proposal
    assert "bogus" not in proposal                      # not a drifting field
    assert proposal["phone"][0]["selector"] == "a.new-phone"
