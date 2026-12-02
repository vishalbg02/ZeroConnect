"""Runtime adapter for authenticated peer sessions and application operations."""
from __future__ import annotations

import os
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from ..config import AppConfig
from ..db import utc_now
from ..security.framing import IdleTimeout
from ..security.handshake import FingerprintMismatch, HandshakeError
from ..security.identity import IdentityStore, PeerIdentity
from .discovery import DISCOVERY_LIFETIME, DiscoveryAnnouncement, PeerDiscovery
from .file_exchange import FileExchange
from .peer_manager import PeerConnection, PeerManager, parse_connection_code
from .protocol import valid_fingerprint, validate_address, validate_message

_TRUST_TIMEOUT = 120.0
_KEEPALIVE_INTERVAL = 15.0
_IDLE_TIMEOUT = 45.0
_SAVED_STATES = {"rejected", "trust_error"}


class NetworkService:
    """Own discovery and secure sessions for a single local application process."""

    def __init__(self, config: AppConfig, runtime: Any) -> None:
        self.config = config
        self.runtime = runtime
        self.identity: PeerIdentity | None = None
        self.peer_manager: PeerManager | None = None
        self._records: dict[str, dict[str, Any]] = {}
        self.discovery: PeerDiscovery | None = None
        self._connections: dict[str, PeerConnection] = {}
        self._session_ids: dict[PeerConnection, str] = {}
        self._readers: set[threading.Thread] = set()
        self._last_seen: dict[str, float] = {}
        self._discovered_addresses: dict[str, tuple[str, int]] = {}
        self._lock = threading.RLock()
        self._started = False
        self._last_error: str | None = None
        self._files: FileExchange

    def start(self) -> None:
        if self._started:
            return
        self.identity = IdentityStore(self.config.data_dir / "identity", self.config.display_name, self.config.identity_passphrase).load_or_create()
        self._records = {str(row["peer_id"]): dict(row) for row in self.runtime.db.list_peers()}
        self._last_seen.clear()
        self._discovered_addresses.clear()
        trusted_fingerprints = {str(row["fingerprint"]) for row in self._records.values() if row.get("trusted")}
        self.peer_manager = PeerManager(self.identity, host=self.config.host, port=self.config.tcp_port,
                                        on_connected=self._on_connected, on_disconnected=self._on_disconnected,
                                        on_error=self._on_error, trusted_fingerprints=trusted_fingerprints)
        self._files = FileExchange(self.runtime.db, self._publish, self.config, self.identity.peer_id)
        self._files.recover_partial_files()
        for record in self._records.values():
            if record["status"] not in _SAVED_STATES:
                record["status"] = "offline"
                self.runtime.db.upsert_peer(record)
        try:
            self.peer_manager.start()
            if self.config.discovery_enabled:
                self.discovery = PeerDiscovery(self.identity, self.peer_manager.port, self._on_discovered,
                                               discovery_port=self.config.discovery_port)
                self.discovery.start()
        except BaseException:
            self.peer_manager.stop()
            raise
        self._started = True

    def stop(self) -> None:
        if not self._started:
            return
        self._started = False
        if self.discovery:
            self.discovery.stop()
            self.discovery = None
        if self.peer_manager:
            self.peer_manager.stop()
        with self._lock:
            readers = list(self._readers)
        deadline = time.monotonic() + 2
        for reader in readers:
            reader.join(timeout=max(0, deadline - time.monotonic()))
        self._files.wait_for_senders()

    def is_healthy(self) -> bool:
        return bool(self._started and self.peer_manager and self.peer_manager.listener.running)

    def _publish(self, event_type: str, payload: dict[str, Any], peer_id: str | None = None) -> None:
        self.runtime.publish(event_type, payload, peer_id=peer_id)

    def _on_error(self, exc: Exception) -> None:
        self._last_error = str(exc) if isinstance(exc, HandshakeError) else "A peer connection could not be established"
        self._publish("connection.failed", {"reason": self._last_error})

    def _on_discovered(self, announcement: DiscoveryAnnouncement) -> None:
        try:
            with self._lock:
                previous = self._records.get(announcement.peer_id, {})
                if previous.get("trusted") and previous.get("fingerprint") != announcement.fingerprint:
                    return
                self._last_seen[announcement.peer_id] = time.monotonic()
                self._discovered_addresses[announcement.peer_id] = (announcement.host, announcement.port)
                if announcement.peer_id in self._connections or previous.get("status") in _SAVED_STATES:
                    return
                host, port = (previous["host"], previous["port"]) if previous.get("trusted") else (announcement.host, announcement.port)
                record = {**previous, "peer_id": announcement.peer_id, "display_name": announcement.display_name,
                          "host": host, "port": port, "fingerprint": announcement.fingerprint,
                          "last_seen": utc_now(), "status": "discovered", "source": "discovery"}
                self.runtime.db.upsert_peer(record)
                self._records[announcement.peer_id] = record
            if previous.get("status") != "discovered":
                self._publish("peer.discovered", {}, announcement.peer_id)
        finally:
            self.runtime.db.close()

    def _on_connected(self, connection: PeerConnection) -> None:
        peer = connection.peer
        host, port = connection.session.remote_address[:2]
        with self._lock:
            if self.peer_manager is None or not self.peer_manager.is_current(connection):
                return
            previous = self._records.get(peer.peer_id, {})
            pinned = self._known_pin(peer.peer_id, host, port)
            if pinned is not None and pinned["fingerprint"] != peer.fingerprint:
                self._fingerprint_changed(pinned, peer.fingerprint)
                raise FingerprintMismatch(peer.peer_id, peer.fingerprint)
            if connection.trusted:
                self.peer_manager.trust_peer(peer.peer_id)
            record = {**previous, "peer_id": peer.peer_id, "display_name": peer.display_name, "host": host, "port": port,
                      "fingerprint": peer.fingerprint, "certificate_fingerprint": peer.certificate_fingerprint,
                      "last_seen": utc_now(), "status": "waiting_for_peer" if connection.trusted else "pending_trust",
                      "trusted": connection.trusted, "source": previous.get("source", "connection")}
            self._connections[peer.peer_id] = connection
            self._records[peer.peer_id] = record
            self.runtime.db.upsert_peer(record)
            if connection.trusted:
                self.runtime.db.set_peer_trust(peer.peer_id, True)
            elapsed = time.monotonic() - connection.started_at
            started_at = (datetime.now(timezone.utc) - timedelta(seconds=elapsed)).isoformat(timespec="milliseconds")
            self._session_ids[connection] = self.runtime.db.create_session(
                {"peer_id": peer.peer_id, "direction": "inbound" if connection.inbound else "outbound",
                 "state": "waiting_for_peer" if connection.trusted else "pending_trust", "started_at": started_at})
            self._publish("peer.awaiting_trust", {"local_confirmation_required": not connection.trusted}, peer.peer_id)
            if connection.trusted:
                self._announce_trust(connection)
            reader = threading.Thread(target=self._reader_loop, args=(connection,), name="zeroconnect-reader", daemon=True)
            self._readers.add(reader)
            reader.start()

    def _known_pin(self, peer_id: str | None, host: str, port: int) -> dict[str, Any] | None:
        record = self._records.get(peer_id or "")
        if record and record.get("trusted"):
            return record
        return next((item for item in self._records.values() if item.get("trusted") and (item.get("host"), item.get("port")) == (host, port)), None)

    def _fingerprint_changed(self, record: dict[str, Any], fingerprint: str) -> None:
        record["status"] = "trust_error"
        record["presented_fingerprint"] = fingerprint
        self.runtime.db.upsert_peer(record)
        self._publish("peer.fingerprint_changed", {"expected": record["fingerprint"], "presented": fingerprint}, record["peer_id"])

    def _announce_trust(self, connection: PeerConnection) -> None:
        if not connection.announced_trust:
            connection.session.send("ready")
            connection.announced_trust = True
        self._activate(connection)

    def _activate(self, connection: PeerConnection) -> None:
        if connection.connected or not (connection.announced_trust and connection.remote_trusted):
            return
        peer_id = connection.peer.peer_id
        self._records[peer_id]["status"] = "connected"
        self.runtime.db.upsert_peer(self._records[peer_id])
        connected_at = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
        self.runtime.db.update_session(self._session_ids[connection], state="active", connected_at=connected_at)
        connection.ready.set()
        self._publish("peer.connected", {"handshake_ms": round((time.monotonic() - connection.started_at) * 1000)}, peer_id)

    def _on_disconnected(self, connection: PeerConnection) -> None:
        peer_id = connection.peer.peer_id
        with self._lock:
            session_id = self._session_ids.pop(connection, None)
            if session_id:
                ended_at = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
                self.runtime.db.update_session(session_id, state="disconnected", ended_at=ended_at)
            if self._connections.get(peer_id) is connection:
                del self._connections[peer_id]
                if self._records[peer_id]["status"] not in _SAVED_STATES:
                    self._records[peer_id]["status"] = "offline"
                    self.runtime.db.upsert_peer(self._records[peer_id])
        self._files.disconnect(connection)
        if session_id:
            self._publish("peer.disconnected", {}, peer_id)

    def _reader_loop(self, connection: PeerConnection) -> None:
        peer_id = connection.peer.peer_id
        last_packet = last_ping = time.monotonic()
        try:
            while not connection.session.closed:
                now = time.monotonic()
                if not connection.connected and now - connection.started_at > _TRUST_TIMEOUT:
                    self._publish("connection.failed", {"reason": "Fingerprint confirmation timed out"}, peer_id)
                    break
                if connection.connected:
                    self._files.maintain(connection)
                    if now - last_packet > _IDLE_TIMEOUT:
                        break
                    if now - last_packet > _KEEPALIVE_INTERVAL and now - last_ping > _KEEPALIVE_INTERVAL:
                        connection.session.send("ping")
                        last_ping = now
                try:
                    message_type, payload, body = connection.session.receive()
                except IdleTimeout:
                    continue
                last_packet = time.monotonic()
                if message_type == "goodbye":
                    break
                if message_type == "ready":
                    with self._lock:
                        if self._connections.get(peer_id) is not connection:
                            break
                        connection.remote_trusted = True
                        self._activate(connection)
                    continue
                if not connection.connected:
                    raise HandshakeError("Peer sent data before both fingerprints were confirmed")
                if message_type == "ping":
                    connection.session.send("pong")
                elif message_type != "pong":
                    self._handle_packet(connection, message_type, payload, body)
        except (OSError, ValueError) as exc:
            if not connection.session.closed and isinstance(exc, (HandshakeError, ValueError)):
                self._publish("connection.protocol_error", {"reason": str(exc)}, peer_id)
        except sqlite3.Error:
            self._last_error = "Local records were unavailable during a connection"
            self.runtime.logger.warning("connection.storage_error")
        finally:
            try:
                if self.peer_manager:
                    self.peer_manager.disconnect(peer_id, connection)
            finally:
                self.runtime.db.close()
                with self._lock:
                    self._readers.discard(threading.current_thread())

    def _handle_packet(self, connection: PeerConnection, message_type: str, payload: dict[str, Any], body: bytes) -> None:
        with self._lock:
            if self._connections.get(connection.peer.peer_id) is not connection:
                return
            session_id = self._session_ids[connection]
        if message_type == "chat":
            self.runtime.db.insert_message({"peer_id": connection.peer.peer_id, "direction": "incoming", "session_id": session_id,
                                            "body": payload["text"], "status": "received"})
            self._publish("message.received", {}, connection.peer.peer_id)
            return
        self._files.handle(connection, message_type, payload, body, session_id)

    def list_peers(self) -> list[dict[str, Any]]:
        with self._lock:
            for record in self._records.values():
                if record["status"] == "discovered" and time.monotonic() - self._last_seen.get(record["peer_id"], 0) > DISCOVERY_LIFETIME:
                    record["status"] = "offline"
                    self._last_seen.pop(record["peer_id"], None)
                    self._discovered_addresses.pop(record["peer_id"], None)
                    self.runtime.db.upsert_peer(record)
            return sorted((dict(row) for row in self._records.values()), key=lambda row: row["display_name"].casefold())

    def list_sessions(self, limit: int = 100) -> list[dict[str, Any]]:
        return self.runtime.db.list_sessions(limit)

    def list_messages(self, peer_id: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
        return self.runtime.db.list_messages(peer_id, limit)

    def list_transfers(self, limit: int = 200) -> list[dict[str, Any]]:
        return self.runtime.db.list_transfers(limit)

    def pending_transfers(self) -> list[dict[str, Any]]:
        return [row for row in self.runtime.db.list_transfers() if row["status"] == "pending" and row["direction"] == "incoming"]

    def status_snapshot(self) -> dict[str, Any]:
        manager = self.peer_manager.status_snapshot() if self.peer_manager else {"running": False, "port": self.config.tcp_port, "connected_peers": 0, "last_error": None}
        return {**manager, "active_sessions": manager["connected_peers"], "peer_id": self.identity.peer_id if self.identity else None,
                "identity_fingerprint": self.identity.fingerprint if self.identity else None,
                "certificate_fingerprint": self.identity.certificate_fingerprint if self.identity else None,
                "listen_port": manager["port"], "last_error": self._last_error or manager["last_error"]}

    def diagnostics(self) -> dict[str, Any]:
        discovery_error = self.discovery.last_error if self.discovery else None
        return {**self.status_snapshot(), "fingerprint": self.identity.fingerprint if self.identity else None, "discovery_port": self.config.discovery_port,
                "discovery_error": discovery_error, "discovery_running": bool(self.discovery and self.discovery.running),
                "discovery_hint": "If the LAN blocks discovery traffic, use the peer’s numeric IP address and TCP port. A network that isolates clients also blocks manual connections."}

    def connect_peer(self, peer: dict[str, Any] | str) -> PeerConnection:
        peer_id = peer.get("peer_id") if isinstance(peer, dict) else peer
        with self._lock:
            record = self._records.get(peer_id)
            if not record:
                raise ValueError("Unknown peer")
            observed = self._discovered_addresses.get(peer_id)
            if observed and time.monotonic() - self._last_seen[peer_id] <= DISCOVERY_LIFETIME:
                host, port = observed
            else:
                host, port = record["host"], record["port"]
        return self._connect(host, port, peer_id, None)

    def connect_manual(self, host: str, port: int | None = None, expected_fingerprint: str | None = None) -> PeerConnection:
        if port is None:
            peer_id, host, port = parse_connection_code(host, self.config.tcp_port)
        else:
            host, port = validate_address(host.strip(), port)
            peer_id = None
        return self._connect(host, port, peer_id, expected_fingerprint)

    def _connect(self, host: str, port: int, peer_id: str | None, typed_pin: str | None) -> PeerConnection:
        typed_pin = typed_pin.strip().lower() if isinstance(typed_pin, str) and typed_pin.strip() else None
        if typed_pin and not valid_fingerprint(typed_pin):
            raise ValueError("Enter a fingerprint as 64 hexadecimal characters")
        with self._lock:
            saved_pin = self._known_pin(peer_id, host, port)
            if saved_pin and typed_pin and typed_pin != saved_pin["fingerprint"]:
                raise ValueError("The supplied fingerprint conflicts with the saved fingerprint")
            expected = saved_pin["fingerprint"] if saved_pin else typed_pin
        try:
            if self.peer_manager is None or not self._started:
                raise ConnectionError("Networking is offline")
            self._publish("connection.requested", {}, peer_id)
            return self.peer_manager.connect(host, port, expected_peer_id=peer_id, expected_fingerprint=expected, confirm_pin=typed_pin is not None)
        except FingerprintMismatch as exc:
            with self._lock:
                if saved_pin:
                    self._fingerprint_changed(saved_pin, exc.fingerprint)
            self._on_error(exc)
            raise
        except (OSError, ValueError) as exc:
            self._on_error(exc)
            raise

    def disconnect_peer(self, peer_id: str) -> None:
        if self.peer_manager:
            self.peer_manager.disconnect(peer_id)

    def trust_peer(self, peer_id: str) -> bool:
        with self._lock:
            connection = self._connections.get(peer_id)
            if not connection or not self.peer_manager or not self.peer_manager.trust_peer(peer_id):
                return False
            record = self._records[peer_id]
            record["trusted"] = True
            if not connection.connected:
                record["status"] = "waiting_for_peer"
                self.runtime.db.update_session(self._session_ids[connection], state="waiting_for_peer")
            self.runtime.db.set_peer_trust(peer_id, True)
            self.runtime.db.upsert_peer(record)
            self._announce_trust(connection)
        self._publish("peer.trusted", {}, peer_id)
        return True

    def reject_peer(self, peer_id: str) -> None:
        with self._lock:
            record = self._records.get(peer_id)
            if not record:
                return
            record.update(status="rejected", trusted=False)
            self.runtime.db.set_peer_trust(peer_id, False)
            self.runtime.db.upsert_peer(record)
            if self.peer_manager:
                self.peer_manager.forget_fingerprint(record["fingerprint"])
            connection = self._connections.get(peer_id)
        if connection and self.peer_manager:
            self.peer_manager.disconnect(peer_id, connection)
        self._publish("peer.rejected", {}, peer_id)

    def _connection_for(self, peer_id: str) -> tuple[PeerConnection, str]:
        with self._lock:
            connection = self._connections.get(peer_id)
            if not connection:
                raise ConnectionError("Peer is not connected")
            return connection, self._session_ids[connection]

    def send_message(self, peer_id: str, body: str) -> dict[str, Any]:
        validate_message("chat", {"text": body})
        connection, session_id = self._connection_for(peer_id)
        connection.send("chat", {"text": body})
        record = {"peer_id": peer_id, "session_id": session_id, "direction": "outgoing", "body": body, "status": "sent"}
        self.runtime.db.insert_message(record)
        self._publish("message.sent", {}, peer_id)
        return record

    def offer_file(self, peer_id: str, path: str | os.PathLike[str]) -> dict[str, Any]:
        connection, session_id = self._connection_for(peer_id)
        return self._files.offer(connection, path, session_id)

    def accept_transfer(self, transfer_id: str, destination: str | os.PathLike[str] | None = None) -> None:
        self._files.accept(transfer_id, destination)

    def reject_transfer(self, transfer_id: str) -> None:
        self._files.reject(transfer_id)
