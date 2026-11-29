"""SQLite persistence with thread-local connections and WAL mode."""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Database:
    """Thread-safe SQLite repository used by background services and Streamlit."""

    def __init__(self, path: Path | str):
        self.path = Path(path).expanduser()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._local = threading.local()
        self._write_lock = threading.RLock()
        self.initialize()

    def _connection(self) -> sqlite3.Connection:
        connection = getattr(self._local, "connection", None)
        if connection is None:
            connection = sqlite3.connect(self.path, timeout=15, check_same_thread=False)
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys=ON")
            connection.execute("PRAGMA busy_timeout=15000")
            connection.execute("PRAGMA journal_mode=WAL")
            self._local.connection = connection
        return connection

    def close(self) -> None:
        connection = getattr(self._local, "connection", None)
        if connection is not None:
            connection.close()
            self._local.connection = None

    def initialize(self) -> None:
        connection = self._connection()
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS identity (
                singleton INTEGER PRIMARY KEY CHECK(singleton = 1),
                peer_id TEXT NOT NULL UNIQUE,
                display_name TEXT NOT NULL,
                public_key TEXT NOT NULL,
                private_key_encrypted TEXT NOT NULL,
                fingerprint TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS peers (
                peer_id TEXT PRIMARY KEY,
                display_name TEXT NOT NULL,
                host TEXT NOT NULL,
                port INTEGER NOT NULL,
                fingerprint TEXT NOT NULL,
                first_seen TEXT NOT NULL,
                last_seen TEXT NOT NULL,
                status TEXT NOT NULL,
                trusted INTEGER NOT NULL DEFAULT 0,
                source TEXT NOT NULL DEFAULT 'manual'
            );
            CREATE TABLE IF NOT EXISTS sessions (
                session_id TEXT PRIMARY KEY,
                peer_id TEXT NOT NULL,
                direction TEXT NOT NULL,
                state TEXT NOT NULL,
                started_at TEXT NOT NULL,
                connected_at TEXT,
                ended_at TEXT,
                bytes_sent INTEGER NOT NULL DEFAULT 0,
                bytes_received INTEGER NOT NULL DEFAULT 0,
                error TEXT
            );
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT,
                peer_id TEXT NOT NULL,
                direction TEXT NOT NULL,
                body TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                status TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS transfers (
                transfer_id TEXT PRIMARY KEY,
                session_id TEXT,
                peer_id TEXT NOT NULL,
                direction TEXT NOT NULL,
                filename TEXT NOT NULL,
                stored_path TEXT,
                size INTEGER NOT NULL,
                sha256 TEXT,
                started_at TEXT,
                completed_at TEXT,
                bytes_transferred INTEGER NOT NULL DEFAULT 0,
                average_bps REAL,
                status TEXT NOT NULL,
                error TEXT
            );
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_type TEXT NOT NULL,
                peer_id TEXT,
                created_at TEXT NOT NULL,
                payload_json TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_messages_peer_time ON messages(peer_id, timestamp);
            CREATE INDEX IF NOT EXISTS idx_transfers_status_time ON transfers(status, started_at);
            CREATE INDEX IF NOT EXISTS idx_events_time ON events(created_at);
            """
        )
        connection.commit()

    def _execute_write(self, sql: str, params: Iterable[Any] = ()) -> sqlite3.Cursor:
        with self._write_lock:
            connection = self._connection()
            cursor = connection.execute(sql, tuple(params))
            connection.commit()
            return cursor

    def _fetch_all(self, sql: str, params: Iterable[Any] = ()) -> list[dict[str, Any]]:
        rows = self._connection().execute(sql, tuple(params)).fetchall()
        return [dict(row) for row in rows]

    def _fetch_one(self, sql: str, params: Iterable[Any] = ()) -> dict[str, Any] | None:
        row = self._connection().execute(sql, tuple(params)).fetchone()
        return dict(row) if row else None

    def set_setting(self, key: str, value: Any) -> None:
        self._execute_write(
            "INSERT INTO settings(key,value,updated_at) VALUES(?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
            (key, json.dumps(value), utc_now()),
        )

    def get_setting(self, key: str, default: Any = None) -> Any:
        row = self._fetch_one("SELECT value FROM settings WHERE key=?", (key,))
        if not row:
            return default
        try:
            return json.loads(row["value"])
        except json.JSONDecodeError:
            return row["value"]

    def get_settings(self) -> dict[str, Any]:
        values: dict[str, Any] = {}
        for row in self._fetch_all("SELECT key,value FROM settings"):
            try:
                values[row["key"]] = json.loads(row["value"])
            except json.JSONDecodeError:
                values[row["key"]] = row["value"]
        return values

    def save_identity(self, values: Mapping[str, Any]) -> None:
        self._execute_write(
            "INSERT INTO identity(singleton,peer_id,display_name,public_key,private_key_encrypted,fingerprint,created_at) "
            "VALUES(1,?,?,?,?,?,?) ON CONFLICT(singleton) DO UPDATE SET peer_id=excluded.peer_id, "
            "display_name=excluded.display_name, public_key=excluded.public_key, private_key_encrypted=excluded.private_key_encrypted, "
            "fingerprint=excluded.fingerprint",
            tuple(values[key] for key in ("peer_id", "display_name", "public_key", "private_key_encrypted", "fingerprint", "created_at")),
        )

    def get_identity(self) -> dict[str, Any] | None:
        return self._fetch_one("SELECT peer_id,display_name,public_key,private_key_encrypted,fingerprint,created_at FROM identity WHERE singleton=1")

    def upsert_peer(self, values: Mapping[str, Any]) -> None:
        now = values.get("last_seen") or utc_now()
        first_seen = values.get("first_seen") or now
        self._execute_write(
            "INSERT INTO peers(peer_id,display_name,host,port,fingerprint,first_seen,last_seen,status,trusted,source) "
            "VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(peer_id) DO UPDATE SET display_name=excluded.display_name, "
            "host=excluded.host, port=excluded.port, fingerprint=excluded.fingerprint, last_seen=excluded.last_seen, "
            "status=excluded.status, source=excluded.source",
            (values["peer_id"], values["display_name"], values["host"], values["port"], values["fingerprint"], first_seen, now, values.get("status", "unknown"), int(bool(values.get("trusted", False))), values.get("source", "discovery")),
        )

    def set_peer_trust(self, peer_id: str, trusted: bool) -> None:
        self._execute_write("UPDATE peers SET trusted=? WHERE peer_id=?", (int(trusted), peer_id))

    def list_peers(self) -> list[dict[str, Any]]:
        return self._fetch_all("SELECT * FROM peers ORDER BY last_seen DESC")

    def get_peer(self, peer_id: str) -> dict[str, Any] | None:
        return self._fetch_one("SELECT * FROM peers WHERE peer_id=?", (peer_id,))

    def create_session(self, values: Mapping[str, Any]) -> str:
        session_id = values.get("session_id") or uuid.uuid4().hex
        self._execute_write(
            "INSERT INTO sessions(session_id,peer_id,direction,state,started_at,connected_at,ended_at,bytes_sent,bytes_received,error) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (session_id, values["peer_id"], values.get("direction", "outbound"), values.get("state", "connecting"), values.get("started_at", utc_now()), values.get("connected_at"), values.get("ended_at"), values.get("bytes_sent", 0), values.get("bytes_received", 0), values.get("error")),
        )
        return session_id

    def update_session(self, session_id: str, **values: Any) -> None:
        allowed = {"state", "connected_at", "ended_at", "bytes_sent", "bytes_received", "error"}
        values = {key: value for key, value in values.items() if key in allowed}
        if not values:
            return
        assignments = ", ".join(f"{key}=?" for key in values)
        self._execute_write(f"UPDATE sessions SET {assignments} WHERE session_id=?", (*values.values(), session_id))

    def list_sessions(self, limit: int = 100) -> list[dict[str, Any]]:
        return self._fetch_all("SELECT * FROM sessions ORDER BY started_at DESC LIMIT ?", (limit,))

    def insert_message(self, values: Mapping[str, Any]) -> int:
        cursor = self._execute_write(
            "INSERT INTO messages(session_id,peer_id,direction,body,timestamp,status) VALUES(?,?,?,?,?,?)",
            (values.get("session_id"), values["peer_id"], values.get("direction", "outbound"), values["body"], values.get("timestamp", utc_now()), values.get("status", "sent")),
        )
        return int(cursor.lastrowid)

    def list_messages(self, peer_id: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
        if peer_id:
            rows = self._fetch_all("SELECT * FROM messages WHERE peer_id=? ORDER BY timestamp DESC LIMIT ?", (peer_id, limit))
        else:
            rows = self._fetch_all("SELECT * FROM messages ORDER BY timestamp DESC LIMIT ?", (limit,))
        return rows[::-1]

    def create_transfer(self, values: Mapping[str, Any]) -> str:
        transfer_id = values.get("transfer_id") or uuid.uuid4().hex
        self._execute_write(
            "INSERT INTO transfers(transfer_id,session_id,peer_id,direction,filename,stored_path,size,sha256,started_at,completed_at,bytes_transferred,average_bps,status,error) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (transfer_id, values.get("session_id"), values["peer_id"], values.get("direction", "outbound"), values["filename"], values.get("stored_path"), values.get("size", 0), values.get("sha256"), values.get("started_at", utc_now()), values.get("completed_at"), values.get("bytes_transferred", 0), values.get("average_bps"), values.get("status", "pending"), values.get("error")),
        )
        return transfer_id

    def update_transfer(self, transfer_id: str, **values: Any) -> None:
        allowed = {"stored_path", "sha256", "completed_at", "bytes_transferred", "average_bps", "status", "error", "size"}
        values = {key: value for key, value in values.items() if key in allowed}
        if not values:
            return
        assignments = ", ".join(f"{key}=?" for key in values)
        self._execute_write(f"UPDATE transfers SET {assignments} WHERE transfer_id=?", (*values.values(), transfer_id))

    def list_transfers(self, limit: int = 200) -> list[dict[str, Any]]:
        rows = self._fetch_all("SELECT * FROM transfers ORDER BY COALESCE(started_at,'') DESC LIMIT ?", (limit,))
        for row in rows:
            row.setdefault("avg_bps", row.get("average_bps"))
            row.setdefault("throughput_bps", row.get("average_bps"))
            row.setdefault("created_at", row.get("started_at"))
        return rows

    def record_event(self, event_type: str, payload: Mapping[str, Any] | None = None, peer_id: str | None = None) -> int:
        cursor = self._execute_write("INSERT INTO events(event_type,peer_id,created_at,payload_json) VALUES(?,?,?,?)", (event_type, peer_id, utc_now(), json.dumps(dict(payload or {}), default=str)))
        return int(cursor.lastrowid)

    def list_events(self, limit: int = 100) -> list[dict[str, Any]]:
        return self._fetch_all("SELECT * FROM events ORDER BY created_at DESC, id DESC LIMIT ?", (limit,))

    def overview_metrics(self) -> dict[str, Any]:
        transfer = self._fetch_one("SELECT COUNT(*) AS total, SUM(CASE WHEN status='completed' THEN 1 ELSE 0 END) AS successful, SUM(CASE WHEN status='failed' THEN 1 ELSE 0 END) AS failed, COALESCE(SUM(bytes_transferred),0) AS bytes, COALESCE(AVG(CASE WHEN status='completed' THEN average_bps END),0) AS avg_bps FROM transfers") or {}
        peers = self._fetch_one("SELECT COUNT(*) AS total, SUM(CASE WHEN status='online' THEN 1 ELSE 0 END) AS online FROM peers") or {}
        sessions = self._fetch_one("SELECT COUNT(*) AS total, SUM(CASE WHEN state='active' THEN 1 ELSE 0 END) AS active FROM sessions") or {}
        return {"total_peers": int(peers.get("total") or 0), "online_peers": int(peers.get("online") or 0), "total_transfers": int(transfer.get("total") or 0), "successful_transfers": int(transfer.get("successful") or 0), "failed_transfers": int(transfer.get("failed") or 0), "bytes_transferred": int(transfer.get("bytes") or 0), "average_bps": float(transfer.get("avg_bps") or 0), "total_sessions": int(sessions.get("total") or 0), "active_sessions": int(sessions.get("active") or 0)}
