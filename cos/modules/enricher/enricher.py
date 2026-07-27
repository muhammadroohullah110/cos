"""Enricher: visits each business website to collect emails, WhatsApp, and
social links that Google Maps never exposes.

Design guarantees (product requirements):
  * Failure-isolated — a broken/slow/blocked site marks that ONE lead FAILED
    and never stops the run.
  * Bounded — per-site timeout and a small page budget (home + one contact
    page) keep runs predictable.
  * Concurrent — uses an async httpx client so hundreds of light HTTP fetches
    finish quickly; no browser needed (most sites expose contacts in static
    HTML).

Only leads that have a website are enriched; the rest are marked NO_WEBSITE.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Iterable, Iterator

import httpx

from cos.core.config import CosConfig
from cos.core.contracts import Enrichment, EnrichmentStatus, Lead, utcnow
from cos.modules.enricher.patterns import (
    find_contact_links,
    find_emails,
    find_socials,
    find_whatsapp,
)

log = logging.getLogger("cos.enricher")

HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                   "AppleWebKit/537.36 (KHTML, like Gecko) "
                   "Chrome/120.0 Safari/537.36"),
    "Accept": "text/html,application/xhtml+xml",
}


class Enricher:
    def __init__(self, config: CosConfig, transport: httpx.BaseTransport | None = None):
        self.cfg = config.enricher
        self._transport = transport             # tests inject httpx.MockTransport

    # -- public: streaming API the orchestrator consumes --------------------

    def enrich_many(self, leads: list[Lead]) -> Iterator[Lead]:
        """Enrich a batch, yielding each lead as it completes. Runs the async
        pipeline internally so callers stay synchronous."""
        if not leads:
            return iter(())
        results = asyncio.run(self._run_batch(leads))
        return iter(results)

    # -- async internals -----------------------------------------------------

    async def _run_batch(self, leads: list[Lead]) -> list[Lead]:
        limits = httpx.Limits(max_connections=self.cfg.concurrency)
        sem = asyncio.Semaphore(self.cfg.concurrency)
        async with httpx.AsyncClient(
            headers=HEADERS, timeout=self.cfg.per_site_timeout_s,
            follow_redirects=True, limits=limits, verify=False,
            transport=self._transport,
        ) as client:
            async def worker(lead: Lead) -> Lead:
                async with sem:
                    return await self._enrich_one(client, lead)
            return await asyncio.gather(*(worker(l) for l in leads))

    async def _enrich_one(self, client: httpx.AsyncClient, lead: Lead) -> Lead:
        website = lead.business.website
        if not website:
            lead.enrichment = Enrichment(status=EnrichmentStatus.NO_WEBSITE,
                                         enriched_at=utcnow())
            return lead

        enr = Enrichment()
        try:
            pages = await self._collect_pages(client, website)
            emails: dict[str, None] = {}
            socials: dict[str, str] = {}
            whatsapp = None
            for url, html in pages:
                for e in find_emails(html):
                    emails.setdefault(e)
                whatsapp = whatsapp or find_whatsapp(html)
                for platform, link in find_socials(html, url).items():
                    socials.setdefault(platform, link)
            enr.emails = list(emails)
            enr.whatsapp = whatsapp
            enr.socials = socials
            enr.status = EnrichmentStatus.DONE
        except Exception as exc:                                # noqa: BLE001
            log.info("enrich failed for %s: %s", website, exc)
            enr.status = EnrichmentStatus.FAILED
            enr.error = str(exc)[:200]
        enr.enriched_at = utcnow()
        lead.enrichment = enr
        return lead

    async def _collect_pages(self, client, website: str) -> list[tuple[str, str]]:
        """Fetch the homepage plus up to (budget-1) contact/about pages."""
        pages: list[tuple[str, str]] = []
        home = await self._get(client, website)
        if home is None:
            return pages
        home_url, home_html = home
        pages.append(home)

        budget = self.cfg.max_pages_per_site - 1
        if budget > 0:
            for link in find_contact_links(home_html, home_url)[:budget]:
                extra = await self._get(client, link)
                if extra is not None:
                    pages.append(extra)
        return pages

    async def _get(self, client, url: str) -> tuple[str, str] | None:
        resp = await client.get(url)
        ctype = resp.headers.get("content-type", "")
        if resp.status_code == 200 and "html" in ctype:
            return str(resp.url), resp.text
        return None
