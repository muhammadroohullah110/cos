"""Query expansion: "gym" -> ["fitness center", "crossfit", "health club"].

Two tiers. A built-in synonym table works with no AI key at all; when a key
is present, the AI expander adds locale-aware and long-tail variants. Both
share the `expander(keyword) -> list[str]` contract the QueryBuilder expects.
"""

from __future__ import annotations

import json
import logging

from cos.core.config import CosConfig
from cos.ai.provider import AiProvider

log = logging.getLogger("cos.ai.expander")

# Offline fallback — common niches. Keeps expansion useful without a key.
_SYNONYMS: dict[str, list[str]] = {
    "gym": ["fitness center", "crossfit box", "health club"],
    "dentist": ["dental clinic", "dental surgery", "orthodontist"],
    "restaurant": ["cafe", "diner", "eatery"],
    "salon": ["hair salon", "beauty parlour", "barber shop"],
    "lawyer": ["law firm", "attorney", "legal services"],
    "plumber": ["plumbing services", "plumbing contractor"],
    "electrician": ["electrical services", "electrical contractor"],
    "accountant": ["accounting firm", "bookkeeping services", "tax consultant"],
    "real estate": ["real estate agency", "property dealer", "realtor"],
    "clinic": ["medical center", "healthcare clinic", "polyclinic"],
}


def _offline(keyword: str) -> list[str]:
    return _SYNONYMS.get(keyword.strip().lower(), [])


def make_expander(config: CosConfig):
    """Return an expander callable. Uses AI when configured, else synonyms."""
    provider = AiProvider(config)

    def expander(keyword: str) -> list[str]:
        if provider.ready:
            ai = _ai_expand(provider, keyword)
            if ai:
                return ai
        return _offline(keyword)

    return expander


def _ai_expand(provider, keyword: str) -> list[str]:
    system = ("You expand a business-category search term into close synonyms "
              "that Google Maps users and business listings actually use. "
              "Reply ONLY with a JSON array of 3-5 short strings, no prose.")
    out = provider.complete(system, f"Term: {keyword}", max_tokens=200)
    if not out:
        return []
    try:
        start, end = out.find("["), out.rfind("]")
        data = json.loads(out[start:end + 1])
        return [str(x).strip() for x in data if str(x).strip()][:5]
    except (ValueError, json.JSONDecodeError):
        log.info("could not parse AI expansion: %r", out[:120])
        return []
