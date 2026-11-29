"""Runtime adapter that turns secure peer sockets into application operations."""

from __future__ import annotations

import hashlib
import os
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from ..config import AppConfig
from ..db import utc_now
from ..security.identity import IdentityStore
from .discovery import DiscoveryAnnouncement, PeerDiscovery
from .peer_manager import PeerConnection, PeerManager


_SAFE_NAME = re.compile(r"[^A-Za-z0-9._ -]+")
_CHUNK_SIZE = 64 * 1024


class NetworkService:
    """Owns discovery, secure sessions, message delivery, and file transfers."""

    def __init__(self, config: AppConfig, runtime: Any) -> None:
        self.config = config
        self.runtime = runtime
        identity_dir = config.data_dir / "identity"
        self.identity = IdentityStore(
            identity_dir,
            display_name=config.display_name,
            passphrase=config.identity_passphrase,
        ).load_or_create()
        existing_peers = runtime.db.list_peers()
        trusted_fingerprints = {
            str(row.get("fingerprint"))
            for row in existing_peers
            if row.get("trusted") and row.get("fingerprint")
        }
        self._records = {str(row["peer_id"]): dict(row) for row in existing_peers if row.get("peer_id")}
        self.peer_manager = PeerManager(
            self.identity,
            host=config.host,
            port=config.tcp_port,
            on_connected=self._on_connected,
            on_disconnected=self._on_disconnected,
            on_error=self._on_error,
            trusted_fingerprints=trusted_fingerprints,
        )
        self.discovery: PeerDiscovery | None = None
        self._connections: dict[str, PeerConnection] = {}
        self._outgoing: dict[str, dict[str, Any]] = {}
        self._incoming: dict[str, dict[str, Any]] = {}
        self._incoming_handles: dict[str, Any] = {}
        self._lock = threading.RLock()
        self._started = False

    def start(self) -> None:
        if self._started:
            return
        self.peer_manager.start()
        self.discovery = PeerDiscovery(
            self.identity,
            tcp_port=self.peer_manager.port,
            on_peer=self._on_discovered,
            discovery_port=self.config.discovery_port,
        )
        if self.config.discovery_enabled:
            self.discovery.start()
        self._started = True

    def stop(self) -> None:
        if not self._started:
            return
        if self.discovery:
            self.discovery.stop()
        self.peer_manager.stop()
        with self._lock:
            for handle in self._incoming_handles.values():
                try:
                    handle.close()
                except Exception:
                    pass
            self._incoming_handles.clear()
            self._connections.clear()
        self._started = False

    def is_healthy(self) -> bool:
        return self._started and self.peer_manager.listener._thread is not None

    def _publish(self, event_type: str, payload: dict[str, Any], peer_id: str | None = None) -> None:
        try:
            self.runtime.publish(event_type, payload, peer_id=peer_id)
        except Exception:
            pass

    def _on_error(self, exc: Exception) -> None:
        self._publish("network.error", {"error": str(exc)})

    def _on_discovered(self, announcement: DiscoveryAnnouncement) -> None:
        record = {
            "peer_id": announcement.peer_id,
            "display_name": announcement.display_name,
            "host": announcement.host,
            "port": announcement.port,
            "fingerprint": announcement.fingerprint,
            "last_seen": utc_now(),
            "status": "connected" if announcement.peer_id in self._connections else "discovered",
            "trusted": False,
        }
        with self._lock:
            previous = self._records.get(announcement.peer_id, {})
            if previous.get("trusted") and previous.get("fingerprint") != announcement.fingerprint:
                record["status"] = "trust_error"
                self._publish("peer.fingerprint_changed", {"previous": previous.get("fingerprint"), "current": announcement.fingerprint}, announcement.peer_id)
            record["trusted"] = bool(previous.get("trusted"))
            self._records[announcement.peer_id] = {**previous, **record}
        self.runtime.db.upsert_peer(record)

    def _on_connected(self, connection: PeerConnection) -> None:
        peer = connection.peer
        previous = self._records.get(peer.peer_id, {})
        if previous.get("trusted") and previous.get("fingerprint") != peer.fingerprint:
            self.runtime.db.upsert_peer({**previous, "status": "trust_error", "last_seen": utc_now()})
            self._publish("peer.fingerprint_changed", {"previous": previous.get("fingerprint"), "current": peer.fingerprint}, peer.peer_id)
            connection.close()
            return
        record = {
            "peer_id": peer.peer_id,
            "display_name": peer.display_name,
            "host": connection.session.remote_address[0],
            "port": connection.session.remote_address[1],
            "fingerprint": peer.fingerprint,
            "last_seen": utc_now(),
            "status": "connected" if connection.trusted else "pending_trust",
            "trusted": connection.trusted or bool(previous.get("trusted")),
        }
        with self._lock:
            self._connections[peer.peer_id] = connection
            self._records[peer.peer_id] = {**self._records.get(peer.peer_id, {}), **record}
        self.runtime.db.upsert_peer(record)
        self._publish("peer.connected", record, peer.peer_id)
        thread = threading.Thread(target=self._reader_loop, args=(connection,), name=f"zeroconnect-reader-{peer.peer_id}", daemon=True)
        thread.start()

    def _on_disconnected(self, connection: PeerConnection) -> None:
        peer_id = connection.peer.peer_id
        with self._lock:
            self._connections.pop(peer_id, None)
            if peer_id in self._records:
                self._records[peer_id]["status"] = "offline"
                self.runtime.db.upsert_peer(self._records[peer_id])
        self._publish("peer.disconnected", {}, peer_id)

    def _reader_loop(self, connection: PeerConnection) -> None:
        peer_id = connection.peer.peer_id
        try:
            while not connection.session.closed:
                message_type, payload, body = connection.session.receive()
                self._handle_packet(peer_id, connection, message_type, payload, body)
        except (ConnectionError, OSError, TimeoutError, ValueError) as exc:
            if not connection.session.closed:
                self._publish("peer.reader_stopped", {"error": str(exc)}, peer_id)
        finally:
            self._on_disconnected(connection)

    def _handle_packet(self, peer_id: str, connection: PeerConnection, message_type: str, payload: dict[str, Any], body: bytes) -> None:
        if message_type in {"chat", "message"}:
            text = payload.get("text", payload.get("body"))
            if not isinstance(text, str) or not text.strip() or len(text) > 4096:
                raise ValueError("invalid message")
            self.runtime.db.insert_message({"peer_id": peer_id, "direction": "incoming", "body": text, "status": "received"})
            self._publish("message.received", {"body": text}, peer_id)
            return
        if message_type == "file_offer":
            transfer_id = str(payload.get("transfer_id", ""))
            filename = str(payload.get("filename", ""))
            size = int(payload.get("size", -1))
            digest = str(payload.get("sha256", ""))
            if not transfer_id or not filename or size < 0 or size > self.config.max_file_size_bytes or len(digest) != 64:
                raise ValueError("invalid file offer")
            self._incoming[transfer_id] = {"transfer_id": transfer_id, "peer_id": peer_id, "filename": filename, "size": size, "sha256": digest, "status": "pending", "connection": connection}
            self.runtime.db.create_transfer({"transfer_id": transfer_id, "peer_id": peer_id, "direction": "incoming", "filename": filename, "size": size, "sha256": digest, "status": "pending"})
            self._publish("transfer.requested", {"transfer_id": transfer_id, "filename": filename, "size": size}, peer_id)
            return
        if message_type == "file_accept":
            transfer_id = str(payload.get("transfer_id", ""))
            transfer = self._outgoing.get(transfer_id)
            if transfer:
                transfer["status"] = "transferring"
                self.runtime.db.update_transfer(transfer_id, status="transferring")
                threading.Thread(target=self._send_file_chunks, args=(transfer,), name=f"zeroconnect-transfer-{transfer_id}", daemon=True).start()
            return
        if message_type == "file_reject":
            transfer_id = str(payload.get("transfer_id", ""))
            if transfer_id in self._outgoing:
                self.runtime.db.update_transfer(transfer_id, status="rejected", completed_at=utc_now())
                self._publish("transfer.rejected", {"transfer_id": transfer_id}, peer_id)
            return
        if message_type == "file_chunk":
            self._receive_chunk(peer_id, payload, body)
            return
        if message_type == "file_complete":
            self._complete_incoming(peer_id, payload)
            return
        if message_type == "file_complete_ack":
            transfer_id = str(payload.get("transfer_id", ""))
            transfer = self._outgoing.get(transfer_id, {})
            elapsed = max(0.001, time.monotonic() - float(transfer.get("started_monotonic", time.monotonic())))
            size = int(transfer.get("size", 0))
            self.runtime.db.update_transfer(transfer_id, status="completed", completed_at=utc_now(), average_bps=size / elapsed)
            self._publish("transfer.completed", {"transfer_id": transfer_id}, peer_id)
            return
        raise ValueError("unsupported packet type")

    def list_peers(self) -> list[dict[str, Any]]:
        with self._lock:
            records = list(self._records.values())
        if not records:
            return self.runtime.db.list_peers()
        return sorted(records, key=lambda row: row.get("display_name", row.get("peer_id", "")))

    def list_sessions(self, limit: int = 100) -> list[dict[str, Any]]:
        return self.runtime.db.list_sessions(limit)

    def list_messages(self, peer_id: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
        return self.runtime.db.list_messages(peer_id, limit)

    def list_transfers(self, limit: int = 200) -> list[dict[str, Any]]:
        return self.runtime.db.list_transfers(limit)

    def pending_transfers(self) -> list[dict[str, Any]]:
        return [row for row in self.runtime.db.list_transfers() if row.get("status") == "pending"]

    def status_snapshot(self) -> dict[str, Any]:
        return {"connected_peers": len(self._connections), "active_sessions": len(self._connections), "peer_id": self.identity.peer_id, "identity_fingerprint": self.identity.fingerprint, "listen_port": self.peer_manager.port}

    def diagnostics(self) -> dict[str, Any]:
        return {"peer_id": self.identity.peer_id, "fingerprint": self.identity.fingerprint, "listen_port": self.peer_manager.port, "discovery_port": self.config.discovery_port, "discovery_error": self.discovery.last_error if self.discovery else None, "connected_peers": len(self._connections)}

    def connect_peer(self, peer: dict[str, Any] | str) -> Any:
        record = peer if isinstance(peer, dict) else next((row for row in self.list_peers() if row.get("peer_id") == peer), None)
        if not record:
            return False
        return self.connect_manual(str(record.get("host")), int(record.get("port", self.config.tcp_port)), str(record.get("fingerprint")) or None)

    def connect_manual(self, host: str, port: int | None = None, expected_fingerprint: str | None = None) -> Any:
        connection = self.peer_manager.connect(host, int(port or self.config.tcp_port), expected_fingerprint=expected_fingerprint, allow_unknown=True)
        return connection

    def disconnect_peer(self, peer_id: str) -> None:
        self.peer_manager.disconnect(peer_id)

    def trust_peer(self, peer_id: str) -> bool:
        trusted = self.peer_manager.trust_peer(peer_id)
        if trusted:
            with self._lock:
                if peer_id in self._records:
                    self._records[peer_id]["trusted"] = True
                    self._records[peer_id]["status"] = "connected"
                    self.runtime.db.set_peer_trust(peer_id, True)
            self._publish("peer.trusted", {}, peer_id)
        return trusted

    def reject_peer(self, peer_id: str) -> None:
        self.peer_manager.reject_peer(peer_id)

    def send_message(self, peer_id: str, body: str) -> dict[str, Any]:
        if not body or len(body) > 4096:
            raise ValueError("message is empty or too large")
        connection = self._connections.get(peer_id)
        if not connection:
            raise ConnectionError("peer is not connected")
        connection.send("chat", {"text": body})
        record = {"peer_id": peer_id, "direction": "outgoing", "body": body, "status": "sent"}
        self.runtime.db.insert_message(record)
        self._publish("message.sent", {"body": body}, peer_id)
        return record

    def offer_file(self, peer_id: str, path: str | os.PathLike[str]) -> dict[str, Any]:
        connection = self._connections.get(peer_id)
        if not connection:
            raise ConnectionError("peer is not connected")
        source = Path(path).expanduser().resolve()
        if not source.is_file():
            raise FileNotFoundError(source)
        size = source.stat().st_size
        if size > self.config.max_file_size_bytes:
            raise ValueError("file exceeds configured limit")
        digest = _sha256(source)
        transfer_id = uuid.uuid4().hex
        record = {"transfer_id": transfer_id, "peer_id": peer_id, "direction": "outgoing", "filename": source.name, "size": size, "sha256": digest, "status": "awaiting_acceptance", "started_at": utc_now()}
        self._outgoing[transfer_id] = {**record, "path": source, "connection": connection, "started_monotonic": time.monotonic()}
        self.runtime.db.create_transfer(record)
        connection.send("file_offer", {"transfer_id": transfer_id, "filename": source.name, "size": size, "sha256": digest})
        self._publish("transfer.offered", {"transfer_id": transfer_id, "filename": source.name, "size": size}, peer_id)
        return record

    def accept_transfer(self, transfer_id: str, destination: str | os.PathLike[str] | None = None) -> None:
        transfer = self._incoming.get(transfer_id)
        if not transfer:
            raise KeyError("unknown transfer")
        base = Path(destination).expanduser() if destination else self.config.download_dir
        base.mkdir(parents=True, exist_ok=True)
        safe_name = _safe_filename(transfer["filename"])
        target = _unique_path(base / safe_name)
        partial = target.with_name(target.name + ".part")
        handle = partial.open("wb")
        transfer.update({"status": "transferring", "target": target, "partial": partial, "handle": handle, "received": 0, "digest": hashlib.sha256(), "started_monotonic": time.monotonic()})
        self._incoming_handles[transfer_id] = handle
        self.runtime.db.update_transfer(transfer_id, status="transferring", stored_path=str(target))
        transfer["connection"].send("file_accept", {"transfer_id": transfer_id})

    def reject_transfer(self, transfer_id: str) -> None:
        transfer = self._incoming.pop(transfer_id, None)
        if not transfer:
            raise KeyError("unknown transfer")
        self.runtime.db.update_transfer(transfer_id, status="rejected", completed_at=utc_now())
        transfer["connection"].send("file_reject", {"transfer_id": transfer_id})

    def _send_file_chunks(self, transfer: dict[str, Any]) -> None:
        source: Path = transfer["path"]
        connection: PeerConnection = transfer["connection"]
        transfer_id = transfer["transfer_id"]
        sent = 0
        try:
            with source.open("rb") as handle:
                while chunk := handle.read(_CHUNK_SIZE):
                    connection.send("file_chunk", {"transfer_id": transfer_id, "offset": sent}, chunk)
                    sent += len(chunk)
            connection.send("file_complete", {"transfer_id": transfer_id, "size": sent, "sha256": transfer["sha256"]})
            elapsed = max(0.001, time.monotonic() - float(transfer.get("started_monotonic", time.monotonic())))
            self.runtime.db.update_transfer(transfer_id, bytes_transferred=sent, average_bps=sent / elapsed)
        except Exception as exc:
            self.runtime.db.update_transfer(transfer_id, status="failed", error=str(exc), completed_at=utc_now())
            self._publish("transfer.failed", {"transfer_id": transfer_id, "error": str(exc)}, transfer["peer_id"])

    def _receive_chunk(self, peer_id: str, payload: dict[str, Any], body: bytes) -> None:
        transfer_id = str(payload.get("transfer_id", ""))
        transfer = self._incoming.get(transfer_id)
        if not transfer or transfer.get("status") != "transferring":
            raise ValueError("unexpected file chunk")
        expected_offset = int(transfer["received"])
        if int(payload.get("offset", -1)) != expected_offset:
            raise ValueError("unexpected file offset")
        if transfer["received"] + len(body) > transfer["size"]:
            raise ValueError("file exceeds offered size")
        transfer["handle"].write(body)
        transfer["digest"].update(body)
        transfer["received"] += len(body)
        self.runtime.db.update_transfer(transfer_id, bytes_transferred=transfer["received"])

    def _complete_incoming(self, peer_id: str, payload: dict[str, Any]) -> None:
        transfer_id = str(payload.get("transfer_id", ""))
        transfer = self._incoming.get(transfer_id)
        if not transfer or transfer.get("status") != "transferring":
            raise ValueError("unexpected file completion")
        handle = transfer["handle"]
        handle.close()
        actual = transfer["digest"].hexdigest()
        valid = transfer["received"] == transfer["size"] and actual == transfer["sha256"] == payload.get("sha256")
        if valid:
            transfer["partial"].replace(transfer["target"])
            status = "completed"
            error = None
        else:
            try:
                transfer["partial"].unlink(missing_ok=True)
            except OSError:
                pass
            status = "failed"
            error = "SHA-256 verification failed"
        elapsed = max(0.001, time.monotonic() - float(transfer.get("started_monotonic", time.monotonic())))
        self.runtime.db.update_transfer(transfer_id, status=status, sha256=actual, completed_at=utc_now(), error=error, average_bps=transfer["received"] / elapsed)
        if valid:
            transfer["connection"].send("file_complete_ack", {"transfer_id": transfer_id})
        self._publish("transfer.completed" if valid else "transfer.failed", {"transfer_id": transfer_id, "sha256": actual, "error": error}, peer_id)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_filename(name: str) -> str:
    cleaned = _SAFE_NAME.sub("_", Path(name).name).strip(" .")
    return cleaned or "received_file"


def _unique_path(path: Path) -> Path:
    if not path.exists():
        return path
    for index in range(1, 10000):
        candidate = path.with_name(f"{path.stem}_{index}{path.suffix}")
        if not candidate.exists():
            return candidate
    raise FileExistsError(path)
