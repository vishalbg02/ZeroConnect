from pathlib import Path

from zeroconnect.analytics import insights, transfer_status_distribution, throughput_summary
from zeroconnect.db import Database


def test_analytics_uses_recorded_transfers(tmp_path: Path) -> None:
    database = Database(tmp_path / "test.sqlite3")
    database.create_transfer({"transfer_id": "ok", "peer_id": "p", "filename": "a.txt", "size": 10, "status": "completed", "average_bps": 100})
    database.create_transfer({"transfer_id": "bad", "peer_id": "p", "filename": "b.txt", "size": 10, "status": "failed", "average_bps": 0})
    distribution = {row["status"]: row["count"] for row in transfer_status_distribution(database)}
    assert distribution == {"completed": 1, "failed": 1}
    assert throughput_summary(database)["completed_count"] == 1
    assert insights(database)
