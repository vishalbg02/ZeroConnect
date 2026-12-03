from pathlib import Path

import pytest

from zeroconnect.analytics import insights, snapshot, transfer_status_distribution, throughput_summary
from zeroconnect.db import Database


def test_analytics_uses_recorded_transfers(tmp_path: Path) -> None:
    database = Database(tmp_path / "test.sqlite3")
    database.create_transfer({"transfer_id": "ok", "peer_id": "p", "filename": "a.txt", "size": 10, "status": "completed", "average_bps": 100})
    database.create_transfer({"transfer_id": "bad", "peer_id": "p", "filename": "b.txt", "size": 10, "status": "failed", "average_bps": 0})
    distribution = {row["status"]: row["count"] for row in transfer_status_distribution(database)}
    assert distribution == {"completed": 1, "failed": 1}
    assert throughput_summary(database)["completed_count"] == 1
    assert insights(database)


def test_session_timing_excludes_unconnected_and_incomplete_durations(tmp_path: Path) -> None:
    database = Database(tmp_path / "test.sqlite3")
    start = "2026-12-03T10:00:00+00:00"
    database.create_session({"peer_id": "p", "state": "closed", "started_at": start,
                             "connected_at": "2026-12-03T10:00:02+00:00", "ended_at": "2026-12-03T10:03:02+00:00"})
    database.create_session({"peer_id": "p", "state": "active", "started_at": start,
                             "connected_at": "2026-12-03T10:00:04+00:00"})
    database.create_session({"peer_id": "p", "state": "failed", "started_at": start})
    timing, = snapshot(database)["connection_timing"]
    assert timing["connection_samples"] == 2
    assert timing["connect_seconds"] == pytest.approx(3, abs=0.001)
    assert timing["session_samples"] == 1
    assert timing["session_seconds"] == pytest.approx(180, abs=0.001)
