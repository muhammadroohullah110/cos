"""In-process event bus.

Modules publish progress events; subscribers (CLI printer, dashboard
websocket, run ledger) consume them. Keeps modules unaware of *who* is
listening — publishing is fire-and-forget and never raises.
"""

from __future__ import annotations

import logging
import threading
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

log = logging.getLogger("cos.events")


@dataclass
class Event:
    topic: str                          # e.g. "run.progress", "tile.done", "lead.found"
    run_id: str | None = None
    data: dict[str, Any] = field(default_factory=dict)
    ts: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def to_dict(self) -> dict:
        return {"topic": self.topic, "run_id": self.run_id,
                "data": self.data, "ts": self.ts.isoformat()}


Handler = Callable[[Event], None]


class EventBus:
    def __init__(self) -> None:
        self._subs: dict[str, list[Handler]] = defaultdict(list)
        self._lock = threading.Lock()

    def subscribe(self, topic: str, handler: Handler) -> None:
        """Subscribe to a topic. Topic "*" receives every event."""
        with self._lock:
            self._subs[topic].append(handler)

    def unsubscribe(self, topic: str, handler: Handler) -> None:
        with self._lock:
            if handler in self._subs.get(topic, []):
                self._subs[topic].remove(handler)

    def publish(self, topic: str, run_id: str | None = None, **data: Any) -> None:
        event = Event(topic=topic, run_id=run_id, data=data)
        with self._lock:
            handlers = list(self._subs.get(topic, [])) + list(self._subs.get("*", []))
        for handler in handlers:
            try:
                handler(event)
            except Exception:                       # noqa: BLE001
                log.exception("event handler failed for topic %s", topic)


# Single shared bus for the process. Modules import this, not each other.
bus = EventBus()
