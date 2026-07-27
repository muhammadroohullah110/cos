"""Rate-limit governor — one central authority for pacing.

Every fetcher (and the enricher) asks the governor before touching the
network, so human-like pacing rules live in exactly one place.
"""

from __future__ import annotations

import random
import time

from cos.core.config import PacingConfig
from cos.core.errors import FetchBlockedError


class Governor:
    def __init__(self, pacing: PacingConfig):
        self.pacing = pacing
        self._block_count = 0

    def pause_search(self) -> None:
        """Delay before a search/feed-scroll action."""
        time.sleep(random.uniform(self.pacing.min_delay_s, self.pacing.max_delay_s))

    def pause_detail(self) -> None:
        """Delay before opening a place detail page."""
        time.sleep(random.uniform(self.pacing.detail_min_delay_s,
                                  self.pacing.detail_max_delay_s))

    def on_success(self) -> None:
        self._block_count = 0

    def on_block(self) -> None:
        """Called when Google shows a block signal. Sleeps with exponential
        backoff; raises FetchBlockedError once retries are exhausted."""
        self._block_count += 1
        if self._block_count > self.pacing.max_retries:
            raise FetchBlockedError(
                f"still blocked after {self.pacing.max_retries} backoff attempts")
        delay = min(self.pacing.backoff_base_s * (2 ** (self._block_count - 1)),
                    self.pacing.backoff_max_s)
        time.sleep(delay * random.uniform(0.8, 1.2))
