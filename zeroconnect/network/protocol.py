"""Versioned ZeroConnect application message validation."""
from __future__ import annotations

import ipaddress
import json
from typing import Any

PROTOCOL_NAME = "zeroconnect"
PROTOCOL_VERSION = 1
MAX_TEXT_MESSAGE = 64 * 1024
MAX_DISPLAY_NAME = 128
MAX_FILENAME = 255
ALLOWED_MESSAGE_TYPES = frozenset({"chat", "file_offer", "file_accept", "file_reject", "file_chunk", "file_complete", "file_complete_ack", "ping", "pong", "goodbye"})


class ProtocolValidationError(ValueError):
    pass


def canonical_json(value: dict[str, Any]) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")


def validate_message(message_type: str, payload: dict[str, Any], body_length: int = 0) -> None:
    if message_type not in ALLOWED_MESSAGE_TYPES:
        raise ProtocolValidationError("unsupported message type")
    if not isinstance(payload, dict):
        raise ProtocolValidationError("payload must be an object")
    if message_type == "chat":
        text = payload.get("text")
        if not isinstance(text, str) or not text.strip() or len(text.encode("utf-8")) > MAX_TEXT_MESSAGE:
            raise ProtocolValidationError("invalid chat message")
    if message_type == "file_offer":
        name, size, digest = payload.get("filename"), payload.get("size"), payload.get("sha256")
        if not isinstance(name, str) or not name or len(name.encode("utf-8")) > MAX_FILENAME:
            raise ProtocolValidationError("invalid filename")
        if not isinstance(size, int) or size < 0:
            raise ProtocolValidationError("invalid file size")
        if not isinstance(digest, str) or len(digest) != 64 or any(c not in "0123456789abcdefABCDEF" for c in digest):
            raise ProtocolValidationError("invalid SHA-256 digest")
    if message_type in {"file_chunk", "file_complete"} and body_length < 0:
        raise ProtocolValidationError("invalid body length")


def validate_address(host: str, port: int) -> tuple[str, int]:
    try:
        ipaddress.ip_address(host)
    except ValueError as exc:
        raise ProtocolValidationError("host must be an IP address") from exc
    if not isinstance(port, int) or not 1 <= port <= 65535:
        raise ProtocolValidationError("invalid port")
    return host, port
