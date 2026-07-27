from cos.modules.fetcher.base import Fetcher
from cos.modules.fetcher.governor import Governor


def create_fetcher(config, governor: Governor) -> Fetcher:
    """Factory — the one place that knows which fetcher implementations exist."""
    name = config.fetcher.implementation
    if name == "playwright":
        from cos.modules.fetcher.playwright_fetcher import PlaywrightFetcher
        return PlaywrightFetcher(config, governor)
    raise ValueError(f"unknown fetcher implementation: {name!r}")


__all__ = ["Fetcher", "Governor", "create_fetcher"]
