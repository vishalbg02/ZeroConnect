from pathlib import Path

from zeroconnect.db import Database


def test_database_persists_records(tmp_path: Path) -> None:
    database = Database(tmp_path / "test.sqlite3")
    database.set_setting("theme", "dark")
    database.upsert_peer({"peer_id": "peer-1", "display_name": "Peer", "host": "127.0.0.1", "port": 9001, "fingerprint": "abc", "status": "online"})
    database.create_transfer({"transfer_id": "transfer-1", "peer_id": "peer-1", "direction": "inbound", "filename": "report.pdf", "size": 100, "status": "completed", "bytes_transferred": 100, "average_bps": 10})
    assert database.get_setting("theme") == "dark"
    assert database.list_peers()[0]["peer_id"] == "peer-1"
    assert database.overview_metrics()["successful_transfers"] == 1
    database.close()


def test_message_and_event_history(tmp_path: Path) -> None:
    database = Database(tmp_path / "test.sqlite3")
    database.insert_message({"peer_id": "peer-1", "body": "hello", "direction": "outbound"})
    database.record_event("message.sent", {"peer_id": "peer-1"}, peer_id="peer-1")
    assert database.list_messages("peer-1")[0]["body"] == "hello"
    assert database.list_events()[0]["event_type"] == "message.sent"
