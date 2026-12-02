from hashlib import sha256
from types import SimpleNamespace
from uuid import uuid4

import pytest

from zeroconnect.db import Database
from zeroconnect.network.file_exchange import FileExchange, _safe_filename


@pytest.mark.parametrize(("provided", "expected"), [
    ("../coursework.txt", "coursework.txt"),
    ("..\\coursework.txt", "coursework.txt"),
    ("CON.txt", "received_file"),
    ("...", "received_file"),
])
def test_safe_filename_is_a_portable_leaf(provided, expected):
    assert _safe_filename(provided) == expected


def test_receiver_fails_closed_if_bytes_do_not_match_offer(tmp_path):
    class RecordingPeer:
        peer = SimpleNamespace(peer_id="test-peer")
        session = SimpleNamespace(closed=False)

        def __init__(self):
            self.responses = []

        def send(self, kind, payload):
            self.responses.append((kind, payload))

    downloads = tmp_path / "downloads"
    db = Database(tmp_path / "records.sqlite3")
    config = SimpleNamespace(download_dir=downloads, max_file_size_bytes=1024, data_dir=tmp_path)
    exchange = FileExchange(db, lambda *_: None, config, "local")
    connection = RecordingPeer()
    transfer_id = uuid4().hex
    digest = sha256(b"expected").hexdigest()
    offered = {"transfer_id": transfer_id, "filename": "notes.txt", "size": 8, "sha256": digest}
    exchange.handle(connection, "file_offer", offered, b"", None)
    exchange.accept(transfer_id)
    exchange.handle(connection, "file_chunk", {"transfer_id": transfer_id, "offset": 0}, b"different"[:8], None)
    exchange.handle(connection, "file_complete", {"transfer_id": transfer_id, "size": 8, "sha256": digest}, b"", None)
    assert db.get_transfer(transfer_id)["status"] == "failed"
    assert list(downloads.iterdir()) == []
    assert [kind for kind, _ in connection.responses] == ["file_accept", "file_error"]
