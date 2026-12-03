"""Opt-in, local snapshots of browser rooms with fresh access on restore."""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import shutil
import threading
import time
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING, BinaryIO

if TYPE_CHECKING:
    from .session import GuestSession

_FORMAT = 1
_ROOM_ID = re.compile(r"[0-9a-f]{24}")
_DIGEST = re.compile(r"[0-9a-f]{64}")
_METADATA_LIMIT = 16 * 1024 * 1024
MAX_SAVED_ROOMS = 10
MAX_SAVED_BYTES = 2 * 1024**3


@dataclass(frozen=True)
class SavedRoom:
    id: str
    name: str
    saved_at: float
    files: int
    has_transcript: bool
    damaged: bool = False


class RoomArchive:
    """Store host snapshots under the process's locked local profile."""

    def __init__(self, directory: Path):
        self._directory = directory
        self._lock = threading.RLock()

    def _entries(self) -> list[Path]:
        if self._directory.is_symlink():
            raise OSError("The saved room directory is a symbolic link.")
        if not self._directory.exists():
            return []
        return [
            entry for entry in self._directory.iterdir()
            if _ROOM_ID.fullmatch(entry.name) and not entry.is_symlink() and entry.is_dir()
        ]

    def _entry(self, key: str) -> Path:
        if not isinstance(key, str) or not _ROOM_ID.fullmatch(key):
            raise ValueError("Choose a saved room.")
        entry = self._directory / key
        if self._directory.is_symlink() or entry.is_symlink() or not entry.is_dir():
            raise ValueError("This saved room is unavailable.")
        return entry

    def list(self) -> tuple[SavedRoom, ...]:
        with self._lock:
            rooms = []
            for entry in self._entries():
                try:
                    record = _read_manifest(entry)
                    room = _describe(entry.name, record)
                except (OSError, ValueError):
                    room = SavedRoom(entry.name, "Unreadable saved room", entry.stat().st_mtime, 0, False, damaged=True)
                rooms.append(room)
            return tuple(sorted(rooms, key=lambda room: room.saved_at, reverse=True))

    def save(self, session: GuestSession, name: str, include_transcript: bool = False) -> SavedRoom:
        name = _room_name(name.strip() if isinstance(name, str) else name)
        with self._lock:
            entries = self._entries()
            if len(entries) >= MAX_SAVED_ROOMS:
                raise ValueError(f"Delete a saved room before saving again. Limit: {MAX_SAVED_ROOMS} rooms.")
            used = sum(
                item.stat().st_size for entry in entries for item in entry.iterdir()
                if not item.is_symlink() and item.is_file()
            )
            self._directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            key = secrets.token_hex(12)
            with TemporaryDirectory(prefix=".staging-", dir=self._directory) as stage:
                destination = Path(stage) / key
                destination.mkdir(mode=0o700)
                snapshot = session.write_archive_snapshot(destination, include_transcript, MAX_SAVED_BYTES - used)
                record = {"format": _FORMAT, "name": name, "saved_at": time.time(), **snapshot}
                manifest = json.dumps(record).encode("utf-8")
                if len(manifest) > _METADATA_LIMIT or used + len(manifest) + sum(row["size"] for row in snapshot["files"]) > MAX_SAVED_BYTES:
                    raise ValueError("The saved room storage limit was reached. Delete a saved room and try again.")
                (destination / "room.json").write_bytes(manifest)
                destination.rename(self._directory / key)
            return _describe(key, record)

    def restore(self, room_id: str, session: GuestSession) -> None:
        with self._lock:
            directory = self._entry(room_id)
            session.restore_archive_snapshot(directory, _read_manifest(directory))

    def delete(self, room_id: str) -> None:
        with self._lock:
            shutil.rmtree(self._entry(room_id))


def _room_name(value: object) -> str:
    if not isinstance(value, str) or not 1 <= len(value) <= 80 or not value.isprintable():
        raise ValueError("Enter a room name of 1–80 printable characters.")
    return value


def _read_manifest(directory: Path) -> dict:
    path = directory / "room.json"
    if path.is_symlink() or not path.is_file():
        raise ValueError("The saved room manifest is missing.")
    try:
        with path.open("rb") as stream:
            data = stream.read(_METADATA_LIMIT + 1)
        if len(data) > _METADATA_LIMIT:
            raise ValueError
        record = json.loads(data)
        if not isinstance(record, dict) or record["format"] != _FORMAT:
            raise ValueError
        _room_name(record["name"])
        _time(record["saved_at"])
        if not isinstance(record["files"], list) or len(record["files"]) > 30:
            raise ValueError
        if not isinstance(record["notes"], list) or len(record["notes"]) > 100:
            raise ValueError
        if record["messages"] is not None and (not isinstance(record["messages"], list) or len(record["messages"]) > 200):
            raise ValueError
    except (KeyError, ValueError, RecursionError):
        raise ValueError("The saved room manifest is damaged or unsupported.") from None
    return record


def _describe(key: str, record: dict) -> SavedRoom:
    return SavedRoom(key, record["name"], record["saved_at"], len(record["files"]), record["messages"] is not None)


def _time(value: object) -> float:
    if type(value) not in (int, float) or not 0 <= value < 253402300799:
        raise ValueError("The saved room has an invalid timestamp.")
    return value


def _text(value: object, length: int, *, empty: bool = False) -> str:
    if not isinstance(value, str) or not int(not empty) <= len(value) <= length:
        raise ValueError("The saved room has invalid text.")
    return value


def saved_notes(rows: list[dict]) -> dict[str, dict]:
    notes = {}
    for row in rows:
        if not isinstance(row, dict) or row.get("kind") not in ("note", "task"):
            raise ValueError("The saved room has an invalid note or task.")
        if type(row.get("pinned")) is not bool or type(row.get("done")) is not bool:
            raise ValueError("The saved room has an invalid task status.")
        due_date = _text(row.get("due_date", ""), 10, empty=True)
        if due_date and date.fromisoformat(due_date).isoformat() != due_date:
            raise ValueError("The saved room has an invalid due date.")
        key = secrets.token_hex(12)
        notes[key] = dict(
            id=key, title=_text(row.get("title"), 100), body=_text(row.get("body"), 6000),
            kind=row["kind"], actor="history", author=_text(row.get("author"), 80),
            created=_time(row.get("created")), assignee="host" if row.get("host_assigned") is True else "",
            assigned_to=_text(row.get("assigned_to"), 80, empty=True), due_date=due_date,
            pinned=row["pinned"], done=row["done"],
        )
    return notes


def saved_messages(rows: list[dict]) -> list[dict]:
    messages = []
    for row in rows:
        if not isinstance(row, dict) or row.get("sender") not in ("host", "guest"):
            raise ValueError("The saved room has an invalid message.")
        messages.append(dict(
            sender=row["sender"], actor="history", author=_text(row.get("author"), 80),
            text=_text(row.get("text"), 2000), time=_time(row.get("time")),
        ))
    return messages


def saved_file(row: object) -> tuple[str, int, str]:
    if not isinstance(row, dict) or type(row.get("size")) is not int or row["size"] < 0:
        raise ValueError("The saved room has an invalid file size.")
    digest = row.get("sha256")
    if not isinstance(digest, str) or not _DIGEST.fullmatch(digest):
        raise ValueError("The saved room has an invalid file digest.")
    return _text(row.get("name"), 121), row["size"], digest


def copy_verified(source: BinaryIO, destination: Path, size: int, expected_hash: str) -> None:
    """Copy one bounded blob and verify the bytes actually written."""
    digest = hashlib.sha256()
    copied = 0
    output = destination.open("xb")
    try:
        with output:
            while chunk := source.read(1024 * 1024):
                copied += len(chunk)
                if copied > size:
                    raise ValueError("A saved room file failed its integrity check.")
                digest.update(chunk)
                output.write(chunk)
            if copied != size or digest.hexdigest() != expected_hash:
                raise ValueError("A saved room file failed its integrity check.")
    except (ValueError, OSError):
        destination.unlink(missing_ok=True)
        raise
