"""Configuration loading and validation for ZeroConnect."""

from __future__ import annotations

import os
import socket
from dataclasses import dataclass, field, replace
from ipaddress import IPv4Address
from pathlib import Path
from typing import Mapping

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - optional in minimal environments
    load_dotenv = None


def _env(mapping: Mapping[str, str], key: str, default: str) -> str:
    value = mapping.get(key, default)
    return value.strip() if isinstance(value, str) else default


def _int_env(mapping: Mapping[str, str], key: str, default: int, minimum: int, maximum: int) -> int:
    raw = _env(mapping, key, str(default))
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{key} must be an integer") from exc
    if not minimum <= value <= maximum:
        raise ValueError(f"{key} must be between {minimum} and {maximum}")
    return value


@dataclass(slots=True)
class AppConfig:
    """Validated runtime configuration.

    Paths are created by :func:`load_config`. Network components should use
    the configured ports and never assume an operating-system-specific path.
    """

    app_dir: Path
    data_dir: Path
    db_path: Path
    download_dir: Path
    display_name: str
    host: str = "0.0.0.0"
    tcp_port: int = 8765
    discovery_port: int = 8766
    discovery_enabled: bool = True
    max_file_size_mb: int = 100
    protocol_version: int = 1
    log_level: str = "INFO"
    identity_passphrase: str | None = None
    notify_transfers: bool = True
    show_activity_on_overview: bool = True
    metadata: dict[str, str] = field(default_factory=dict)

    @property
    def max_file_size_bytes(self) -> int:
        return self.max_file_size_mb * 1024 * 1024

    def get(self, key: str, default: object = None) -> object:
        """Mapping-style access used by the Streamlit settings page."""
        if key == "port":
            key = "tcp_port"
        return getattr(self, key, default)

RESTART_SETTINGS = frozenset({"display_name", "host", "tcp_port", "discovery_port", "discovery_enabled", "log_level"})
LIVE_SETTINGS = frozenset({"download_dir", "max_file_size_mb", "notify_transfers", "show_activity_on_overview"})


def validate_settings(config: AppConfig, values: Mapping[str, object]) -> AppConfig:
    changes = dict(values)
    if "port" in changes and "tcp_port" not in changes:
        changes["tcp_port"] = changes.pop("port")
    if changes.keys() - RESTART_SETTINGS - LIVE_SETTINGS:
        raise ValueError("Unknown setting")
    candidate = replace(config, **changes)
    if not isinstance(candidate.display_name, str) or not candidate.display_name.strip() or len(candidate.display_name.strip()) > 80 or any(not ch.isprintable() for ch in candidate.display_name):
        raise ValueError("Device name must contain 1 to 80 printable characters.")
    candidate.display_name = candidate.display_name.strip()
    try:
        candidate.host = str(IPv4Address(candidate.host))
    except (TypeError, ValueError):
        raise ValueError("Listening address must be an IPv4 address.") from None
    for port in (candidate.tcp_port, candidate.discovery_port):
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError("Ports must be integers between 1 and 65535.")
    if candidate.tcp_port == candidate.discovery_port:
        raise ValueError("Listening and discovery ports must differ.")
    if type(candidate.max_file_size_mb) is not int or not 1 <= candidate.max_file_size_mb <= 4096:
        raise ValueError("File size limit must be between 1 and 4096 MiB.")
    if any(type(value) is not bool for value in (candidate.discovery_enabled, candidate.notify_transfers, candidate.show_activity_on_overview)):
        raise ValueError("Discovery and display preferences must be true or false.")
    if candidate.log_level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
        raise ValueError("Choose a supported logging level.")
    if not isinstance(candidate.download_dir, (str, Path)) or not str(candidate.download_dir).strip():
        raise ValueError("Enter a download directory.")
    candidate.download_dir = Path(candidate.download_dir).expanduser().resolve()
    return candidate


def load_config(env: Mapping[str, str] | None = None, *, load_dotenv_file: bool = True) -> AppConfig:
    """Load configuration from environment variables and create directories."""

    if load_dotenv_file and load_dotenv is not None:
        load_dotenv()
    mapping = os.environ if env is None else env
    home = Path.home()
    app_dir = Path(_env(mapping, "ZEROCONNECT_APP_DIR", str(home / ".zeroconnect"))).expanduser()
    data_dir = Path(_env(mapping, "ZEROCONNECT_DATA_DIR", str(app_dir / "data"))).expanduser()
    download_dir = Path(_env(mapping, "ZEROCONNECT_DOWNLOAD_DIR", str(data_dir / "downloads"))).expanduser()
    db_path = Path(_env(mapping, "ZEROCONNECT_DB_PATH", str(data_dir / "zeroconnect.sqlite3"))).expanduser()

    display_key = "ZEROCONNECT_DISPLAY_NAME" if "ZEROCONNECT_DISPLAY_NAME" in mapping else "ZEROCONNECT_DEVICE_NAME"
    display_name = _env(mapping, display_key, socket.gethostname() or "ZeroConnect device")
    if not display_name:
        display_name = "ZeroConnect device"
    if len(display_name) > 80:
        raise ValueError("ZEROCONNECT_DISPLAY_NAME must be at most 80 characters")

    host = _env(mapping, "ZEROCONNECT_HOST", "0.0.0.0")
    max_file_size_mb = _int_env(mapping, "ZEROCONNECT_MAX_FILE_SIZE_MB", 100, 1, 4096)
    protocol_version = _int_env(mapping, "ZEROCONNECT_PROTOCOL_VERSION", 1, 1, 100)
    tcp_port_key = "ZEROCONNECT_TCP_PORT" if "ZEROCONNECT_TCP_PORT" in mapping else "ZEROCONNECT_PORT"
    tcp_port = _int_env(mapping, tcp_port_key, 8765, 1, 65535)
    discovery_port = _int_env(mapping, "ZEROCONNECT_DISCOVERY_PORT", 8766, 1, 65535)
    if tcp_port == discovery_port:
        raise ValueError("ZEROCONNECT_TCP_PORT and ZEROCONNECT_DISCOVERY_PORT must differ")

    discovery_enabled = _env(mapping, "ZEROCONNECT_DISCOVERY_ENABLED", "true").lower() in {"1", "true", "yes", "on"}
    log_level = _env(mapping, "ZEROCONNECT_LOG_LEVEL", "INFO").upper()
    if log_level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
        raise ValueError("ZEROCONNECT_LOG_LEVEL must be DEBUG, INFO, WARNING, ERROR, or CRITICAL")

    for directory in (app_dir, data_dir, download_dir, db_path.parent):
        directory.mkdir(parents=True, exist_ok=True)

    return AppConfig(
        app_dir=app_dir,
        data_dir=data_dir,
        db_path=db_path,
        download_dir=download_dir,
        display_name=display_name,
        host=host,
        tcp_port=tcp_port,
        discovery_port=discovery_port,
        discovery_enabled=discovery_enabled,
        max_file_size_mb=max_file_size_mb,
        protocol_version=protocol_version,
        log_level=log_level,
        identity_passphrase=_env(mapping, "ZEROCONNECT_IDENTITY_PASSPHRASE", _env(mapping, "ZEROCONNECT_KEY_PASSPHRASE", "")) or None,
    )
