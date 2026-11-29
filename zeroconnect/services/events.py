"""Thread-safe event delivery between the network runtime and Streamlit."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from queue import Empty, Queue
from typing import Any


@dataclass(slots=True)
class Event:
    """An operational event that is safe to render in the UI."""

    kind: str
    payload: dict[str, Any] = field(default_factory=dict)
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


class EventBus:
    """Small non-blocking event bus shared by background services."""

    def __init__(self) -> None:
        self._queue: Queue[Event] = Queue()

    def publish(self, kind: str, **payload: Any) -> Event:
        event = Event(kind=kind, payload=payload)
        self._queue.put(event)
        return event

    def drain(self, limit: int = 100) -> list[Event]:
        events: list[Event] = []
        for _ in range(max(0, limit)):
            try:
                events.append(self._queue.get_nowait())
            except Empty:
                break
        return events

    def qsize(self) -> int:
        return self._queue.qsize()
