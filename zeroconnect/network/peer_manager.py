"""Outbound and inbound peer connection lifecycle management."""
from __future__ import annotations

import socket
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from ..security.handshake import HandshakeError, PeerHello, perform_client_handshake, perform_server_handshake
from ..security.identity import PeerIdentity
from ..security.session import SecureSession
from .listener import PeerListener, close_socket
from .protocol import valid_fingerprint, valid_peer_id, validate_address

MAX_CONNECTIONS = 32


@dataclass(eq=False)
class PeerConnection:
    session: SecureSession
    inbound: bool
    trusted: bool = False
    started_at: float = field(default_factory=time.monotonic)
    ready: threading.Event = field(default_factory=threading.Event)
    remote_trusted: bool = False
    announced_trust: bool = False

    @property
    def peer(self) -> PeerHello:
        return self.session.peer

    @property
    def connected(self) -> bool:
        return self.ready.is_set() and not self.session.closed

    def close(self) -> None:
        self.session.close()
        self.ready.set()

    def send(self, message_type: str, payload: dict[str, Any] | None = None, body: bytes = b"") -> None:
        if not self.trusted or not self.ready.wait(timeout=1.0):
            raise PermissionError("Both peers must confirm the fingerprints before exchanging data")
        self.session.send(message_type, payload, body)


class PeerManager:
    def __init__(self, identity: PeerIdentity, host: str = "0.0.0.0", port: int = 9999, on_connected: Callable[[PeerConnection], None] | None = None, on_disconnected: Callable[[PeerConnection], None] | None = None, on_error: Callable[[Exception], None] | None = None, trusted_fingerprints: set[str] | None = None):
        self.identity = identity
        self.on_connected = on_connected
        self.on_disconnected = on_disconnected
        self.on_error = on_error
        self.trusted_fingerprints = set(trusted_fingerprints or ())
        self.listener = PeerListener(identity, host=host, port=port, on_connection=self._handle_inbound)
        self._connections: dict[str, PeerConnection] = {}
        self._lock = threading.RLock()
        self._stopping = False

    @property
    def port(self) -> int:
        return self.listener.port

    def start(self) -> int:
        with self._lock:
            self._stopping = False
            return self.listener.start()

    def stop(self) -> None:
        with self._lock:
            self._stopping = True
        self.listener.stop()
        for connection in self.connections():
            self.disconnect(connection.peer.peer_id, connection)

    def connections(self) -> list[PeerConnection]:
        with self._lock:
            return list(self._connections.values())

    def is_current(self, connection: PeerConnection) -> bool:
        with self._lock:
            return self._connections.get(connection.peer.peer_id) is connection

    def connect(self, host: str, port: int, expected_peer_id: str | None = None, expected_fingerprint: str | None = None, allow_unknown: bool = True, timeout: float = 5.0, *, confirm_pin: bool = False) -> PeerConnection:
        host, port = validate_address(host, port)
        if expected_fingerprint is not None and not valid_fingerprint(expected_fingerprint.lower()):
            raise ValueError("Expected fingerprint must be 64 hexadecimal characters")
        began = time.monotonic()
        context = self.identity.build_client_context()
        sock = socket.create_connection((host, port), timeout=timeout)
        try:
            sock = context.wrap_socket(sock, server_hostname=None)
            peer = perform_client_handshake(sock, self.identity, expected_peer_id, expected_fingerprint, allow_unknown, timeout, listen_port=self.port)
            if peer.listen_port != port:
                raise HandshakeError("Peer advertised a different TCP port than the one contacted")
            sock.settimeout(1.0)
            with self._lock:
                trusted = peer.fingerprint in self.trusted_fingerprints or (confirm_pin and expected_fingerprint is not None)
            connection = PeerConnection(SecureSession(sock, peer, self.identity.peer_id, (host, port)), False, trusted, began)
            return self._store(connection)
        except BaseException:
            close_socket(sock)
            raise

    def send_to_peer(self, peer_id: str, message_type: str, payload: dict[str, Any] | None = None, body: bytes = b"") -> None:
        with self._lock:
            connection = self._connections.get(peer_id)
        if not connection:
            raise KeyError("Peer is not connected")
        connection.send(message_type, payload, body)

    def status_snapshot(self) -> dict[str, Any]:
        peers = self.connections()
        return {"running": self.listener.running, "port": self.port, "connected_peers": sum(peer.connected for peer in peers), "last_error": self.listener.last_error}

    def trust_peer(self, peer_id: str) -> bool:
        with self._lock:
            connection = self._connections.get(peer_id)
            if not connection or connection.session.closed:
                return False
            connection.trusted = True
            self.trusted_fingerprints.add(connection.peer.fingerprint)
            return True

    def forget_fingerprint(self, fingerprint: str) -> None:
        with self._lock:
            self.trusted_fingerprints.discard(fingerprint)

    def disconnect(self, peer_id: str, expected: PeerConnection | None = None) -> None:
        with self._lock:
            current = self._connections.get(peer_id)
            if current is None or (expected is not None and current is not expected):
                return
            del self._connections[peer_id]
        current.close()
        if self.on_disconnected:
            self.on_disconnected(current)

    def _handle_inbound(self, secure: socket.socket, address: tuple, _inbound: bool) -> None:
        try:
            began = time.monotonic()
            peer = perform_server_handshake(secure, self.identity, allow_unknown=True, timeout=5.0, listen_port=self.port)
            secure.settimeout(1.0)
            if peer.listen_port is None:
                raise HandshakeError("Peer did not advertise its TCP listener port")
            with self._lock:
                trusted = peer.fingerprint in self.trusted_fingerprints
            connection = PeerConnection(SecureSession(secure, peer, self.identity.peer_id, (address[0], peer.listen_port)), True, trusted, began)
            self._store(connection)
        except (OSError, ValueError) as exc:
            close_socket(secure)
            if self.on_error:
                self.on_error(exc)

    def _store(self, connection: PeerConnection) -> PeerConnection:
        peer_id = connection.peer.peer_id
        if peer_id == self.identity.peer_id:
            raise HandshakeError("This address belongs to this device")
        with self._lock:
            previous = self._connections.get(peer_id)
            if self._stopping or (previous is None and len(self._connections) >= MAX_CONNECTIONS):
                raise ConnectionError("Peer connection capacity has been reached")
            if previous and not previous.session.closed and previous.inbound != connection.inbound:
                # Simultaneous dials converge on the same link at both ends.
                prefer_inbound = self.identity.peer_id > peer_id
                if previous.inbound == prefer_inbound:
                    connection.close()
                    return previous
            self._connections[peer_id] = connection
        if previous:
            previous.close()
            if self.on_disconnected:
                self.on_disconnected(previous)
        try:
            if self.on_connected:
                self.on_connected(connection)
        except BaseException:
            self.disconnect(peer_id, connection)
            raise
        return connection


def parse_connection_code(address: str, default_port: int = 9999) -> tuple[str | None, str, int]:
    """Parse a numeric host, host:port, or peer_id@host:port."""
    if not isinstance(address, str) or not address.strip() or len(address) > 128:
        raise ValueError("A peer address or connection code is required")
    value = address.strip()
    peer_id = None
    if "@" in value:
        peer_id, value = value.split("@", 1)
        if not valid_peer_id(peer_id):
            raise ValueError("Invalid peer ID in connection code")
    port = default_port
    if value.startswith("["):
        host, bracket, suffix = value[1:].partition("]")
        if not bracket or (suffix and not suffix.startswith(":")):
            raise ValueError("Invalid bracketed IPv6 address")
        port_text = suffix[1:] if suffix else None
    elif value.count(":") == 1:
        host, port_text = value.split(":", 1)
    else:
        host, port_text = value, None
    if port_text is not None:
        if not port_text.isascii() or not port_text.isdecimal() or len(port_text) > 5:
            raise ValueError("Invalid TCP port")
        port = int(port_text)
    host, port = validate_address(host, port)
    return peer_id, host, port
