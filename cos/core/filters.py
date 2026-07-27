"""Lead-targeting filter logic — pure and testable.

Rule of thumb: a filter only *rejects* when the relevant data is present and
fails. Missing data passes (we can't judge what Google didn't show) — except
website presence, which is directly determinable (no website field = a
no-website business, exactly the lead a web agency wants).
"""

from __future__ import annotations

from cos.core.contracts import BusinessRecord, RunFilters


def record_passes(record: BusinessRecord, f: RunFilters) -> bool:
    """Structural filters evaluated from Maps data, before enrichment."""
    has_site = bool(record.website)
    if f.website == "without" and has_site:
        return False
    if f.website == "with" and not has_site:
        return False

    if f.min_rating is not None and record.rating is not None and record.rating < f.min_rating:
        return False
    if f.max_rating is not None and record.rating is not None and record.rating > f.max_rating:
        return False

    if f.min_reviews is not None and record.review_count is not None and record.review_count < f.min_reviews:
        return False
    if f.max_reviews is not None and record.review_count is not None and record.review_count > f.max_reviews:
        return False

    if f.require_phone and not (record.phone_e164 or record.phone):
        return False

    return True
