"""Thread-safe packet session layered over an authenticated TLS socket."""
from __future__ import annotations

import select
import socket
import ssl
import threading
import time
from dataclasses import dataclass
from typing import Any, Optional

from .framing import recv_packet, send_packet
from .handshake import PeerHello

@dataclass
class SecureSession:
    socket: socket.socket
    peer: PeerHello
    local_peer_id: str
    remote_address: tuple[str, int] | tuple[Any, ...]

    def __post_init__(self) -> None:
        self._send_lock = threading.Lock()
        self._tls_lock = threading.Lock()
        self.socket.setblocking(False)
        self._closed = False
        self._send_sequence = 0
        self._receive_sequence = -1

    def send(self, message_type: str, payload: Optional[dict[str, Any]] = None, body: bytes = b"") -> None:
        if self._closed:
            raise ConnectionError("session is closed")
        from ..network.protocol import validate_message

        validate_message(message_type, payload or {}, len(body))
        with self._send_lock:
            header = {"type": message_type, "payload": payload or {}, "sequence": self._send_sequence, "body_length": len(body)}
            try:
                send_packet(self, header, body)
            except OSError:
                self.close()
                raise
            self._send_sequence += 1

    def receive(self) -> tuple[str, dict[str, Any], bytes]:
        if self._closed:
            raise ConnectionError("session is closed")
        header, body = recv_packet(self)
        message_type = header.get("type")
        sequence = header.get("sequence")
        payload = header.get("payload")
        if not isinstance(message_type, str) or type(sequence) is not int or not isinstance(payload, dict):
            raise ValueError("invalid session packet")
        from ..network.protocol import validate_message

        validate_message(message_type, payload, len(body))
        if sequence != self._receive_sequence + 1:
            raise ValueError("replayed or out-of-order packet")
        if type(header.get("body_length")) is not int or header["body_length"] != len(body):
            raise ValueError("packet body length mismatch")
        self._receive_sequence = sequence
        return message_type, payload, body

    def recv(self, size: int) -> bytes:
        return self._io(self.socket.recv, size, time.monotonic() + 1, reading=True)

    def sendall(self, data: bytes) -> None:
        deadline = time.monotonic() + 10
        with memoryview(data) as view:
            offset = 0
            while offset < len(view):
                offset += self._io(self.socket.send, view[offset:], deadline, reading=False)

    def _io(self, operation, value, deadline: float, *, reading: bool):
        """Serialize OpenSSL calls. Wait for socket readiness outside the lock."""
        while True:
            with self._tls_lock:
                if self._closed:
                    raise ConnectionError("session is closed")
                try:
                    return operation(value)
                except ssl.SSLWantReadError:
                    wait_read = True
                except ssl.SSLWantWriteError:
                    wait_read = False
                except BlockingIOError:
                    wait_read = reading
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("session I/O timed out")
            try:
                available = select.select(
                    [self.socket] if wait_read else [], [] if wait_read else [self.socket], [], remaining,
                )
            except (OSError, ValueError) as exc:
                raise ConnectionError("session is closed") from exc
            if not any(available):
                raise TimeoutError("session I/O timed out")

    def close(self) -> None:
        with self._tls_lock:
            if self._closed:
                return
            self._closed = True
            try:
                self.socket.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            self.socket.close()

    @property
    def closed(self) -> bool:
        return self._closed
