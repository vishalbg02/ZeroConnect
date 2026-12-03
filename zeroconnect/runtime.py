"""Lifecycle-managed runtime shared by Streamlit and background services."""

from __future__ import annotations

import queue
import platform
import shutil
import socket
import sqlite3
import ssl
import sys
import threading
from tempfile import mkdtemp
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path, PureWindowsPath
from typing import Any, Protocol

from . import analytics
from .config import AppConfig, LIVE_SETTINGS, RESTART_SETTINGS, load_config, validate_settings
from .db import Database, event_metadata
from .guest.archive import RoomArchive
from .guest.server import GuestServer
from .logging_config import configure_logging
from .version import __version__

_COMMANDS = frozenset({"connect_peer", "connect_manual", "disconnect_peer", "trust_peer",
                       "reject_peer", "send_message", "offer_file", "offer_upload", "accept_transfer", "reject_transfer"})


class RuntimeComponent(Protocol):
    def start(self) -> None: ...
    def stop(self) -> None: ...


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class Runtime:
    config: AppConfig
    db: Database = field(init=False)
    events: queue.Queue[dict[str, Any]] = field(default_factory=lambda: queue.Queue(maxsize=256))
    _components: dict[str, RuntimeComponent] = field(default_factory=dict)
    _lock: threading.RLock = field(default_factory=threading.RLock)
    _started: bool = False

    def __post_init__(self) -> None:
        self.db = Database(self.config.db_path)
        saved = self.db.get_settings()
        restored = validate_settings(self.config, {key: saved[key] for key in (LIVE_SETTINGS | RESTART_SETTINGS) & saved.keys()})
        restored.download_dir.mkdir(parents=True, exist_ok=True)
        self.config = self._saved_config = restored
        self.logger = configure_logging(self.config.data_dir / "logs", self.config.log_level)
        self._commands: ThreadPoolExecutor | None = None
        self._command_slots = threading.BoundedSemaphore(8)
        self._profile_lock = None
        self.guest = GuestServer()
        self.room_archive = RoomArchive(self.config.data_dir / "saved-rooms")

    @property
    def started(self) -> bool:
        return self._started

    def is_healthy(self) -> bool:
        """Return whether the runtime is usable for UI actions."""
        if not self._started:
            return False
        for component in self._components.values():
            checker = getattr(component, "is_healthy", None)
            if callable(checker):
                try:
                    if not checker():
                        return False
                except Exception:
                    return False
        return True

    def register_component(self, name: str, component: RuntimeComponent) -> None:
        with self._lock:
            if self._started:
                raise RuntimeError("Cannot register a component after runtime start")
            self._components[name] = component

    def start(self) -> None:
        with self._lock:
            if self._started:
                return
            started: list[RuntimeComponent] = []
            try:
                self._lock_profile()
                self.db.recover_interrupted()
                for component in self._components.values():
                    component.start()
                    started.append(component)
                self.publish("runtime.started")
                self._commands = ThreadPoolExecutor(max_workers=4, thread_name_prefix="peer-command")
            except Exception:
                for component in reversed(started):
                    try:
                        component.stop()
                    except Exception:
                        self.logger.exception("Failed to roll back runtime component")
                self._unlock_profile()
                raise
            self._started = True

    def stop(self) -> None:
        with self._lock:
            if not self._started:
                self.db.close()
                return
            self._started = False
            commands, self._commands = self._commands, None
            try:
                self.guest.stop()
                if commands is not None:
                    commands.shutdown(cancel_futures=True)
                for component in reversed(list(self._components.values())):
                    try:
                        component.stop()
                    except Exception:
                        self.logger.error("Failed to stop runtime component")
                self.publish("runtime.stopped")
            finally:
                self._unlock_profile()

    def _lock_profile(self) -> None:
        lock = self.config.db_path.with_name(self.config.db_path.name + ".lock").open("a+b")
        try:
            if sys.platform == "win32":
                import msvcrt

                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            lock.close()
            raise RuntimeError("Another instance is using this local database.") from None
        self._profile_lock = lock

    def _unlock_profile(self) -> None:
        if self._profile_lock is not None:
            self._profile_lock.close()
            self._profile_lock = None

    def submit(self, method: str, *args: Any, **kwargs: Any) -> Future:
        if method not in _COMMANDS:
            raise ValueError("Unsupported background operation.")
        with self._lock:
            if self._commands is None:
                raise RuntimeError("Networking is offline.")
            if not self._command_slots.acquire(blocking=False):
                raise RuntimeError("Too many operations are pending. Try again shortly.")
            try:
                future = self._commands.submit(getattr(self, method), *args, **kwargs)
            except RuntimeError:
                self._command_slots.release()
                raise
            future.add_done_callback(lambda _: self._command_slots.release())
            return future

    def publish(self, event_type: str, payload: dict[str, Any] | None = None, *, peer_id: str | None = None, persist: bool = True) -> dict[str, Any]:
        event = {"event_type": event_type, "payload": event_metadata(payload), "created_at": _now(), "peer_id": peer_id}
        if persist:
            self.db.record_event(event_type, event["payload"], peer_id=peer_id)
        if event_type.startswith("runtime."):
            self.logger.info("%s", event_type)
        if event_type.endswith((".failed", ".error", "_error", ".fingerprint_changed")):
            self.logger.warning("%s", event_type)
        try:
            self.events.put_nowait(event)
        except queue.Full:
            pass  # The complete activity history is available in SQLite.
        return event

    def drain_events(self, limit: int = 100) -> list[dict[str, Any]]:
        drained: list[dict[str, Any]] = []
        for _ in range(max(0, limit)):
            try:
                drained.append(self.events.get_nowait())
            except queue.Empty:
                break
        return drained

    def _call_component(self, method: str, *args: Any, **kwargs: Any) -> Any:
        """Call the first registered service implementing ``method``."""
        for component in self._components.values():
            callback = getattr(component, method, None)
            if callback is not None:
                return callback(*args, **kwargs)
        return None

    def status_snapshot(self) -> dict[str, Any]:
        snapshot = {
            "started": self.started,
            "healthy": self.is_healthy(),
            "status": "Operational" if self.is_healthy() else "Stopped",
            "display_name": self.config.display_name,
            "host": self.config.host,
            "tcp_port": self.config.tcp_port,
            "discovery_port": self.config.discovery_port,
            "discovery_enabled": self.config.discovery_enabled,
            "components": list(self._components),
        }
        service_snapshot = self._call_component("status_snapshot")
        if isinstance(service_snapshot, dict):
            snapshot.update(service_snapshot)
        return snapshot

    def list_peers(self) -> list[dict[str, Any]]:
        result = self._call_component("list_peers")
        return result if isinstance(result, list) else self.db.list_peers()

    def list_sessions(self, limit: int = 100) -> list[dict[str, Any]]:
        result = self._call_component("list_sessions", limit=limit)
        return result if isinstance(result, list) else self.db.list_sessions(limit)

    def list_transfers(self, limit: int = 200) -> list[dict[str, Any]]:
        result = self._call_component("list_transfers", limit=limit)
        return result if isinstance(result, list) else self.db.list_transfers(limit)

    def list_events(self, limit: int = 100, offset: int = 0, category: str | None = None) -> list[dict[str, Any]]:
        return self.db.list_events(limit, offset, category)

    def recent_events(self, limit: int = 100) -> list[dict[str, Any]]:
        return self.list_events(limit)

    def list_messages(self, peer_id: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
        result = self._call_component("list_messages", peer_id, limit=limit)
        return result if isinstance(result, list) else self.db.list_messages(peer_id, limit)

    def connect_peer(self, peer: dict[str, Any] | str) -> Any:
        result = self._call_component("connect_peer", peer)
        if result is not None:
            return result
        record = peer if isinstance(peer, dict) else self.db.get_peer(peer)
        if isinstance(record, dict):
            return self.connect_manual(str(record.get("host", "")), int(record.get("port", self.config.tcp_port)), record.get("fingerprint"))
        return False

    def connect_manual(self, host: str, port: int | None = None, expected_fingerprint: str | None = None) -> Any:
        result = self._call_component("connect_manual", host, port, expected_fingerprint)
        if result is not None:
            return result
        return self._call_component("connect", host, int(port or self.config.tcp_port), expected_fingerprint=expected_fingerprint, allow_unknown=expected_fingerprint is not None)

    def disconnect_peer(self, peer_id: str) -> Any:
        result = self._call_component("disconnect_peer", peer_id)
        return result if result is not None else self._call_component("disconnect", peer_id)

    def trust_peer(self, peer_id: str) -> Any:
        return self._call_component("trust_peer", peer_id)

    def reject_peer(self, peer_id: str) -> Any:
        return self._call_component("reject_peer", peer_id)

    def send_message(self, peer_id: str, body: str) -> Any:
        return self._call_component("send_message", peer_id, body)

    def offer_file(self, peer_id: str, path: str) -> Any:
        return self._call_component("offer_file", peer_id, path)

    def offer_upload(self, peer_id: str, filename: str, buffer: memoryview) -> Any:
        if len(buffer) > self.max_file_size():
            raise ValueError("The upload exceeds the configured file size limit.")
        leaf = PureWindowsPath(filename).name
        portable = "".join(char if char.isprintable() and char not in '<>:"/\\|?*' else "_" for char in leaf)
        portable = portable.encode("utf-8")[:180].decode("utf-8", errors="ignore").strip(" .") or "upload"
        if PureWindowsPath(portable).is_reserved():
            portable = "_" + portable
        directory = Path(mkdtemp(prefix="upload-", dir=self.upload_directory()))
        path = directory / portable
        try:
            with path.open("xb") as target:
                target.write(buffer)
            return self.offer_file(peer_id, str(path))
        except Exception:
            shutil.rmtree(directory, ignore_errors=True)
            raise

    def send_file(self, peer_id: str, path: str) -> Any:
        return self.offer_file(peer_id, path)

    def accept_transfer(self, transfer_id: str, destination: str | None = None) -> Any:
        return self._call_component("accept_transfer", transfer_id, destination)

    def reject_transfer(self, transfer_id: str) -> Any:
        return self._call_component("reject_transfer", transfer_id)

    def pending_transfers(self) -> list[dict[str, Any]]:
        result = self._call_component("pending_transfers")
        if isinstance(result, list):
            return result
        return [row for row in self.db.list_transfers() if row.get("status") in {"pending", "requested", "awaiting_acceptance"}]

    def diagnostics(self) -> dict[str, Any]:
        network = self._call_component("diagnostics") or {}
        try:
            database_health = self.db.health()
            recent_errors = [event for event in self.db.list_events(100) if any(
                event["event_type"].endswith(suffix) for suffix in (".error", ".failed", "_error", ".fingerprint_changed")
            )][:12]
        except sqlite3.Error:
            database_health = {"status": "Unavailable"}
            recent_errors = []
        try:
            storage = shutil.disk_usage(self.config.download_dir).free
        except OSError:
            storage = None
        try:
            addresses = sorted({row[4][0] for row in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)})
        except OSError:
            addresses = []
        logs = []
        try:
            with (self.config.data_dir / "logs" / "zeroconnect.log").open("rb") as log:
                log.seek(max(0, log.seek(0, 2) - 4096))
                logs = [line for line in log.read().decode("utf-8", errors="replace").splitlines()
                        if line.endswith(("runtime.started", "runtime.stopped", ".failed", ".error", "_error", ".fingerprint_changed"))][-20:]
        except OSError:
            pass
        return {
            **network,
            "database": str(self.config.db_path),
            "database_health": database_health,
            "download_directory": str(self.config.download_dir),
            "storage_free_bytes": storage,
            "runtime_started": self.started,
            "python_version": sys.version.split()[0],
            "platform": platform.system(),
            "app_version": __version__,
            "tls": "TLS 1.3 enabled" if ssl.HAS_TLSv1_3 else "TLS 1.3 unavailable",
            "local_addresses": addresses,
            "recent_errors": recent_errors,
            "logs": logs,
        }

    def analytics_snapshot(self, days: int | None = None) -> dict[str, Any]:
        return analytics.snapshot(self.db, days)

    def max_file_size(self) -> int:
        return self.config.max_file_size_bytes

    def temp_directory(self):
        path = self.config.data_dir / "tmp"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def upload_directory(self) -> Path:
        path = self.temp_directory() / "uploads"
        path.mkdir(exist_ok=True)
        return path

    def get_config(self) -> AppConfig:
        return self._saved_config

    def restart_required(self) -> bool:
        return any(getattr(self.config, key) != getattr(self._saved_config, key) for key in RESTART_SETTINGS)

    def update_settings(self, **values: Any) -> AppConfig:
        if "port" in values and "tcp_port" not in values:
            values["tcp_port"] = values.pop("port")
        with self._lock:
            candidate = validate_settings(self._saved_config, values)
            if "download_dir" in values:
                candidate.download_dir.mkdir(parents=True, exist_ok=True)
            self.db.set_settings({
                key: str(candidate.download_dir) if key == "download_dir" else getattr(candidate, key)
                for key in values
            })
            for key in LIVE_SETTINGS & values.keys():
                setattr(self.config, key, getattr(candidate, key))
            self._saved_config = candidate
            return candidate

    def close(self) -> None:
        self.stop()


def create_runtime(config: AppConfig | None = None, *, guest_only: bool = False) -> Runtime:
    """Create a runtime, optionally with the browser room as its sole transport.

    The Streamlit product uses ``guest_only=True`` so it never opens the legacy
    peer or discovery listeners. The default preserves the direct service for
    library callers and migration tests.
    """
    resolved = config or load_config()
    runtime = Runtime(resolved)
    if not guest_only:
        from .network.service import NetworkService
        runtime.register_component("network", NetworkService(runtime.config, runtime))
    return runtime
