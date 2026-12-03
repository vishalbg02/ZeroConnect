"""In-memory, content-free telemetry for the active browser room."""

from collections import Counter, defaultdict
from datetime import datetime, timezone
from time import monotonic


class RoomMetrics:
    """Called under the room lock."""

    def __init__(self) -> None:
        self._started = monotonic()
        self._totals: Counter[str] = Counter()
        self._buckets: dict[int, Counter[str]] = defaultdict(Counter)
        self._peak = 0

    def record(self, event: str, amount: int = 1) -> None:
        bucket = int((monotonic() - self._started) // 300)
        self._totals[event] += amount
        self._buckets[bucket][event] += amount

    def approved_peak(self, size: int) -> None:
        self._peak = max(self._peak, size)

    def snapshot(self) -> dict:
        return {
            "observed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "elapsed_seconds": int(monotonic() - self._started),
            "peak_approved_guests": self._peak,
            "counts": dict(self._totals),
            "timeline": [{"minute": i * 5, **events} for i, events in sorted(self._buckets.items())],
        }
