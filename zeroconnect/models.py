"""Small immutable data models shared by the services and UI."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(slots=True)
class PeerRecord:
    peer_id: str
    display_name: str
    host: str
    port: int
    fingerprint: str
    first_seen: str | None = None
    last_seen: str | None = None
    status: str = "unknown"
    trusted: bool = False


@dataclass(slots=True)
class SessionRecord:
    session_id: str
    peer_id: str
    direction: str
    state: str
    started_at: str
    connected_at: str | None = None
    ended_at: str | None = None
    bytes_sent: int = 0
    bytes_received: int = 0
    error: str | None = None


@dataclass(slots=True)
class MessageRecord:
    peer_id: str
    direction: str
    body: str
    timestamp: str | None = None
    status: str = "sent"
    session_id: str | None = None


@dataclass(slots=True)
class TransferRecord:
    transfer_id: str
    peer_id: str
    direction: str
    filename: str
    size: int
    status: str
    sha256: str | None = None
    stored_path: str | None = None
    bytes_transferred: int = 0
    started_at: str | None = None
    completed_at: str | None = None
    average_bps: float | None = None
    error: str | None = None
    session_id: str | None = None


@dataclass(slots=True)
class ActivityEvent:
    event_type: str
    payload: dict
    created_at: str | None = None

    def timestamp(self) -> str:
        return self.created_at or datetime.utcnow().isoformat(timespec="seconds") + "Z"
