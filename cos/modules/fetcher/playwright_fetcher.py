"""Playwright-based fetcher: drives a real Chromium against Google Maps.

Strategy per tile:
  1. Open a /maps/search/ URL (viewport-targeted when the tile has a bbox,
     plain text search otherwise).
  2. Scroll the results feed, collecting /maps/place/ links until the feed
     ends, stops growing, or max_results is reached.
  3. Detail pages are fetched one by one via fetch_place().

Block signals (captcha / sorry page) are reported to the Governor, which
backs off and retries; extraction of data from HTML is NOT done here —
that is the Extractor's job.
"""

from __future__ import annotations

import logging
from urllib.parse import quote

from playwright.sync_api import (
    Browser,
    BrowserContext,
    Page,
    Playwright,
    TimeoutError as PlaywrightTimeout,
    sync_playwright,
)

from cos.core.config import CosConfig
from cos.core.contracts import RawCapture, SearchQuery, SearchTile
from cos.core.errors import FetchError
from cos.modules.fetcher.base import Fetcher
from cos.modules.fetcher.governor import Governor

log = logging.getLogger("cos.fetcher")

FEED_SELECTOR = "div[role='feed']"
PLACE_LINK_SELECTOR = f"{FEED_SELECTOR} a[href*='/maps/place/']"
END_OF_LIST_MARKERS = ("reached the end of the list",)
BLOCK_URL_MARKERS = ("/sorry/", "consent.google.com/ml")


class PlaywrightFetcher(Fetcher):
    def __init__(self, config: CosConfig, governor: Governor):
        self.config = config
        self.governor = governor
        self._pw: Playwright | None = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self._page: Page | None = None

    # -- lifecycle ----------------------------------------------------------

    def start(self) -> None:
        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(headless=self.config.fetcher.headless)
        self._context = self._browser.new_context(
            locale=self.config.fetcher.locale,
            viewport={"width": 1440, "height": 900},
        )
        self._context.set_default_timeout(self.config.fetcher.timeout_s * 1000)
        self._page = self._context.new_page()

    def stop(self) -> None:
        for closer in (self._context, self._browser):
            try:
                if closer:
                    closer.close()
            except Exception:                                   # noqa: BLE001
                pass
        if self._pw:
            try:
                self._pw.stop()
            except Exception:                                   # noqa: BLE001
                pass
        self._pw = self._browser = self._context = self._page = None

    @property
    def page(self) -> Page:
        if self._page is None:
            raise FetchError("fetcher not started")
        return self._page

    # -- navigation helpers -------------------------------------------------

    def _tile_url(self, query: SearchQuery, tile: SearchTile) -> str:
        if tile.bbox is not None:
            c = tile.bbox.center
            zoom = 12 + tile.depth * 2          # deeper tiles => tighter viewport
            return (f"https://www.google.com/maps/search/{quote(query.keyword)}/"
                    f"@{c.lat:.6f},{c.lng:.6f},{zoom}z?hl=en")
        text = f"{query.keyword} in {query.location_text}"
        return f"https://www.google.com/maps/search/{quote(text)}?hl=en"

    def _goto(self, url: str) -> None:
        """Navigate with block detection + governor backoff."""
        while True:
            try:
                response = self.page.goto(url, wait_until="domcontentloaded")
            except PlaywrightTimeout as exc:
                raise FetchError(f"timeout loading {url}") from exc
            self._maybe_accept_consent()
            blocked = any(marker in self.page.url for marker in BLOCK_URL_MARKERS)
            if response is not None and response.status == 429:
                blocked = True
            if not blocked:
                self.governor.on_success()
                return
            log.warning("block signal at %s — backing off", self.page.url)
            self.governor.on_block()            # sleeps; raises when exhausted

    def _maybe_accept_consent(self) -> None:
        """EU consent wall interstitial — pick the reject/minimal option."""
        if "consent.google.com" not in self.page.url:
            return
        for label in ("Reject all", "Alles ablehnen", "Accept all"):
            button = self.page.get_by_role("button", name=label)
            try:
                if button.count():
                    button.first.click()
                    self.page.wait_for_load_state("domcontentloaded")
                    return
            except Exception:                                   # noqa: BLE001
                continue

    # -- Fetcher interface ---------------------------------------------------

    def search_tile(self, query: SearchQuery, tile: SearchTile,
                    max_results: int) -> list[str]:
        self._goto(self._tile_url(query, tile))
        page = self.page

        # A very specific query can skip the feed and land directly on a place.
        if "/maps/place/" in page.url:
            return [page.url]

        try:
            page.wait_for_selector(FEED_SELECTOR)
        except PlaywrightTimeout:
            log.info("no results feed for tile %s (empty area?)", tile.tile_id)
            return []

        seen: dict[str, None] = {}          # insertion-ordered set
        stale_rounds = 0
        for _ in range(self.config.fetcher.max_scroll_rounds):
            for href in page.eval_on_selector_all(
                    PLACE_LINK_SELECTOR, "els => els.map(e => e.href)"):
                seen.setdefault(href)
            if len(seen) >= max_results:
                break
            feed_text = page.locator(FEED_SELECTOR).inner_text()
            if any(marker in feed_text.lower() for marker in END_OF_LIST_MARKERS):
                break
            before = len(seen)
            page.eval_on_selector(FEED_SELECTOR, "el => el.scrollBy(0, 2000)")
            self.governor.pause_search()
            stale_rounds = stale_rounds + 1 if len(seen) == before else 0
            if stale_rounds >= 5:
                break

        log.info("tile %s: %d place links", tile.tile_id, len(seen))
        return list(seen)[:max_results]

    def fetch_place(self, url: str) -> RawCapture:
        self.governor.pause_detail()
        self._goto(url)
        try:
            self.page.wait_for_selector("h1", state="attached")
        except PlaywrightTimeout:
            pass                                # extractor will report the miss
        return RawCapture(url=self.page.url, html=self.page.content())
