"""File transfer service facade and validation helpers."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Any, Callable


DEFAULT_MAX_FILE_SIZE = 100 * 1024 * 1024


def _resolve_callable(runtime: Any, *names: str) -> Callable[..., Any] | None:
    for name in names:
        candidate = getattr(runtime, name, None)
        if callable(candidate):
            return candidate
    return None


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_file(path: str | os.PathLike[str], max_size: int = DEFAULT_MAX_FILE_SIZE) -> tuple[bool, str, Path | None]:
    candidate = Path(path).expanduser()
    if not candidate.exists():
        return False, "Selected file does not exist.", None
    if not candidate.is_file():
        return False, "Selected path is not a regular file.", None
    try:
        size = candidate.stat().st_size
    except OSError as exc:
        return False, f"File could not be inspected: {exc}", None
    if size > max_size:
        return False, f"File exceeds the {max_size / 1024 / 1024:.0f} MB limit.", None
    return True, "", candidate


class FileTransferService:
    """Adapter for outgoing and incoming transfer commands."""

    def __init__(self, runtime: Any, max_size: int = DEFAULT_MAX_FILE_SIZE) -> None:
        self.runtime = runtime
        self.max_size = max_size

    def send(self, peer_id: str, path: str | os.PathLike[str]) -> tuple[bool, str, Any]:
        valid, reason, candidate = validate_file(path, self.max_size)
        if not valid or candidate is None:
            return False, reason, None

        sender = _resolve_callable(self.runtime, "send_file", "offer_file")
        if sender is None:
            return False, "The networking service is unavailable.", None
        try:
            result = sender(peer_id, candidate)
        except TypeError:
            result = sender(peer_id, str(candidate))
        except Exception as exc:
            return False, f"File transfer could not start: {exc}", None
        return True, "Transfer offer sent.", result

    def accept(self, transfer_id: str, destination: str | os.PathLike[str] | None = None) -> tuple[bool, str]:
        action = _resolve_callable(self.runtime, "accept_transfer", "accept_file")
        if action is None:
            return False, "The networking service is unavailable."
        try:
            if destination is None:
                action(transfer_id)
            else:
                action(transfer_id, Path(destination).expanduser())
        except Exception as exc:
            return False, f"Transfer could not be accepted: {exc}"
        return True, "Transfer accepted."

    def reject(self, transfer_id: str) -> tuple[bool, str]:
        action = _resolve_callable(self.runtime, "reject_transfer", "reject_file")
        if action is None:
            return False, "The networking service is unavailable."
        try:
            action(transfer_id)
        except Exception as exc:
            return False, f"Transfer could not be rejected: {exc}"
        return True, "Transfer rejected."

    def history(self, limit: int = 100) -> list[dict[str, Any]]:
        reader = _resolve_callable(self.runtime, "list_transfers", "get_transfers")
        if reader is None:
            return []
        try:
            rows = reader(limit=limit)
        except TypeError:
            try:
                rows = reader(limit)
            except Exception:
                return []
        except Exception:
            return []
        return [dict(row) for row in (rows or [])]
