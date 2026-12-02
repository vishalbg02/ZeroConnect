from __future__ import annotations

import hashlib
import socket
import sqlite3
import time
from collections.abc import Callable, Iterator
from contextlib import ExitStack, closing, contextmanager
from pathlib import Path
from typing import Any

import pytest

from zeroconnect.config import AppConfig, load_config
from zeroconnect.runtime import Runtime, create_runtime


def _available_tcp_ports(count: int) -> list[int]:
    with ExitStack() as stack:
        sockets = [stack.enter_context(socket.socket()) for _ in range(count)]
        for listener in sockets:
            listener.bind(("127.0.0.1", 0))
        return [listener.getsockname()[1] for listener in sockets]


def _config(root: Path, name: str, port: int) -> AppConfig:
    return load_config(
        {
            "ZEROCONNECT_APP_DIR": str(root),
            "ZEROCONNECT_DISPLAY_NAME": name,
            "ZEROCONNECT_HOST": "127.0.0.1",
            "ZEROCONNECT_TCP_PORT": str(port),
            "ZEROCONNECT_DISCOVERY_PORT": "8766" if port != 8766 else "8767",
            "ZEROCONNECT_DISCOVERY_ENABLED": "false",
        },
        load_dotenv_file=False,
    )


@contextmanager
def _started_runtime(config: AppConfig) -> Iterator[Runtime]:
    runtime = create_runtime(config)
    try:
        runtime.start()
        yield runtime
    finally:
        runtime.stop()


def _await(predicate: Callable[[], bool], timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.02)
    assert predicate(), "Expected state was not reached before the timeout"


def _peer(runtime: Runtime, peer_id: str) -> dict[str, Any]:
    return next((row for row in runtime.list_peers() if row["peer_id"] == peer_id), {})


def _transfer(runtime: Runtime, transfer_id: str) -> dict[str, Any]:
    return next((row for row in runtime.list_transfers() if row["transfer_id"] == transfer_id), {})


def _connect_and_trust(alice: Runtime, bob: Runtime) -> tuple[str, str]:
    a, b = alice.status_snapshot(), bob.status_snapshot()
    alice.connect_manual("127.0.0.1", b["listen_port"])
    alice_id, bob_id = a["peer_id"], b["peer_id"]
    _await(lambda: _peer(alice, bob_id).get("status") == "pending_trust")
    _await(lambda: _peer(bob, alice_id).get("status") == "pending_trust")
    assert alice.trust_peer(bob_id)
    assert bob.trust_peer(alice_id)
    for runtime, peer_id in ((alice, bob_id), (bob, alice_id)):
        _await(lambda: _peer(runtime, peer_id).get("status") == "connected")
    return alice_id, bob_id


def test_first_contact_requires_both_users_and_remembers_trust(tmp_path: Path) -> None:
    port_a, port_b = _available_tcp_ports(2)
    config_a = _config(tmp_path / "alice", "Alice", port_a)
    config_b = _config(tmp_path / "bob", "Bob", port_b)
    with _started_runtime(config_a) as alice, _started_runtime(config_b) as bob:
        a, b = alice.status_snapshot(), bob.status_snapshot()
        alice_id, bob_id = a["peer_id"], b["peer_id"]
        alice.connect_manual("127.0.0.1", port_b)
        _await(lambda: _peer(bob, alice_id).get("status") == "pending_trust")
        bob.reject_peer(alice_id)
        _await(lambda: _peer(alice, bob_id).get("status") in {"offline", "rejected"})
        assert not _peer(bob, alice_id).get("trusted")

        alice.connect_manual("127.0.0.1", port_b)
        _await(lambda: _peer(alice, bob_id).get("status") == "pending_trust")
        _await(lambda: _peer(bob, alice_id).get("status") == "pending_trust")
        assert _peer(alice, bob_id)["fingerprint"] == b["identity_fingerprint"]
        assert _peer(bob, alice_id)["fingerprint"] == a["identity_fingerprint"]
        assert alice.trust_peer(bob_id)
        _await(lambda: _peer(alice, bob_id).get("status") == "waiting_for_peer")
        with pytest.raises((PermissionError, ConnectionError)):
            alice.send_message(bob_id, "must stay local")
        assert bob.list_messages(alice_id) == []
        assert bob.trust_peer(alice_id)
        _await(lambda: _peer(alice, bob_id).get("status") == "connected")
        _await(lambda: _peer(bob, alice_id).get("status") == "connected")
        alice.send_message(bob_id, "Message persisted on both endpoints")
        _await(lambda: len(bob.list_messages(alice_id)) == 1)

    with _started_runtime(config_a) as alice, _started_runtime(config_b) as bob:
        assert alice.status_snapshot()["peer_id"] == alice_id
        assert bob.status_snapshot()["peer_id"] == bob_id
        assert _peer(alice, bob_id)["trusted"]
        assert _peer(bob, alice_id)["trusted"]
        assert bob.list_messages(alice_id)[0]["body"] == "Message persisted on both endpoints"
        assert "Message persisted on both endpoints" not in str(bob.list_events())
        alice.connect_manual("127.0.0.1", port_b)
        _await(lambda: _peer(alice, bob_id).get("status") == "connected")
        _await(lambda: _peer(bob, alice_id).get("status") == "connected")


def test_transfer_rejection_and_duplicate_names(tmp_path: Path) -> None:
    port_a, port_b = _available_tcp_ports(2)
    config_a = _config(tmp_path / "alice", "Alice", port_a)
    config_b = _config(tmp_path / "bob", "Bob", port_b)
    source = tmp_path / "notes.txt"
    source.write_bytes(b"New coursework\n")
    original = config_b.download_dir / source.name
    original.write_bytes(b"Existing coursework\n")
    with _started_runtime(config_a) as alice, _started_runtime(config_b) as bob:
        _, bob_id = _connect_and_trust(alice, bob)
        rejected_id = alice.offer_file(bob_id, source)["transfer_id"]
        _await(lambda: any(row["transfer_id"] == rejected_id for row in bob.pending_transfers()))
        bob.reject_transfer(rejected_id)
        _await(lambda: _transfer(alice, rejected_id).get("status") == "rejected")
        assert _transfer(bob, rejected_id)["status"] == "rejected"
        assert [path for path in config_b.download_dir.iterdir() if path.is_file()] == [original]

        transfer_id = alice.offer_file(bob_id, source)["transfer_id"]
        _await(lambda: any(row["transfer_id"] == transfer_id for row in bob.pending_transfers()))
        bob.accept_transfer(transfer_id)
        _await(lambda: _transfer(bob, transfer_id).get("status") == "completed")
        _await(lambda: _transfer(alice, transfer_id).get("status") == "completed")
        record = _transfer(bob, transfer_id)
        received = Path(record["stored_path"])
        assert received.parent == config_b.download_dir and received != original
        assert received.read_bytes() == source.read_bytes()
        assert record["sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
        assert original.read_bytes() == b"Existing coursework\n"

    with _started_runtime(config_b) as bob:
        assert _transfer(bob, transfer_id)["status"] == "completed"
        assert _transfer(bob, rejected_id)["status"] == "rejected"
        assert bob.db.overview_metrics()["successful_transfers"] == 1
        analytics = bob.analytics_snapshot()
        summary = analytics["summary"]
        assert summary["successful_transfers"] == 1
        assert summary["rejected_transfers"] == 1
        assert summary["bytes_transferred"] == source.stat().st_size
        assert summary["average_bps"] > 0


def test_disconnected_file_offer_fails_and_local_limit_is_enforced(tmp_path: Path) -> None:
    port_a, port_b = _available_tcp_ports(2)
    config_a = _config(tmp_path / "alice", "Alice", port_a)
    config_b = _config(tmp_path / "bob", "Bob", port_b)
    small = tmp_path / "small.txt"
    small.write_text("coursework", encoding="utf-8")
    oversized = tmp_path / "oversized.bin"
    with oversized.open("wb") as output:
        output.truncate(1024 * 1024 + 1)

    with _started_runtime(config_a) as alice, _started_runtime(config_b) as bob:
        _, bob_id = _connect_and_trust(alice, bob)
        alice.update_settings(max_file_size_mb=1)
        with pytest.raises(ValueError, match="size|limit|large"):
            alice.offer_file(bob_id, oversized)
        assert alice.list_transfers() == []
        assert bob.pending_transfers() == []

        transfer_id = alice.offer_file(bob_id, small)["transfer_id"]
        _await(lambda: any(row["transfer_id"] == transfer_id for row in bob.pending_transfers()))
        alice.disconnect_peer(bob_id)
        _await(lambda: _transfer(alice, transfer_id).get("status") == "failed")
        _await(lambda: _transfer(bob, transfer_id).get("status") == "failed")
        assert bob.pending_transfers() == []
        assert not any(path.is_file() for path in config_b.download_dir.iterdir())


def test_saved_preferences_apply_to_a_new_runtime(tmp_path: Path) -> None:
    first_port, next_port = _available_tcp_ports(2)

    def config() -> AppConfig:
        return _config(tmp_path / "profile", "Before restart", first_port)

    download_dir = (tmp_path / "next-downloads").resolve()
    with _started_runtime(config()) as runtime:
        runtime.update_settings(
            display_name="After restart",
            download_dir=download_dir,
            tcp_port=next_port,
            max_file_size_mb=3,
        )
        assert runtime.get_config().tcp_port == next_port
        assert runtime.status_snapshot()["listen_port"] == first_port
        assert runtime.max_file_size() == 3 * 1024 * 1024

    with _started_runtime(config()) as runtime:
        assert runtime.status_snapshot()["listen_port"] == next_port
        assert runtime.get_config().display_name == "After restart"
        assert runtime.get_config().download_dir.resolve() == download_dir
        assert download_dir.is_dir()


def test_shutdown_releases_the_listener(tmp_path: Path) -> None:
    (port,) = _available_tcp_ports(1)
    with _started_runtime(_config(tmp_path / "first", "First", port)) as runtime:
        assert runtime.is_healthy()
    assert not runtime.is_healthy()
    with _started_runtime(_config(tmp_path / "second", "Second", port)) as replacement:
        assert replacement.is_healthy()


def test_busy_listener_port_does_not_start_a_second_runtime(tmp_path: Path) -> None:
    with socket.socket() as occupied:
        occupied.bind(("127.0.0.1", 0))
        occupied.listen()
        runtime = create_runtime(_config(tmp_path / "profile", "Port conflict", occupied.getsockname()[1]))
        try:
            with pytest.raises(OSError):
                runtime.start()
            assert not runtime.is_healthy()
        finally:
            runtime.stop()


def test_legacy_activity_payload_is_redacted_in_storage(tmp_path: Path) -> None:
    (port,) = _available_tcp_ports(1)
    config = _config(tmp_path / "legacy", "Legacy", port)
    with closing(sqlite3.connect(config.db_path)) as connection, connection:
        connection.execute(
            "CREATE TABLE events (id INTEGER PRIMARY KEY, event_type TEXT NOT NULL, "
            "peer_id TEXT, created_at TEXT NOT NULL, payload_json TEXT NOT NULL)"
        )
        connection.execute(
            "INSERT INTO events(event_type, peer_id, created_at, payload_json) "
            "VALUES ('message.sent', 'legacy-peer', '2026-11-29T12:00:00+00:00', ?)",
            ('{"peer_id": "legacy-peer", "body": "legacy-sensitive-sentinel"}',),
        )

    upgraded = create_runtime(config)
    try:
        event = next(row for row in upgraded.list_events() if row["event_type"] == "message.sent")
        assert "legacy-sensitive-sentinel" not in str(event)
        with closing(sqlite3.connect(config.db_path)) as connection:
            stored = connection.execute(
                "SELECT payload_json FROM events WHERE id=?", (event["id"],)
            ).fetchone()[0]
        assert "legacy-sensitive-sentinel" not in stored
    finally:
        upgraded.stop()


def test_profile_cannot_be_started_twice_and_invalid_settings_are_atomic(tmp_path: Path) -> None:
    (port,) = _available_tcp_ports(1)
    config = _config(tmp_path / "profile", "Original", port)
    with _started_runtime(config) as runtime:
        duplicate = create_runtime(config)
        with pytest.raises(RuntimeError, match="Another instance"):
            duplicate.start()
        assert runtime.is_healthy()
        with pytest.raises(ValueError, match="Ports|ports"):
            runtime.update_settings(display_name="Do not save", tcp_port=config.discovery_port)
        assert runtime.get_config().display_name == "Original"
        assert runtime.db.get_setting("display_name") is None


def test_restart_closes_unfinished_session_and_transfer_records(tmp_path: Path) -> None:
    (port,) = _available_tcp_ports(1)
    config = _config(tmp_path / "recovery", "Recovered", port)
    runtime = create_runtime(config)
    session_id = runtime.db.create_session({"peer_id": "peer", "state": "waiting_for_peer"})
    transfer_id = runtime.db.create_transfer({"peer_id": "peer", "filename": "notes.txt", "status": "verifying"})
    with _started_runtime(config) as restarted:
        assert restarted.db.get_transfer(transfer_id)["status"] == "failed"
        assert restarted.list_sessions()[0]["session_id"] == session_id
        assert restarted.list_sessions()[0]["state"] == "closed"
