"""Thread-safe packet session layered over an authenticated TLS socket."""
from __future__ import annotations

import socket
import threading
from dataclasses import dataclass
from typing import Any, Optional

from .framing import recv_packet, send_packet
from .handshake import PeerHello

_ALLOWED_MESSAGE_TYPES = {"chat", "file_offer", "file_accept", "file_reject", "file_chunk", "file_complete", "file_complete_ack", "ping", "pong", "goodbye"}


def _validate_message(message_type: str, payload: dict[str, Any], body_length: int) -> None:
    if message_type not in _ALLOWED_MESSAGE_TYPES or not isinstance(payload, dict):
        raise ValueError("unsupported session packet")
    if message_type == "chat":
        text = payload.get("text")
        if not isinstance(text, str) or not text.strip() or len(text.encode("utf-8")) > 64 * 1024:
            raise ValueError("invalid chat packet")
    if message_type == "file_offer":
        if not isinstance(payload.get("filename"), str) or not payload.get("filename"):
            raise ValueError("invalid file offer filename")
        if not isinstance(payload.get("size"), int) or payload["size"] < 0:
            raise ValueError("invalid file offer size")
        digest = payload.get("sha256")
        if not isinstance(digest, str) or len(digest) != 64:
            raise ValueError("invalid file offer digest")
    if body_length < 0:
        raise ValueError("invalid packet body")


@dataclass
class SecureSession:
    socket: socket.socket
    peer: PeerHello
    local_peer_id: str
    remote_address: tuple[str, int] | tuple[Any, ...]

    def __post_init__(self) -> None:
        self._send_lock = threading.Lock()
        self._closed = False
        self._send_sequence = 0
        self._receive_sequence = -1

    def send(self, message_type: str, payload: Optional[dict[str, Any]] = None, body: bytes = b"") -> None:
        if self._closed:
            raise ConnectionError("session is closed")
        _validate_message(message_type, payload or {}, len(body))
        with self._send_lock:
            header = {"type": message_type, "payload": payload or {}, "sequence": self._send_sequence, "body_length": len(body)}
            send_packet(self.socket, header, body)
            self._send_sequence += 1

    def receive(self) -> tuple[str, dict[str, Any], bytes]:
        if self._closed:
            raise ConnectionError("session is closed")
        header, body = recv_packet(self.socket)
        message_type = header.get("type")
        sequence = header.get("sequence")
        payload = header.get("payload")
        if not isinstance(message_type, str) or not isinstance(sequence, int) or not isinstance(payload, dict):
            raise ValueError("invalid session packet")
        _validate_message(message_type, payload, len(body))
        if sequence <= self._receive_sequence:
            raise ValueError("replayed or out-of-order packet")
        if header.get("body_length") != len(body):
            raise ValueError("packet body length mismatch")
        self._receive_sequence = sequence
        return message_type, payload, body

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self.socket.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            self.socket.close()
        except OSError:
            pass

    @property
    def closed(self) -> bool:
        return self._closed
