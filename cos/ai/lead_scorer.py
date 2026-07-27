"""Lead scoring: rate how promising each lead is for outreach.

Heuristic scoring works with no key (has-website, has-email, has-phone,
rating/review signals). With a key, an AI pass can re-rank against the user's
own offer description. Both write `lead.score` in [0, 1] and optional tags.
"""

from __future__ import annotations

import json
import logging

from cos.core.config import CosConfig
from cos.core.contracts import Lead
from cos.ai.provider import AiProvider

log = logging.getLogger("cos.ai.scorer")


def heuristic_score(lead: Lead) -> float:
    """Cheap, keyless score. Rewards reachability and social proof."""
    b, e = lead.business, lead.enrichment
    score = 0.0
    if e.emails:
        score += 0.35
    if b.phone_e164:
        score += 0.2
    if b.website:
        score += 0.15
    if e.whatsapp:
        score += 0.1
    if e.socials:
        score += min(0.1, 0.03 * len(e.socials))
    if b.rating is not None:
        score += min(0.1, (b.rating / 5) * 0.1)
    return round(min(score, 1.0), 3)


class LeadScorer:
    def __init__(self, config: CosConfig, offer: str | None = None):
        self.offer = offer
        self._provider = AiProvider(config)

    def score(self, leads: list[Lead]) -> list[Lead]:
        for lead in leads:
            lead.score = heuristic_score(lead)
        if self._provider.ready and self.offer:
            self._ai_rerank(leads)
        return leads

    def _ai_rerank(self, leads: list[Lead]) -> None:
        # Score in small batches to keep prompts cheap and parseable.
        for batch in _chunks(leads, 15):
            payload = [
                {"i": i, "name": l.business.name, "category": l.business.category,
                 "has_email": bool(l.enrichment.emails), "rating": l.business.rating}
                for i, l in enumerate(batch)
            ]
            system = ("You score sales leads 0-100 for fit against an offer. "
                      "Reply ONLY as a JSON array of {\"i\": int, \"fit\": int, "
                      "\"tag\": string}. Higher = better fit.")
            prompt = f"Offer: {self.offer}\nLeads: {json.dumps(payload)}"
            out = self._provider.complete(system, prompt, max_tokens=800)
            if not out:
                continue
            try:
                start, end = out.find("["), out.rfind("]")
                for row in json.loads(out[start:end + 1]):
                    lead = batch[int(row["i"])]
                    # blend AI fit with the heuristic so a bad AI call can't
                    # wipe out signal entirely
                    ai = max(0.0, min(1.0, float(row["fit"]) / 100))
                    lead.score = round(0.5 * (lead.score or 0) + 0.5 * ai, 3)
                    if row.get("tag"):
                        lead.tags.append(str(row["tag"])[:40])
            except (ValueError, KeyError, IndexError, json.JSONDecodeError):
                log.info("could not parse AI scoring batch")


def _chunks(items, n):
    for i in range(0, len(items), n):
        yield items[i:i + n]
