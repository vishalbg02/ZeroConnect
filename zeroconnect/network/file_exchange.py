"""Manage the file offer, transfer, verification, and cleanup lifecycle."""
from __future__ import annotations

import hashlib
import os
import re
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, BinaryIO

from ..db import Database, utc_now
from .peer_manager import PeerConnection
from .protocol import CHUNK_SIZE, validate_message

_TRANSFER_IDLE = 120.0
_MAX_TRANSFERS = 16
_MAX_PER_PEER = 4
_SAFE_NAME = re.compile(r"[^A-Za-z0-9._ -]+")
_WINDOWS_RESERVED = re.compile(r"(?i)(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)")


@dataclass
class Transfer:
    transfer_id: str
    connection: PeerConnection
    filename: str
    size: int
    sha256: str
    status: str
    source: Path | None = None
    partial: Path | None = None
    directory: Path | None = None
    handle: BinaryIO | None = None
    digest: Any = field(default_factory=hashlib.sha256)
    count: int = 0
    started: float | None = None
    last_activity: float = field(default_factory=time.monotonic)
    last_progress_write: float = 0.0

    @property
    def peer_id(self) -> str:
        return self.connection.peer.peer_id

    def payload(self, **fields: Any) -> dict[str, Any]:
        return {"transfer_id": self.transfer_id, **fields}


class FileExchange:
    def __init__(self, db: Database, publish, config, local_peer_id: str) -> None:
        self.db = db
        self.publish = publish
        self.config = config
        self._partial_prefix = f".zc-{local_peer_id}-"
        self._lock = threading.RLock()
        self._entries: dict[str, Transfer] = {}
        self._senders: set[threading.Thread] = set()

    def offer(self, connection: PeerConnection, path: str | os.PathLike[str], session_id: str | None) -> dict[str, Any]:
        source = Path(path).expanduser().resolve()
        try:
            if not source.is_file():
                raise FileNotFoundError("Selected file is unavailable")
            size = source.stat().st_size
            if size > self.config.max_file_size_bytes:
                raise ValueError("File exceeds the configured size limit")
            digest = _sha256(source, self.config.max_file_size_bytes)
            transfer = Transfer(uuid.uuid4().hex, connection, source.name, size, digest, "awaiting_acceptance", source=source)
            payload = transfer.payload(filename=transfer.filename, size=size, sha256=digest)
            validate_message("file_offer", payload)
            with self._lock:
                self._require_capacity(connection)
                record = self._register(transfer, session_id, "outgoing")
            try:
                connection.send("file_offer", payload)
            except (OSError, ValueError) as exc:
                self._finish(transfer, "failed", "Could not send the transfer offer")
                raise ConnectionError("Could not send the transfer offer") from exc
            self.publish("transfer.offered", {"transfer_id": transfer.transfer_id, "size": size}, transfer.peer_id)
            return record
        except Exception:
            self._clean_staged_source(source)
            raise

    def accept(self, transfer_id: str, destination: str | os.PathLike[str] | None = None) -> None:
        with self._lock:
            transfer = self._pending_offer(transfer_id)
            try:
                directory = (Path(destination).expanduser() if destination else self.config.download_dir).resolve()
                directory.mkdir(parents=True, exist_ok=True)
                transfer.partial = directory / f"{self._partial_prefix}{uuid.uuid4().hex}.part"
                descriptor = os.open(transfer.partial, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
                transfer.directory = directory
                transfer.handle = os.fdopen(descriptor, "wb")
                self._start(transfer)
            except OSError:
                self._finish(transfer, "failed", "Unable to create a partial file in the download directory")
                self._notify_error(transfer)
                raise
        try:
            transfer.connection.send("file_accept", transfer.payload())
        except OSError:
            self._finish(transfer, "failed", "Peer disconnected before the transfer began")
            raise
        self.publish("transfer.accepted", {"transfer_id": transfer_id}, transfer.peer_id)

    def reject(self, transfer_id: str) -> None:
        with self._lock:
            transfer = self._pending_offer(transfer_id)
            self._finish(transfer, "rejected")
        transfer.connection.send("file_reject", transfer.payload())

    def handle(self, connection: PeerConnection, message_type: str, payload: dict[str, Any], body: bytes, session_id: str | None) -> None:
        if message_type == "file_offer":
            self._receive_offer(connection, payload, session_id)
            return
        with self._lock:
            transfer = self._entries.get(payload["transfer_id"])
            if transfer is None:
                # The local user may already have canceled or expired this transfer.
                return
            if transfer.connection is not connection:
                raise ValueError("Transfer belongs to another session")
            if message_type == "file_accept" and transfer.status == "awaiting_acceptance":
                self._start(transfer)
                sender = threading.Thread(target=self._send_file, args=(transfer,), name="zeroconnect-file-sender", daemon=True)
                self._senders.add(sender)
                sender.start()
                self.publish("transfer.accepted", {"transfer_id": transfer.transfer_id}, transfer.peer_id)
            elif message_type == "file_reject" and transfer.status == "awaiting_acceptance":
                self._finish(transfer, "rejected")
            elif message_type == "file_error":
                self._finish(transfer, "failed", "Peer could not complete or verify the transfer")
            elif message_type == "file_chunk" and transfer.handle is not None and transfer.status == "transferring":
                self._receive_chunk(transfer, payload["offset"], body)
            elif message_type == "file_complete" and transfer.handle is not None and transfer.status == "transferring":
                self._complete_incoming(transfer, payload)
            elif message_type == "file_complete_ack" and transfer.source is not None and transfer.status == "verifying":
                if payload.get("sha256") != transfer.sha256:
                    self._finish(transfer, "failed", "Receiver did not confirm the offered SHA-256 digest")
                else:
                    self._finish(transfer, "completed")
            else:
                raise ValueError("Unexpected file transfer state")

    def _receive_offer(self, connection: PeerConnection, payload: dict[str, Any], session_id: str | None) -> None:
        transfer = Transfer(payload["transfer_id"], connection, _safe_filename(payload["filename"]), payload["size"], payload["sha256"], "pending")
        with self._lock:
            if self.db.get_transfer(transfer.transfer_id):
                raise ValueError("Transfer identifier has already been used")
            try:
                self._require_capacity(connection)
            except RuntimeError:
                connection.send("file_reject", transfer.payload())
                return
            self._register(transfer, session_id, "incoming")
            if transfer.size > self.config.max_file_size_bytes:
                self._finish(transfer, "failed", "File exceeds the configured size limit")
                self._notify_error(transfer)
                return
        self.publish("transfer.requested", {"transfer_id": transfer.transfer_id, "size": transfer.size}, transfer.peer_id)

    def _pending_offer(self, transfer_id: str) -> Transfer:
        transfer = self._entries.get(transfer_id)
        if transfer is None or transfer.status != "pending":
            raise ValueError("This file offer is no longer pending")
        return transfer

    def _require_capacity(self, connection: PeerConnection) -> None:
        if len(self._entries) >= _MAX_TRANSFERS or sum(item.connection is connection for item in self._entries.values()) >= _MAX_PER_PEER:
            raise RuntimeError("Transfer capacity is full")
        if connection.session.closed:
            raise ConnectionError("Peer disconnected")

    def _register(self, transfer: Transfer, session_id: str | None, direction: str) -> dict[str, Any]:
        record = {"transfer_id": transfer.transfer_id, "session_id": session_id, "peer_id": transfer.peer_id,
                  "direction": direction, "filename": transfer.filename, "size": transfer.size,
                  "sha256": transfer.sha256, "status": transfer.status, "started_at": utc_now()}
        self.db.create_transfer(record)
        self._entries[transfer.transfer_id] = transfer
        return record

    def _start(self, transfer: Transfer) -> None:
        transfer.status = "transferring"
        transfer.started = time.monotonic()
        transfer.last_activity = transfer.started
        self.db.update_transfer(transfer.transfer_id, status=transfer.status)

    def _send_file(self, transfer: Transfer) -> None:
        try:
            assert transfer.source is not None
            digest = hashlib.sha256()
            with transfer.source.open("rb") as handle:
                while chunk := handle.read(CHUNK_SIZE):
                    with self._lock:
                        if self._entries.get(transfer.transfer_id) is not transfer:
                            return
                        offset = transfer.count
                        if offset + len(chunk) > transfer.size:
                            raise ValueError("Source file changed after offering it")
                    transfer.connection.send("file_chunk", transfer.payload(offset=offset), chunk)
                    digest.update(chunk)
                    with self._lock:
                        if self._entries.get(transfer.transfer_id) is not transfer:
                            return
                        self._update_progress(transfer, len(chunk))
            with self._lock:
                if self._entries.get(transfer.transfer_id) is not transfer:
                    return
                if transfer.count != transfer.size or digest.hexdigest() != transfer.sha256:
                    raise ValueError("Source file changed after offering it")
                transfer.status = "verifying"
                self.db.update_transfer(transfer.transfer_id, status=transfer.status)
            transfer.connection.send("file_complete", transfer.payload(size=transfer.size, sha256=transfer.sha256))
        except (OSError, ValueError) as exc:
            self._finish(transfer, "failed", str(exc) if isinstance(exc, ValueError) else "Outgoing file transfer failed")
            self._notify_error(transfer)
        finally:
            self.db.close()
            with self._lock:
                self._senders.discard(threading.current_thread())

    def _receive_chunk(self, transfer: Transfer, offset: int, body: bytes) -> None:
        if offset != transfer.count or offset + len(body) > transfer.size:
            raise ValueError("Unexpected file offset or size")
        assert transfer.handle is not None
        try:
            transfer.handle.write(body)
        except OSError:
            self._finish(transfer, "failed", "Unable to write the received file")
            self._notify_error(transfer)
            return
        transfer.digest.update(body)
        self._update_progress(transfer, len(body))

    def _complete_incoming(self, transfer: Transfer, payload: dict[str, Any]) -> None:
        if (transfer.count != transfer.size or payload["size"] != transfer.size or
                transfer.digest.hexdigest() != transfer.sha256 or payload["sha256"] != transfer.sha256):
            self._finish(transfer, "failed", "SHA-256 or received size verification failed")
            self._notify_error(transfer)
            return
        assert transfer.handle is not None and transfer.partial is not None and transfer.directory is not None
        try:
            transfer.handle.flush()
            os.fsync(transfer.handle.fileno())
            transfer.handle.close()
            transfer.handle = None
            target = _publish_unique(transfer.partial, transfer.directory / transfer.filename)
        except OSError:
            self._finish(transfer, "failed", "Unable to save the verified file to the download directory")
            self._notify_error(transfer)
            return
        self._finish(transfer, "completed", stored_path=str(target))
        transfer.connection.send("file_complete_ack", transfer.payload(sha256=transfer.sha256))

    def _update_progress(self, transfer: Transfer, size: int) -> None:
        transfer.count += size
        transfer.last_activity = time.monotonic()
        if transfer.last_activity - transfer.last_progress_write >= 0.25 or transfer.count == transfer.size:
            self.db.update_transfer(transfer.transfer_id, bytes_transferred=transfer.count, average_bps=self._speed(transfer))
            transfer.last_progress_write = transfer.last_activity

    def _speed(self, transfer: Transfer) -> float | None:
        if transfer.started is None:
            return None
        return transfer.count / max(time.monotonic() - transfer.started, 0.001)

    def _finish(self, transfer: Transfer, status: str, error: str | None = None, stored_path: str | None = None) -> None:
        with self._lock:
            if self._entries.get(transfer.transfer_id) is not transfer:
                return
            del self._entries[transfer.transfer_id]
            try:
                if transfer.handle:
                    transfer.handle.close()
            except OSError:
                pass
            if transfer.partial:
                try:
                    transfer.partial.unlink(missing_ok=True)
                except OSError:
                    pass
            if transfer.source:
                self._clean_staged_source(transfer.source)
            self.db.update_transfer(transfer.transfer_id, status=status, completed_at=utc_now(), error=error,
                                    stored_path=stored_path, bytes_transferred=transfer.count, average_bps=self._speed(transfer))
        self.publish(f"transfer.{status}", {"transfer_id": transfer.transfer_id, "size": transfer.count, "reason": error}, transfer.peer_id)

    def maintain(self, connection: PeerConnection) -> None:
        cutoff = time.monotonic() - _TRANSFER_IDLE
        with self._lock:
            expired = [transfer for transfer in self._entries.values() if transfer.connection is connection and transfer.last_activity < cutoff]
            for transfer in expired:
                self._finish(transfer, "failed", "Transfer timed out waiting for the peer")
        for transfer in expired:
            self._notify_error(transfer)

    def disconnect(self, connection: PeerConnection) -> None:
        with self._lock:
            for transfer in list(self._entries.values()):
                if transfer.connection is connection:
                    self._finish(transfer, "failed", "Peer disconnected before completion")

    def wait_for_senders(self) -> None:
        with self._lock:
            workers = list(self._senders)
        deadline = time.monotonic() + 2
        for worker in workers:
            worker.join(timeout=max(0, deadline - time.monotonic()))

    def recover_partial_files(self) -> None:
        """Remove stale temporary files from this identity's default download directory."""
        name_pattern = re.compile(re.escape(self._partial_prefix) + r"[0-9a-f]{32}\.part\Z")
        try:
            for partial in self.config.download_dir.glob(f"{self._partial_prefix}*.part"):
                if name_pattern.fullmatch(partial.name) and partial.is_file() and not partial.is_symlink():
                    partial.unlink(missing_ok=True)
        except OSError:
            pass

    def _notify_error(self, transfer: Transfer) -> None:
        try:
            transfer.connection.send("file_error", transfer.payload())
        except OSError:
            pass

    def _clean_staged_source(self, source: Path) -> None:
        root = (self.config.data_dir / "tmp" / "uploads").resolve()
        if source.parent.parent == root:
            try:
                source.unlink(missing_ok=True)
                source.parent.rmdir()
            except OSError:
                pass


def _sha256(path: Path, limit: int) -> str:
    digest = hashlib.sha256()
    count = 0
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            count += len(chunk)
            if count > limit:
                raise ValueError("File exceeds the configured size limit")
            digest.update(chunk)
    return digest.hexdigest()


def _safe_filename(name: str) -> str:
    # Apply both path conventions on every platform.
    leaf = name.replace("\\", "/").rsplit("/", 1)[-1]
    clean = _SAFE_NAME.sub("_", leaf).strip(" .")[:180].rstrip(" .")
    if not clean or _WINDOWS_RESERVED.match(clean):
        return "received_file"
    return clean


def _publish_unique(partial: Path, target: Path) -> Path:
    for index in range(10000):
        candidate = target if index == 0 else target.with_name(f"{target.stem}_{index}{target.suffix}")
        try:
            # From the same directory, link creates the verified final path atomically and never overwrites.
            os.link(partial, candidate)
            return candidate
        except FileExistsError:
            continue
    raise FileExistsError("No unused filename is available")
