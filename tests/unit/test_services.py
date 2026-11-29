from pathlib import Path

from zeroconnect.services.messaging import MessageService, validate_message
from zeroconnect.services.transfers import sha256_file, validate_file


def test_message_validation_rejects_blank_and_accepts_text():
    assert validate_message("   ")[0] is False
    assert validate_message("hello")[0] is True


def test_message_service_uses_runtime_sender():
    class Runtime:
        def send_message(self, peer_id, body):
            return {"peer_id": peer_id, "body": body, "status": "sent"}

    result = MessageService(Runtime()).send("peer-1", "hello")
    assert result.accepted is True
    assert result.record["peer_id"] == "peer-1"


def test_file_validation_and_hash(tmp_path: Path):
    source = tmp_path / "sample.txt"
    source.write_text("zero connect", encoding="utf-8")
    valid, reason, resolved = validate_file(source, max_size=100)
    assert valid is True
    assert reason == ""
    assert resolved == source
    assert len(sha256_file(source)) == 64
