"""Outbound and inbound peer connection lifecycle management."""
from __future__ import annotations

import socket
import threading
from dataclasses import dataclass
from typing import Any, Callable, Optional

from ..security.handshake import PeerHello, perform_client_handshake, perform_server_handshake
from ..security.identity import PeerIdentity
from ..security.session import SecureSession
from .listener import PeerListener
from .protocol import validate_address


@dataclass
class PeerConnection:
    session: SecureSession
    inbound: bool
    trusted: bool = False

    @property
    def peer(self) -> PeerHello:
        return self.session.peer

    def close(self) -> None:
        self.session.close()

    def send(self, message_type: str, payload: Optional[dict[str, Any]] = None, body: bytes = b"") -> None:
        if not self.trusted:
            raise PermissionError("peer fingerprint has not been trusted")
        self.session.send(message_type, payload, body)


class PeerManager:
    def __init__(self, identity: PeerIdentity, host: str = "0.0.0.0", port: int = 9999, on_connected: Optional[Callable[[PeerConnection], None]] = None, on_disconnected: Optional[Callable[[PeerConnection], None]] = None, on_error: Optional[Callable[[Exception], None]] = None, allow_unknown_inbound: bool = False, trusted_fingerprints: Optional[set[str]] = None, on_trust_required: Optional[Callable[[PeerConnection], None]] = None):
        self.identity = identity
        self.on_connected = on_connected
        self.on_disconnected = on_disconnected
        self.on_error = on_error
        self.allow_unknown_inbound = allow_unknown_inbound
        self.trusted_fingerprints = {value.lower() for value in (trusted_fingerprints or set())}
        self.on_trust_required = on_trust_required
        self.listener = PeerListener(identity, host=host, port=port, on_connection=self._handle_inbound)
        self._connections: dict[str, PeerConnection] = {}
        self._lock = threading.RLock()

    @property
    def port(self) -> int:
        return self.listener.port

    def start(self) -> int:
        return self.listener.start()

    def stop(self) -> None:
        self.listener.stop()
        with self._lock:
            peers = list(self._connections.values())
            self._connections.clear()
        for connection in peers:
            connection.close()

    def connections(self) -> list[PeerConnection]:
        with self._lock:
            return list(self._connections.values())

    def connect(self, host: str, port: int, expected_peer_id: Optional[str] = None, expected_fingerprint: Optional[str] = None, allow_unknown: bool = False, timeout: float = 10.0) -> PeerConnection:
        validate_address(host, port)
        raw = socket.create_connection((host, port), timeout=timeout)
        try:
            context = self.identity.build_client_context()
            secure = context.wrap_socket(raw, server_hostname=None)
            peer = perform_client_handshake(secure, self.identity, expected_peer_id, expected_fingerprint, allow_unknown, timeout)
            connection = PeerConnection(
                SecureSession(secure, peer, self.identity.peer_id, (host, port)),
                inbound=False,
                trusted=(peer.fingerprint in self.trusted_fingerprints or expected_fingerprint is not None),
            )
            self._store(connection)
            return connection
        except Exception:
            try:
                raw.close()
            except OSError:
                pass
            raise


    def connect_manual(self, address: str, expected_peer_id: Optional[str] = None, expected_fingerprint: Optional[str] = None, allow_unknown: bool = False, timeout: float = 10.0) -> PeerConnection:
        """Connect using host, host:port, or peer_id@host:port."""
        peer_code, host, port = parse_connection_code(address, self.port)
        return self.connect(host, port, expected_peer_id or peer_code, expected_fingerprint, allow_unknown, timeout)

    def send_to_peer(self, peer_id: str, message_type: str, payload: Optional[dict[str, Any]] = None, body: bytes = b"") -> None:
        with self._lock:
            connection = self._connections.get(peer_id)
        if not connection:
            raise KeyError(f"peer is not connected: {peer_id}")
        connection.send(message_type, payload, body)

    def status_snapshot(self) -> dict[str, Any]:
        with self._lock:
            peers = list(self._connections.values())
        return {"running": bool(self.listener._thread and self.listener._thread.is_alive()), "port": self.port, "connected_peers": len(peers), "peer_ids": [c.peer.peer_id for c in peers], "last_error": self.listener.last_error}

    def list_peers(self) -> list[dict[str, Any]]:
        with self._lock:
            return [{"peer_id": c.peer.peer_id, "display_name": c.peer.display_name, "fingerprint": c.peer.fingerprint, "address": c.session.remote_address, "inbound": c.inbound, "trusted": c.trusted} for c in self._connections.values()]

    def trust_peer(self, peer_id: str) -> bool:
        with self._lock:
            connection = self._connections.get(peer_id)
            if not connection:
                return False
            connection.trusted = True
            self.trusted_fingerprints.add(connection.peer.fingerprint.lower())
            return True

    def reject_peer(self, peer_id: str) -> None:
        self.disconnect(peer_id)

    def disconnect(self, peer_id: str) -> None:
        with self._lock:
            connection = self._connections.pop(peer_id, None)
        if connection:
            connection.close()
            if self.on_disconnected:
                self.on_disconnected(connection)

    def _handle_inbound(self, secure: socket.socket, address: tuple, _inbound: bool) -> None:
        try:
            peer = perform_server_handshake(secure, self.identity, allow_unknown=True)
            connection = PeerConnection(SecureSession(secure, peer, self.identity.peer_id, address), inbound=True, trusted=(self.allow_unknown_inbound or peer.fingerprint in self.trusted_fingerprints))
            self._store(connection)
            if not connection.trusted and self.on_trust_required:
                self.on_trust_required(connection)
        except Exception as exc:
            if self.on_error:
                self.on_error(exc)
            try:
                secure.close()
            except OSError:
                pass

    def _store(self, connection: PeerConnection) -> None:
        with self._lock:
            previous = self._connections.get(connection.peer.peer_id)
            if previous:
                previous.close()
            self._connections[connection.peer.peer_id] = connection
        if self.on_connected:
            self.on_connected(connection)


def parse_connection_code(address: str, default_port: int = 9999) -> tuple[Optional[str], str, int]:
    """Parse host, host:port, or peer_id@host:port safely."""
    value = address.strip()
    if not value:
        raise ValueError("connection address is empty")
    peer_id = None
    if "@" in value:
        peer_id, value = value.split("@", 1)
        peer_id = peer_id.strip() or None
    if value.count(":") == 1:
        host, raw_port = value.rsplit(":", 1)
        port = int(raw_port)
    else:
        host, port = value, default_port
    validate_address(host, port)
    return peer_id, host, port
