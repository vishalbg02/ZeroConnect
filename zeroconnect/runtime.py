"""Lifecycle-managed runtime shared by Streamlit and background services."""

from __future__ import annotations

import queue
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Protocol

from .config import AppConfig, load_config
from .db import Database
from .logging_config import configure_logging


class RuntimeComponent(Protocol):
    def start(self) -> None: ...
    def stop(self) -> None: ...


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class Runtime:
    config: AppConfig
    db: Database = field(init=False)
    events: queue.Queue[dict[str, Any]] = field(default_factory=queue.Queue)
    _components: dict[str, RuntimeComponent] = field(default_factory=dict)
    _lock: threading.RLock = field(default_factory=threading.RLock)
    _started: bool = False

    def __post_init__(self) -> None:
        self.db = Database(self.config.db_path)
        self.logger = configure_logging(self.config.data_dir / "logs", self.config.log_level)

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
                for component in self._components.values():
                    component.start()
                    started.append(component)
            except Exception:
                for component in reversed(started):
                    try:
                        component.stop()
                    except Exception:
                        self.logger.exception("Failed to roll back runtime component")
                raise
            self._started = True
            self.publish("runtime.started", {"display_name": self.config.display_name})

    def stop(self) -> None:
        with self._lock:
            if not self._started:
                self.db.close()
                return
            for component in reversed(list(self._components.values())):
                try:
                    component.stop()
                except Exception:
                    self.logger.exception("Failed to stop runtime component")
            self._started = False
            self.publish("runtime.stopped", {})
            self.db.close()

    def publish(self, event_type: str, payload: dict[str, Any] | None = None, *, peer_id: str | None = None, persist: bool = True) -> dict[str, Any]:
        event = {"event_type": event_type, "payload": dict(payload or {}), "created_at": _now(), "peer_id": peer_id}
        self.events.put(event)
        if persist:
            self.db.record_event(event_type, event["payload"], peer_id=peer_id)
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

    def list_events(self, limit: int = 100) -> list[dict[str, Any]]:
        result = self._call_component("list_events", limit=limit)
        return result if isinstance(result, list) else self.db.list_events(limit)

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
        result = self._call_component("diagnostics")
        if isinstance(result, dict):
            return result
        return {
            "database": str(self.config.db_path),
            "download_directory": str(self.config.download_dir),
            "runtime_started": self.started,
            "registered_components": list(self._components),
        }

    def max_file_size(self) -> int:
        return self.config.max_file_size_bytes

    def temp_directory(self):
        path = self.config.data_dir / "tmp"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def get_config(self) -> AppConfig:
        return self.config

    def update_settings(self, **values: Any) -> AppConfig:
        if "port" in values and "tcp_port" not in values:
            values["tcp_port"] = values.pop("port")
        allowed = {"display_name", "download_dir", "tcp_port", "discovery_port", "discovery_enabled", "max_file_size_mb", "log_level"}
        for key, value in values.items():
            if key not in allowed or value is None:
                continue
            if key in {"download_dir"}:
                value = __import__("pathlib").Path(value).expanduser()
                value.mkdir(parents=True, exist_ok=True)
            setattr(self.config, key, value)
            self.db.set_setting(key, str(value) if key == "download_dir" else value)
        return self.config

    def close(self) -> None:
        self.stop()


def create_runtime(config: AppConfig | None = None) -> Runtime:
    resolved = config or load_config()
    runtime = Runtime(resolved)
    from .network.service import NetworkService

    runtime.register_component("network", NetworkService(resolved, runtime))
    return runtime
