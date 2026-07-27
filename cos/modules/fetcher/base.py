"""Fetcher interface — the most swappable part of the bike.

Implementations only need these four methods. The orchestrator never sees
Playwright, HTTP clients, or any other transport detail.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from cos.core.contracts import RawCapture, SearchQuery, SearchTile


class Fetcher(ABC):

    @abstractmethod
    def start(self) -> None:
        """Acquire resources (browser, session...)."""

    @abstractmethod
    def stop(self) -> None:
        """Release resources. Must be safe to call twice."""

    @abstractmethod
    def search_tile(self, query: SearchQuery, tile: SearchTile,
                    max_results: int) -> list[str]:
        """Run the search for one tile and return place-detail URLs (deduped,
        in feed order). Raises FetchBlockedError / FetchError."""

    @abstractmethod
    def fetch_place(self, url: str) -> RawCapture:
        """Load one place detail page and return its raw HTML."""

    def __enter__(self) -> "Fetcher":
        self.start()
        return self

    def __exit__(self, *exc) -> None:
        self.stop()
