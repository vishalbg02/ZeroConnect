"""Session-scoped membership, collaboration, and file access."""

from __future__ import annotations

import hashlib
import io
import json
import re
import secrets
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from .calls import RoomCalls

INVITE_SECONDS = 600
SESSION_SECONDS = 7200
FILE_LIMIT = 100 * 1024 * 1024
CHUNK_LIMIT = 1024 * 1024
ROOM_STORAGE_LIMIT = 512 * 1024 * 1024
MEMBER_LIMIT = 8


class GuestAccessError(Exception):
    """An action requires an authorized room participant."""


@dataclass
class Member:
    id: str
    name: str
    status: str = "waiting"
    seen: float = 0


@dataclass
class FileOffer:
    id: str
    name: str
    owner: str
    size: int
    sha256: str
    created: float
    receipts: dict[str, str] = field(default_factory=dict)


@dataclass
class Upload:
    offer: FileOffer
    offset: int = 0
    digest: object = field(default_factory=hashlib.sha256)


class GuestSession:
    def __init__(self, host: str, file_limit: int):
        self.host = host
        self.file_limit = min(file_limit, FILE_LIMIT)
        self.created = time.monotonic()
        self._lock = threading.RLock()
        self.invite = secrets.token_urlsafe(24)
        self._invites: dict[str, float] = {}
        self._members: dict[str, Member] = {}
        self._host_token = secrets.token_urlsafe(32)
        self._closed = False
        self._messages: deque[dict] = deque(maxlen=200)
        self._notes: dict[str, dict] = {}
        self._requests: dict[str, dict] = {}
        self._files: dict[str, FileOffer] = {}
        self._uploads: dict[str, Upload] = {}
        self._tickets: dict[str, tuple[str, str, float]] = {}
        self._storage = TemporaryDirectory(prefix="zc-room-", ignore_cleanup_errors=True)
        self._calls = RoomCalls()

    @property
    def browser_host_token(self) -> str:
        return self._host_token

    def issue_invite(self, label: str = "") -> str:
        label = label.strip().upper()
        if label and not re.fullmatch(r"[A-Z0-9]+(?:-[A-Z0-9]+)*", label):
            raise ValueError("Use letters, numbers, and single hyphens in the invite prefix.")
        if len(label) > 20:
            raise ValueError("Use up to 20 characters for the invite prefix.")
        with self._lock:
            self._ensure_open()
            now = time.monotonic()
            self._invites = {code: expiry for code, expiry in self._invites.items() if expiry > now}
            if len(self._invites) >= MEMBER_LIMIT:
                raise ValueError("Wait for an outstanding code to expire or be used.")
            random_part = secrets.token_urlsafe(24)
            code = f"{label}-{random_part}" if label else random_part
            self._invites[code] = now + INVITE_SECONDS
            return code

    def _ensure_open(self) -> None:
        if self._closed:
            raise GuestAccessError("This room has ended.")

    def _name(self, actor: str) -> str:
        if actor == "host":
            return self.host
        return next((m.name for m in self._members.values() if m.id == actor), "Former guest")

    def _actor(self, side: str, token: str, *, approved: bool = True) -> str:
        self._ensure_open()
        if side == "host" or token and token == self._host_token:
            return "host"
        member = self._members.get(token)
        if member is None or member.status == "removed":
            raise GuestAccessError("This guest access has ended. Ask the host for a new invite.")
        if approved and member.status != "active":
            raise GuestAccessError("Wait for the host to approve your request.")
        member.seen = time.monotonic()
        return member.id

    def host_snapshot(self) -> dict:
        with self._lock:
            status = "closed"
            if not self._closed:
                statuses = {member.status for member in self._members.values()}
                if "active" in statuses:
                    status = "active"
                elif "waiting" in statuses:
                    status = "waiting"
                elif self.invite and time.monotonic() < self.created + INVITE_SECONDS:
                    status = "inviting"
                elif self._invites:
                    status = "inviting"
                elif statuses == {"declined"}:
                    status = "declined"
                else:
                    status = "expired"
            result = self._snapshot("host", status, reveal=not self._closed)
            result["invites"] = [
                {"code": code, "seconds": max(0, int(expiry - time.monotonic()))}
                for code, expiry in [(self.invite, self.created + INVITE_SECONDS), *self._invites.items()]
                if code and expiry > time.monotonic()
            ]
            return result

    def guest_snapshot(self, token: str) -> dict:
        with self._lock:
            actor = self._actor("guest", token, approved=False)
            state = "active" if actor == "host" else self._members[token].status
            return self._snapshot(actor, state, reveal=state == "active", admin=False)

    def _snapshot(self, actor: str, status: str, *, reveal: bool, admin: bool = True) -> dict:
        now = time.monotonic()
        members = [
            {"id": member.id, "name": member.name, "status": member.status,
             "online": now - member.seen < 25}
            for member in self._members.values() if admin or member.status == "active"
        ] if reveal else []
        if reveal and now - getattr(self, "_host_seen", 0) < 25:
            members.insert(0, {"id": "host", "name": self.host, "status": "active", "online": True})
        return {
            "status": status, "host": self.host, "viewer": actor, "guest": self._name(actor),
            "members": members, "file_limit": self.file_limit,
            "messages": list(self._messages) if reveal else [],
            "files": [self._file_view(item, actor) for item in self._files.values()] if reveal else [],
            "notes": [dict(row) for row in sorted(self._notes.values(), key=lambda row: (not row["pinned"], row["created"]))] if reveal else [],
            "requests": list(self._requests.values()) if admin and reveal else [],
        }

    def join(self, name: str, invite: str) -> str:
        with self._lock:
            self._ensure_open()
            first = bool(self.invite and secrets.compare_digest(invite.encode(), self.invite.encode()))
            expires = self.created + INVITE_SECONDS if first else self._invites.get(invite, 0)
            if time.monotonic() >= expires:
                raise GuestAccessError("This invite is invalid, expired, or already used.")
            if sum(m.status in {"waiting", "active"} for m in self._members.values()) >= MEMBER_LIMIT:
                raise ValueError("This room is full.")
            name = name.strip()
            if not 1 <= len(name) <= 40 or not name.isprintable():
                raise ValueError("Enter a display name of 1–40 printable characters.")
            if name.casefold() == self.host.casefold() or any(m.name.casefold() == name.casefold() and m.status in {"waiting", "active"} for m in self._members.values()):
                raise ValueError("That name is already in use in this room.")
            if first:
                self.invite = ""
            else:
                del self._invites[invite]
            self._members = {key: member for key, member in self._members.items()
                             if member.status in {"waiting", "active"} or time.monotonic() - member.seen < 60}
            if len(self._members) >= 64:
                raise ValueError("Please wait before sending another join request.")
            token = secrets.token_urlsafe(32)
            self._members[token] = Member(secrets.token_hex(8), name, seen=time.monotonic())
            return token

    def approve(self, allowed: bool, member_id: str | None = None) -> None:
        with self._lock:
            member = next((m for m in self._members.values() if m.status == "waiting" and member_id in {None, m.id}), None)
            if member is None:
                raise GuestAccessError("There is no join request to review.")
            member.status = "active" if allowed else "declined"

    def remove_member(self, member_id: str) -> None:
        with self._lock:
            member = next((m for m in self._members.values() if m.id == member_id and m.status == "active"), None)
            if member is None:
                raise GuestAccessError("That guest is no longer in the room.")
            member.status = "removed"
            self._calls.disconnect(member.id)
            for upload in list(self._uploads.values()):
                if upload.offer.owner == member.id:
                    self._path(upload.offer.id).unlink(missing_ok=True)
                    del self._uploads[upload.offer.id]

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self.invite = self._host_token = ""
            for records in (self._invites, self._members, self._messages, self._notes, self._requests,
                            self._files, self._uploads, self._tickets):
                records.clear()
            self._calls.close()
            self._storage.cleanup()

    def send_message(self, side: str, message: str, token: str = "") -> None:
        with self._lock:
            actor = self._actor(side, token)
            message = self._text(message, 2000)
            self._messages.append({"sender": "host" if actor == "host" else "guest", "actor": actor,
                                   "author": self._name(actor), "text": message, "time": time.time()})

    @staticmethod
    def _text(value: str, maximum: int) -> str:
        if not isinstance(value, str) or not 1 <= len(value.strip()) <= maximum:
            raise ValueError(f"Enter text between 1 and {maximum} characters.")
        return value.strip()

    def add_note(self, side: str, title: str, body: str, kind: str, assignee: str = "", token: str = "") -> None:
        with self._lock:
            actor = self._actor(side, token)
            if len(self._notes) >= 100:
                raise ValueError("This room already has 100 notes and tasks.")
            if kind not in {"note", "task"}:
                raise ValueError("Choose a note or a task.")
            if assignee and (kind != "task" or assignee != "host" and not any(m.id == assignee and m.status == "active" for m in self._members.values())):
                raise ValueError("Select a participant in this room.")
            key = secrets.token_hex(12)
            self._notes[key] = {"id": key, "title": self._text(title, 100), "body": self._text(body, 6000),
                                "kind": kind, "actor": actor, "author": self._name(actor), "created": time.time(),
                                "assignee": assignee, "assigned_to": self._name(assignee) if assignee else "",
                                "pinned": False, "done": False}

    def change_note(self, side: str, key: str, operation: str, token: str = "") -> None:
        with self._lock:
            actor = self._actor(side, token)
            row = self._notes.get(key)
            if row is None:
                raise ValueError("This note is unavailable.")
            if operation == "pin" and actor == "host":
                row["pinned"] = not row["pinned"]
            elif operation == "remove" and actor in {"host", row["actor"]}:
                del self._notes[key]
            elif operation == "done" and row["kind"] == "task" and actor in {"host", row["actor"], row["assignee"]}:
                row["done"] = not row["done"]
            else:
                raise GuestAccessError("You cannot update this item.")

    def request_ai(self, token: str, question: str) -> None:
        with self._lock:
            actor = self._actor("guest", token)
            if len(self._requests) >= 12:
                raise ValueError("The AI request list is full.")
            key = secrets.token_hex(8)
            self._requests[key] = {"id": key, "author": self._name(actor), "text": self._text(question, 600)}

    def dismiss_request(self, key: str) -> None:
        with self._lock:
            self._requests.pop(key, None)

    def _path(self, key: str) -> Path:
        return Path(self._storage.name) / key

    @staticmethod
    def _filename(name: str) -> str:
        name = name.replace("\\", "/").rsplit("/", 1)[-1]
        safe = re.sub(r"[^a-zA-Z0-9._ -]", "_", name)[:120].strip(" .") or "download"
        if re.match(r"^(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)", safe, re.I):
            safe = "_" + safe
        return safe

    def _reserve(self, actor: str, name: str, size: int) -> FileOffer:
        if type(size) is not int or not 0 <= size <= self.file_limit:
            raise ValueError("This file is above the session limit.")
        if len(self._files) + len(self._uploads) >= 30:
            raise ValueError("This room already has 30 files and pending uploads.")
        allocated = sum(item.size for item in self._files.values()) + sum(item.offer.size for item in self._uploads.values())
        if allocated + size > ROOM_STORAGE_LIMIT:
            raise ValueError("The room has reached its temporary storage limit.")
        return FileOffer(secrets.token_hex(16), self._filename(name), actor, size, "", time.time())

    def offer_file(self, side: str, name: str, content: bytes, token: str = "") -> None:
        with self._lock:
            item = self._reserve(self._actor(side, token), name, len(content))
            self._path(item.id).write_bytes(content)
            item.sha256 = hashlib.sha256(content).hexdigest()
            self._files[item.id] = item

    def authorize_upload(self, token: str) -> None:
        with self._lock:
            self._actor("guest", token)

    def begin_upload(self, token: str, name: str, size: int, key: str = "") -> dict:
        with self._lock:
            actor = self._actor("guest", token)
            current = self._uploads.get(key)
            if key:
                finished = self._files.get(key)
                if finished and (finished.owner, finished.name, finished.size) == (actor, self._filename(name), size):
                    return {"id": key, "offset": finished.size, "complete": True}
                if current is None or current.offer.owner != actor:
                    raise GuestAccessError("This upload is unavailable.")
                if (current.offer.name, current.offer.size) != (self._filename(name), size):
                    raise ValueError("Reselect the original file to resume.")
            else:
                offer = self._reserve(actor, name, size)
                self._path(offer.id).touch(exist_ok=False)
                current = self._uploads[offer.id] = Upload(offer)
            return {"id": current.offer.id, "offset": current.offset}

    def cancel_upload(self, token: str, key: str) -> None:
        with self._lock:
            actor = self._actor("guest", token)
            upload = self._uploads.get(key)
            if upload is None or upload.offer.owner != actor:
                raise GuestAccessError("This upload is unavailable.")
            self._path(key).unlink(missing_ok=True)
            del self._uploads[key]

    def upload_chunk(self, token: str, key: str, offset: int, chunk: bytes) -> dict:
        with self._lock:
            actor = self._actor("guest", token)
            upload = self._uploads.get(key)
            if upload is None or upload.offer.owner != actor:
                raise GuestAccessError("This upload is unavailable.")
            end = upload.offset + len(chunk)
            if offset != upload.offset or end > upload.offer.size or len(chunk) > CHUNK_LIMIT:
                raise ValueError("The upload offset changed. Resume this file to continue.")
            with self._path(key).open("r+b") as handle:
                handle.seek(offset)
                handle.write(chunk)
                handle.truncate(end)
            upload.digest.update(chunk)
            upload.offset = end
            if end == upload.offer.size:
                upload.offer.sha256 = upload.digest.hexdigest()
                self._files[key] = upload.offer
                del self._uploads[key]
            return {"offset": end, "complete": key in self._files}

    def _file_view(self, item: FileOffer, actor: str) -> dict:
        sender = item.owner == actor
        return {"id": item.id, "name": item.name, "owner": item.owner, "author": self._name(item.owner),
                "sender": "host" if item.owner == "host" else "guest", "mine": sender,
                "size": item.size, "sha256": item.sha256, "created": item.created,
                "status": "shared" if sender else item.receipts.get(actor, "offered"),
                "download_count": sum(state == "downloaded" for state in item.receipts.values())}

    def _file(self, file_id: str) -> FileOffer:
        item = self._files.get(file_id)
        if item is None:
            raise ValueError("This file is no longer available.")
        return item

    def review_file(self, side: str, file_id: str, accept: bool, token: str = "") -> None:
        with self._lock:
            actor = self._actor(side, token)
            item = self._file(file_id)
            if item.owner == actor or actor in item.receipts:
                raise GuestAccessError("Only a recipient can review a pending offer.")
            item.receipts[actor] = "accepted" if accept else "declined"

    def remove_file(self, side: str, file_id: str, token: str = "") -> None:
        with self._lock:
            actor = self._actor(side, token)
            item = self._file(file_id)
            if actor not in {"host", item.owner}:
                raise GuestAccessError("Only the sender or host can remove this file.")
            self._path(file_id).unlink(missing_ok=True)
            del self._files[file_id]

    def _downloadable(self, actor: str, key: str) -> FileOffer:
        item = self._file(key)
        if item.owner == actor or item.receipts.get(actor) not in {"accepted", "downloaded"}:
            raise GuestAccessError("Accept this offer before downloading.")
        return item

    def _verified_handle(self, item: FileOffer):
        handle = self._path(item.id).open("rb")
        try:
            if hashlib.file_digest(handle, "sha256").hexdigest() != item.sha256:
                raise RuntimeError("File integrity check failed.")
            handle.seek(0)
            return handle
        except BaseException:
            handle.close()
            raise

    def download(self, side: str, file_id: str, token: str = "") -> tuple[FileOffer, bytes]:
        with self._lock:
            actor = self._actor(side, token)
            item = self._downloadable(actor, file_id)
            with self._verified_handle(item) as handle:
                return item, handle.read()

    def issue_download(self, side: str, key: str, token: str = "") -> str:
        with self._lock:
            actor = self._actor(side, token)
            self._downloadable(actor, key)
            now = time.monotonic()
            self._tickets = {t: entry for t, entry in self._tickets.items() if entry[2] > now}
            if len(self._tickets) >= 128:
                raise ValueError("Too many live downloads. Try again shortly.")
            ticket = secrets.token_urlsafe(32)
            self._tickets[ticket] = (actor, key, now + 900)
            return ticket

    def open_download(self, ticket: str):
        with self._lock:
            self._ensure_open()
            entry = self._tickets.get(ticket)
            if entry is None or entry[2] <= time.monotonic():
                raise GuestAccessError("This download link expired.")
            actor, key, _ = entry
            if actor != "host" and not any(m.id == actor and m.status == "active" for m in self._members.values()):
                raise GuestAccessError("Your access to this room has ended.")
            item = self._downloadable(actor, key)
            return actor, item, self._verified_handle(item)

    def mark_downloaded(self, actor: str, key: str) -> None:
        with self._lock:
            if key in self._files:
                self._files[key].receipts[actor] = "downloaded"

    def document(self, key: str) -> tuple[str, bytes]:
        with self._lock:
            item = self._file(key)
            if item.owner != "host" and item.receipts.get("host") not in {"accepted", "downloaded"}:
                raise GuestAccessError("Accept this file before using it with AI.")
            if item.size > 8 * 1024 * 1024:
                raise ValueError("Select an AI source document no larger than 8 MiB.")
            with self._verified_handle(item) as handle:
                return item.name, handle.read()

    def export(self, transcript: bool) -> bytes:
        with self._lock:
            self._ensure_open()
            data = io.BytesIO()
            with ZipFile(data, "w", compression=ZIP_DEFLATED) as archive:
                archive.writestr("notes-and-tasks.json", json.dumps(list(self._notes.values()), indent=2))
                archive.writestr("file-manifest.json", json.dumps([
                    {key: value for key, value in self._file_view(item, "host").items() if key != "owner"}
                    for item in self._files.values()
                ], indent=2))
                if transcript:
                    archive.writestr("transcript.json", json.dumps(list(self._messages), indent=2))
            return data.getvalue()

    def call(self, token: str, data: dict) -> None:
        with self._lock:
            actor = self._actor("guest", token)
            self._host_presence(actor)
            active = self._available_callers()
            self._calls.command(actor, data, active)

    def call_events(self, token: str, after: int) -> list[dict]:
        with self._lock:
            actor = self._actor("guest", token)
            self._host_presence(actor)
            self._calls.remove_offline(self._available_callers())
            return self._calls.events(actor, after)

    def _available_callers(self) -> set[str]:
        now = time.monotonic()
        active = {m.id for m in self._members.values() if m.status == "active" and now - m.seen < 40}
        if now - getattr(self, "_host_seen", 0) < 40:
            active.add("host")
        return active

    def _host_presence(self, actor: str) -> None:
        if actor == "host":
            self._host_seen = time.monotonic()
