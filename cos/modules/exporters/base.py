"""Exporter plugin interface + the shared Lead -> flat row mapping.

Every exporter consumes the SAME flat row shape, so CSV, Google Sheets, and
any future target (Valkyrie feed, Excel, webhook) present identical columns.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from cos.core.contracts import Lead

# Column order is the product's public contract — keep it stable.
ROW_FIELDS = [
    "name", "category", "phone", "phone_e164", "email", "extra_emails",
    "whatsapp", "website", "address", "rating", "review_count",
    "facebook", "instagram", "linkedin", "twitter", "youtube", "tiktok",
    "latitude", "longitude", "maps_url", "keyword", "score",
]


def lead_to_row(lead: Lead) -> dict[str, str]:
    b = lead.business
    e = lead.enrichment
    emails = e.emails or []
    socials = e.socials or {}
    return {
        "name": b.name or "",
        "category": b.category or "",
        "phone": b.phone or "",
        "phone_e164": b.phone_e164 or "",
        "email": emails[0] if emails else "",
        "extra_emails": ", ".join(emails[1:]) if len(emails) > 1 else "",
        "whatsapp": e.whatsapp or "",
        "website": b.website or "",
        "address": b.address or "",
        "rating": str(b.rating) if b.rating is not None else "",
        "review_count": str(b.review_count) if b.review_count is not None else "",
        "facebook": socials.get("facebook", ""),
        "instagram": socials.get("instagram", ""),
        "linkedin": socials.get("linkedin", ""),
        "twitter": socials.get("twitter", ""),
        "youtube": socials.get("youtube", ""),
        "tiktok": socials.get("tiktok", ""),
        "latitude": str(b.coords.lat) if b.coords else "",
        "longitude": str(b.coords.lng) if b.coords else "",
        "maps_url": b.source_url or "",
        "keyword": b.keyword or "",
        "score": str(lead.score) if lead.score is not None else "",
    }


class Exporter(ABC):
    name: str = "base"

    @abstractmethod
    def export(self, run_id: str, leads: list[Lead]) -> str:
        """Write all leads to the target. Returns a human-readable location
        (file path or sheet URL). Raises ExportError on failure."""

    @staticmethod
    def rows(leads: list[Lead]) -> list[dict[str, str]]:
        return [lead_to_row(l) for l in leads]
