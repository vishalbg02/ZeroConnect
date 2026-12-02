"""Versioned ZeroConnect application message validation."""
from __future__ import annotations

import ipaddress
import json
import re
from typing import Any

from ..security.handshake import PROTOCOL_VERSION as PROTOCOL_VERSION

MAX_TEXT_MESSAGE = 4096
MAX_DISPLAY_NAME = 128
MAX_FILENAME = 255
CHUNK_SIZE = 64 * 1024
_HEX_32 = re.compile(r"[0-9a-f]{32}\Z")
_HEX_64 = re.compile(r"[0-9a-f]{64}\Z")
_PEER_ID = re.compile(r"zc-[0-9a-f]{12}\Z")
_EMPTY_PACKETS = {"ready", "ping", "pong", "goodbye"}
_TRANSFER_PACKETS = {"file_offer", "file_accept", "file_reject", "file_chunk", "file_complete", "file_complete_ack", "file_error"}


class ProtocolValidationError(ValueError):
    pass


def canonical_json(value: dict[str, Any]) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")


def valid_fingerprint(value: object) -> bool:
    return isinstance(value, str) and bool(_HEX_64.fullmatch(value))


def valid_peer_id(value: object) -> bool:
    return isinstance(value, str) and bool(_PEER_ID.fullmatch(value))


def validate_message(message_type: str, payload: dict[str, Any], body_length: int = 0) -> None:
    if not isinstance(message_type, str) or not isinstance(payload, dict):
        raise ProtocolValidationError("Invalid packet fields")
    if message_type == "file_chunk":
        if not 0 < body_length <= CHUNK_SIZE:
            raise ProtocolValidationError("Invalid file chunk length")
    elif body_length != 0:
        raise ProtocolValidationError("Unexpected packet body")
    if message_type in _EMPTY_PACKETS:
        if payload:
            raise ProtocolValidationError("Unexpected control packet fields")
        return
    if message_type == "chat":
        text = payload.get("text")
        if (not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT_MESSAGE
                or any(not char.isprintable() and char not in "\n\t" for char in text)):
            raise ProtocolValidationError("Invalid chat message")
        return
    if message_type not in _TRANSFER_PACKETS:
        raise ProtocolValidationError("Unsupported message type")
    transfer_id = payload.get("transfer_id")
    if not isinstance(transfer_id, str) or not _HEX_32.fullmatch(transfer_id):
        raise ProtocolValidationError("Invalid transfer identifier")
    if message_type == "file_offer":
        filename = payload.get("filename")
        if not isinstance(filename, str) or not filename or not filename.isprintable() or len(filename.encode("utf8")) > MAX_FILENAME:
            raise ProtocolValidationError("Invalid filename")
    if message_type in {"file_offer", "file_complete"}:
        _validate_count(payload.get("size"))
        if not valid_fingerprint(payload.get("sha256")):
            raise ProtocolValidationError("Invalid SHA-256 digest")
    if message_type == "file_chunk":
        _validate_count(payload.get("offset"))


def _validate_count(value: object) -> None:
    if type(value) is not int or not 0 <= value <= 4096 * 1024 * 1024:
        raise ProtocolValidationError("Invalid byte count")


def validate_address(host: str, port: int) -> tuple[str, int]:
    if not isinstance(host, str) or type(port) is not int or not 1 <= port <= 65535:
        raise ProtocolValidationError("Provide a numeric IP address and a port from 1 to 65535")
    try:
        address = ipaddress.ip_address(host)
    except ValueError as exc:
        raise ProtocolValidationError("Host must be a numeric IP address") from exc
    if address.is_multicast or address.is_unspecified or str(address) == "255.255.255.255":
        raise ProtocolValidationError("Provide the peer's unicast IP address")
    return str(address), port
