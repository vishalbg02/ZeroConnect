"""Length-prefixed bounded framing for TLS sockets."""
from __future__ import annotations

import json
import socket
import struct
from typing import Any

MAX_FRAME_SIZE = 4 * 1024 * 1024
MAX_HEADER_SIZE = 64 * 1024


class FrameProtocolError(ValueError):
    pass


def read_exact(sock: socket.socket, size: int) -> bytes:
    if size < 0 or size > MAX_FRAME_SIZE:
        raise FrameProtocolError("invalid frame size")
    chunks = bytearray()
    while len(chunks) < size:
        chunk = sock.recv(size - len(chunks))
        if not chunk:
            raise ConnectionError("peer closed the connection")
        chunks.extend(chunk)
    return bytes(chunks)


def send_frame(sock: socket.socket, payload: bytes, max_size: int = MAX_FRAME_SIZE) -> None:
    if len(payload) > max_size:
        raise FrameProtocolError("frame exceeds configured limit")
    sock.sendall(struct.pack("!I", len(payload)) + payload)


def recv_frame(sock: socket.socket, max_size: int = MAX_FRAME_SIZE) -> bytes:
    raw_length = read_exact(sock, 4)
    (length,) = struct.unpack("!I", raw_length)
    if length > max_size:
        raise FrameProtocolError("frame exceeds configured limit")
    return read_exact(sock, length)


def send_json(sock: socket.socket, message: dict[str, Any], max_size: int = MAX_HEADER_SIZE) -> None:
    encoded = json.dumps(message, separators=(",", ":"), sort_keys=True).encode("utf-8")
    send_frame(sock, encoded, max_size=max_size)


def recv_json(sock: socket.socket, max_size: int = MAX_HEADER_SIZE) -> dict[str, Any]:
    try:
        decoded = json.loads(recv_frame(sock, max_size=max_size).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise FrameProtocolError("invalid JSON frame") from exc
    if not isinstance(decoded, dict):
        raise FrameProtocolError("JSON frame must contain an object")
    return decoded


def send_packet(sock: socket.socket, header: dict[str, Any], body: bytes = b"") -> None:
    header_bytes = json.dumps(header, separators=(",", ":"), sort_keys=True).encode("utf-8")
    if len(header_bytes) > MAX_HEADER_SIZE or len(body) > MAX_FRAME_SIZE:
        raise FrameProtocolError("packet exceeds configured limit")
    payload = struct.pack("!I", len(header_bytes)) + header_bytes + body
    send_frame(sock, payload)


def recv_packet(sock: socket.socket, max_body_size: int = MAX_FRAME_SIZE) -> tuple[dict[str, Any], bytes]:
    payload = recv_frame(sock)
    if len(payload) < 4:
        raise FrameProtocolError("packet is missing header length")
    (header_len,) = struct.unpack("!I", payload[:4])
    if header_len > MAX_HEADER_SIZE or header_len > len(payload) - 4:
        raise FrameProtocolError("invalid packet header length")
    try:
        header = json.loads(payload[4:4 + header_len].decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise FrameProtocolError("invalid packet header") from exc
    if not isinstance(header, dict):
        raise FrameProtocolError("packet header must be an object")
    body = payload[4 + header_len:]
    if len(body) > max_body_size:
        raise FrameProtocolError("packet body exceeds configured limit")
    return header, body
