"""Messaging service facade used by the UI."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable


MAX_MESSAGE_LENGTH = 4096


@dataclass(slots=True)
class MessageResult:
    """Result returned after a message is submitted to the runtime."""

    accepted: bool
    message: str
    record: dict[str, Any] | None = None


def validate_message(body: str) -> tuple[bool, str]:
    if not isinstance(body, str):
        return False, "Message must be text."
    if not body.strip():
        return False, "Message cannot be empty."
    if len(body) > MAX_MESSAGE_LENGTH:
        return False, f"Message is limited to {MAX_MESSAGE_LENGTH:,} characters."
    return True, ""


def _resolve_callable(runtime: Any, *names: str) -> Callable[..., Any] | None:
    for name in names:
        candidate = getattr(runtime, name, None)
        if callable(candidate):
            return candidate
    return None


class MessageService:
    """Thin adapter that keeps the UI independent from runtime internals."""

    def __init__(self, runtime: Any) -> None:
        self.runtime = runtime

    def send(self, peer_id: str, body: str) -> MessageResult:
        valid, reason = validate_message(body)
        if not valid:
            return MessageResult(False, reason)

        sender = _resolve_callable(self.runtime, "send_message", "message_peer")
        if sender is None:
            return MessageResult(False, "The networking service is unavailable.")

        try:
            record = sender(peer_id, body.strip())
        except Exception as exc:  # UI should receive a safe, concise failure
            return MessageResult(False, f"Message could not be sent: {exc}")

        return MessageResult(True, "Message sent.", _normalise_record(record, peer_id, body))

    def history(self, peer_id: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        reader = _resolve_callable(
            self.runtime,
            "list_messages",
            "get_messages",
            "message_history",
        )
        if reader is None:
            return []
        try:
            rows = reader(peer_id=peer_id, limit=limit)
        except TypeError:
            try:
                rows = reader(peer_id, limit)
            except Exception:
                return []
        except Exception:
            return []
        return [dict(row) for row in (rows or [])]


def _normalise_record(record: Any, peer_id: str, body: str) -> dict[str, Any]:
    if isinstance(record, dict):
        return record
    return {
        "peer_id": peer_id,
        "body": body,
        "direction": "outgoing",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "status": "sent",
    }
