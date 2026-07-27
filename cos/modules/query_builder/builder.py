"""Query Builder: user intent -> list of SearchQuery.

v1 is intentionally thin: one keyword, one location. The AI Query
Expander (Phase 6) plugs in here to add synonyms/translations — the
orchestrator never changes.
"""

from __future__ import annotations

from cos.core.contracts import RunOptions, SearchQuery


class QueryBuilder:
    def __init__(self, expander=None):
        """expander: optional callable(keyword) -> list[str] extra keywords."""
        self.expander = expander

    def build(self, options: RunOptions) -> list[SearchQuery]:
        keywords = [options.keyword.strip()]
        if options.expand_queries and self.expander:
            for extra in self.expander(options.keyword):
                if extra.lower() not in {k.lower() for k in keywords}:
                    keywords.append(extra)
        return [SearchQuery(keyword=k, location_text=options.location.strip())
                for k in keywords]
