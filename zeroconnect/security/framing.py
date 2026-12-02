"""Length-prefixed bounded framing for TLS sockets."""
from __future__ import annotations

import json
import socket
import struct
import time
from typing import Any

MAX_HEADER_SIZE = 64 * 1024
MAX_BODY_SIZE = 64 * 1024
MAX_FRAME_SIZE = 4 + MAX_HEADER_SIZE + MAX_BODY_SIZE
_MAX_FRAME_DURATION = 10.0


class FrameProtocolError(ValueError):
    pass


class IdleTimeout(TimeoutError):
    """The socket was quiet before any bytes of a new frame arrived."""


def read_exact(sock: socket.socket, size: int, *, idle_allowed: bool = False, deadline: float | None = None) -> bytes:
    if size < 0 or size > MAX_FRAME_SIZE:
        raise FrameProtocolError("Invalid frame size")
    cutoff = deadline or time.monotonic() + _MAX_FRAME_DURATION
    chunks = bytearray()
    while len(chunks) < size:
        if time.monotonic() >= cutoff:
            raise FrameProtocolError("Frame took too long to arrive")
        try:
            chunk = sock.recv(size - len(chunks))
        except TimeoutError as exc:
            if idle_allowed and not chunks:
                raise IdleTimeout from exc
            raise FrameProtocolError("Incomplete frame timed out") from exc
        if not chunk:
            raise ConnectionError("Peer closed the connection")
        chunks.extend(chunk)
    return bytes(chunks)


def send_frame(sock: socket.socket, payload: bytes, max_size: int = MAX_FRAME_SIZE) -> None:
    if not 0 < len(payload) <= min(max_size, MAX_FRAME_SIZE):
        raise FrameProtocolError("Invalid frame length")
    sock.sendall(struct.pack("!I", len(payload)) + payload)


def recv_frame(sock: socket.socket, max_size: int = MAX_FRAME_SIZE) -> bytes:
    deadline = time.monotonic() + _MAX_FRAME_DURATION
    (length,) = struct.unpack("!I", read_exact(sock, 4, idle_allowed=True, deadline=deadline))
    if not 0 < length <= min(max_size, MAX_FRAME_SIZE):
        raise FrameProtocolError("Invalid frame length")
    return read_exact(sock, length, deadline=deadline)


def _unique_keys(items: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(items)
    if len(result) != len(items):
        raise FrameProtocolError("Duplicate JSON fields")
    return result


def _invalid_constant(_value: str) -> Any:
    raise FrameProtocolError("Invalid JSON number")


def decode_json_object(encoded: bytes) -> dict[str, Any]:
    try:
        result = json.loads(encoded.decode("utf8"), object_pairs_hook=_unique_keys, parse_constant=_invalid_constant)
    except (UnicodeDecodeError, ValueError, RecursionError) as exc:
        raise FrameProtocolError("Invalid JSON object") from exc
    if not isinstance(result, dict):
        raise FrameProtocolError("JSON frame must contain an object")
    return result


def send_json(sock: socket.socket, message: dict[str, Any], max_size: int = MAX_HEADER_SIZE) -> None:
    encoded = json.dumps(message, separators=(",", ":"), sort_keys=True, allow_nan=False).encode("utf8")
    send_frame(sock, encoded, max_size)


def recv_json(sock: socket.socket, max_size: int = MAX_HEADER_SIZE) -> dict[str, Any]:
    return decode_json_object(recv_frame(sock, max_size))


def send_packet(sock: socket.socket, header: dict[str, Any], body: bytes = b"") -> None:
    encoded = json.dumps(header, separators=(",", ":"), sort_keys=True, allow_nan=False).encode("utf8")
    if len(encoded) > MAX_HEADER_SIZE or len(body) > MAX_BODY_SIZE:
        raise FrameProtocolError("Packet exceeds configured limit")
    send_frame(sock, struct.pack("!I", len(encoded)) + encoded + body)


def recv_packet(sock: socket.socket, max_body_size: int = MAX_BODY_SIZE) -> tuple[dict[str, Any], bytes]:
    packet = recv_frame(sock)
    if len(packet) < 4:
        raise FrameProtocolError("Packet is missing its header")
    (header_length,) = struct.unpack("!I", packet[:4])
    if not 0 < header_length <= min(MAX_HEADER_SIZE, len(packet) - 4):
        raise FrameProtocolError("Invalid packet header length")
    if len(packet) - 4 - header_length > max_body_size:
        raise FrameProtocolError("Packet body exceeds configured limit")
    return decode_json_object(packet[4:4 + header_length]), packet[4 + header_length:]
