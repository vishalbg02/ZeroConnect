"""SQLite persistence with scoped connections and WAL mode."""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

_EVENT_FIELDS = {"reason", "code", "size", "transfer_id", "session_id", "direction", "status",
                 "handshake_ms", "local_confirmation_required"}


def event_metadata(payload: Mapping[str, Any] | None) -> dict[str, Any]:
    """Keep only bounded operational metadata in the activity trail."""
    return {
        key: value for key, value in (payload or {}).items()
        if key in _EVENT_FIELDS and (type(value) in (int, bool) or isinstance(value, str) and len(value) <= 160)
    }


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Database:
    """Thread-safe SQLite repository used by background services and Streamlit."""

    def __init__(self, path: Path | str):
        self.path = Path(path).expanduser()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._write_lock = threading.RLock()
        self.initialize()

    @contextmanager
    def _connection(self):
        connection = sqlite3.connect(self.path, timeout=3)
        connection.row_factory = sqlite3.Row
        try:
            connection.execute("PRAGMA foreign_keys=ON")
            with connection:
                yield connection
        finally:
            connection.close()

    def close(self) -> None:
        """Retained for callers. Operations close their own connections."""

    def initialize(self) -> None:
        with self._connection() as connection:
            connection.execute("PRAGMA journal_mode=WAL")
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
            CREATE INDEX IF NOT EXISTS idx_messages_time ON messages(timestamp);
            CREATE INDEX IF NOT EXISTS idx_transfers_time ON transfers(started_at);
            CREATE INDEX IF NOT EXISTS idx_sessions_time ON sessions(started_at);
            """
            )
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            if version < 1:
                connection.execute("BEGIN IMMEDIATE")
                connection.execute("PRAGMA secure_delete=ON")
                for row in connection.execute("SELECT id,payload_json FROM events"):
                    try:
                        payload = json.loads(row["payload_json"])
                    except (TypeError, ValueError):
                        payload = {}
                    clean = event_metadata(payload if isinstance(payload, dict) else {})
                    connection.execute("UPDATE events SET payload_json=? WHERE id=?", (json.dumps(clean), row["id"]))
                # The original protocol could pin a discovery fingerprint without a confirmation.
                connection.execute("UPDATE peers SET trusted=0 WHERE trusted<>0")
                connection.execute("PRAGMA user_version=1")

    def _execute_write(self, sql: str, params: Iterable[Any] = ()) -> int:
        with self._write_lock, self._connection() as connection:
            return int(connection.execute(sql, tuple(params)).lastrowid or 0)

    def _fetch_all(self, sql: str, params: Iterable[Any] = ()) -> list[dict[str, Any]]:
        with self._connection() as connection:
            return [dict(row) for row in connection.execute(sql, tuple(params))]

    def _fetch_one(self, sql: str, params: Iterable[Any] = ()) -> dict[str, Any] | None:
        with self._connection() as connection:
            row = connection.execute(sql, tuple(params)).fetchone()
            return dict(row) if row else None

    def set_setting(self, key: str, value: Any) -> None:
        self.set_settings({key: value})

    def set_settings(self, values: Mapping[str, Any]) -> None:
        now = utc_now()
        with self._write_lock, self._connection() as connection:
            connection.executemany(
                "INSERT INTO settings(key,value,updated_at) VALUES(?,?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
                [(key, json.dumps(value), now) for key, value in values.items()],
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
        return self._execute_write(
            "INSERT INTO messages(session_id,peer_id,direction,body,timestamp,status) VALUES(?,?,?,?,?,?)",
            (values.get("session_id"), values["peer_id"], values.get("direction", "outbound"), values["body"], values.get("timestamp", utc_now()), values.get("status", "sent")),
        )

    def list_messages(self, peer_id: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
        if peer_id:
            rows = self._fetch_all("SELECT * FROM messages WHERE peer_id=? ORDER BY timestamp DESC, id DESC LIMIT ?", (peer_id, limit))
        else:
            rows = self._fetch_all("SELECT * FROM messages ORDER BY timestamp DESC, id DESC LIMIT ?", (limit,))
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
        return self._execute_write(
            "INSERT INTO events(event_type,peer_id,created_at,payload_json) VALUES(?,?,?,?)",
            (event_type, peer_id, utc_now(), json.dumps(event_metadata(payload))),
        )

    def list_events(self, limit: int = 100, offset: int = 0, category: str | None = None) -> list[dict[str, Any]]:
        rows = self._fetch_all(
            "SELECT * FROM events WHERE (? IS NULL OR event_type LIKE ?) ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
            (category, f"{category}.%", max(0, min(limit, 1000)), max(0, offset)),
        )
        for row in rows:
            row["payload"] = json.loads(row["payload_json"])
        return rows

    def get_transfer(self, transfer_id: str) -> dict[str, Any] | None:
        return self._fetch_one("SELECT * FROM transfers WHERE transfer_id=?", (transfer_id,))

    def recover_interrupted(self) -> None:
        now = utc_now()
        with self._write_lock, self._connection() as connection:
            connection.execute(
                "UPDATE transfers SET status='failed', error='Interrupted by application restart', completed_at=? "
                "WHERE status IN ('pending','awaiting_acceptance','transferring','awaiting_verification','verifying')", (now,),
            )
            connection.execute(
                "UPDATE sessions SET state='closed', ended_at=? WHERE ended_at IS NULL "
                "AND state IN ('active','connecting','pending_trust','waiting_for_peer')",
                (now,),
            )

    def health(self) -> dict[str, Any]:
        with self._connection() as connection:
            mode = connection.execute("PRAGMA journal_mode").fetchone()[0]
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            connection.execute("SELECT id FROM events LIMIT 1").fetchone()
        return {"status": "Readable", "journal_mode": mode, "schema_version": version}

    def analytics_snapshot(self, since: str) -> dict[str, Any]:
        """Read aggregate counts and bounded detail from one database snapshot."""
        with self._connection() as connection:
            connection.execute("BEGIN")

            def rows(sql: str) -> list[dict[str, Any]]:
                return [dict(row) for row in connection.execute(sql, (since,))]

            summary = rows("""
                SELECT COUNT(*) AS total_transfers,
                       COUNT(CASE WHEN status='completed' THEN 1 END) AS successful_transfers,
                       COUNT(CASE WHEN status='failed' THEN 1 END) AS failed_transfers,
                       COUNT(CASE WHEN status='rejected' THEN 1 END) AS rejected_transfers,
                       COALESCE(SUM(bytes_transferred),0) AS bytes_transferred,
                       AVG(CASE WHEN status='completed' THEN average_bps END) AS average_bps
                FROM transfers WHERE COALESCE(started_at,'') >= ?
            """)[0]
            transfer_days = rows("""
                SELECT substr(started_at,1,10) AS day, COUNT(*) AS count,
                       SUM(bytes_transferred) AS bytes, status,
                       AVG(CASE WHEN status='completed' THEN average_bps END) AS average_bps
                FROM transfers WHERE started_at >= ? GROUP BY day,status ORDER BY day,status
            """)
            message_days = rows("""
                SELECT substr(timestamp,1,10) AS day, COUNT(*) AS count, direction
                FROM messages WHERE timestamp >= ? GROUP BY day,direction ORDER BY day,direction
            """)
            connection_days = rows("""
                SELECT substr(started_at,1,10) AS day, COUNT(*) AS count, state
                FROM sessions WHERE started_at >= ? GROUP BY day,state ORDER BY day,state
            """)
            connection_timing = rows("""
                SELECT substr(started_at,1,10) AS day,
                       COUNT(CASE WHEN julianday(connected_at) >= julianday(started_at) THEN 1 END) AS connection_samples,
                       AVG(CASE WHEN julianday(connected_at) >= julianday(started_at)
                           THEN (julianday(connected_at)-julianday(started_at))*86400 END) AS connect_seconds,
                       COUNT(CASE WHEN julianday(ended_at) >= julianday(connected_at) THEN 1 END) AS session_samples,
                       AVG(CASE WHEN julianday(ended_at) >= julianday(connected_at)
                           THEN (julianday(ended_at)-julianday(connected_at))*86400 END) AS session_seconds
                FROM sessions WHERE started_at >= ? AND connected_at IS NOT NULL
                GROUP BY day ORDER BY day
            """)
            transfer_sizes = rows("""
                SELECT CASE WHEN size < 1024 THEN 'Under 1 KiB'
                            WHEN size < 1048576 THEN '1 KiB–1 MiB'
                            WHEN size < 10485760 THEN '1–10 MiB'
                            ELSE '10 MiB and up' END AS bucket, COUNT(*) AS count
                FROM transfers WHERE started_at >= ? AND status='completed'
                GROUP BY bucket ORDER BY MIN(size)
            """)
            recent_sessions = rows("""
                SELECT session_id,peer_id,direction,state,started_at,connected_at,ended_at
                FROM sessions WHERE started_at >= ? ORDER BY started_at DESC LIMIT 100
            """)
        summary["total_messages"] = sum(row["count"] for row in message_days)
        summary["total_sessions"] = sum(row["count"] for row in connection_days)
        return {"summary": summary, "transfer_days": transfer_days, "message_days": message_days,
                "connection_days": connection_days, "connection_timing": connection_timing,
                "transfer_sizes": transfer_sizes, "recent_sessions": recent_sessions}

    def overview_metrics(self) -> dict[str, Any]:
        transfer = self._fetch_one("SELECT COUNT(*) AS total, SUM(CASE WHEN status='completed' THEN 1 ELSE 0 END) AS successful, SUM(CASE WHEN status='failed' THEN 1 ELSE 0 END) AS failed, COALESCE(SUM(bytes_transferred),0) AS bytes, COALESCE(AVG(CASE WHEN status='completed' THEN average_bps END),0) AS avg_bps FROM transfers") or {}
        peers = self._fetch_one("SELECT COUNT(*) AS total, SUM(CASE WHEN status='online' THEN 1 ELSE 0 END) AS online FROM peers") or {}
        sessions = self._fetch_one("SELECT COUNT(*) AS total, SUM(CASE WHEN state='active' THEN 1 ELSE 0 END) AS active FROM sessions") or {}
        return {"total_peers": int(peers.get("total") or 0), "online_peers": int(peers.get("online") or 0), "total_transfers": int(transfer.get("total") or 0), "successful_transfers": int(transfer.get("successful") or 0), "failed_transfers": int(transfer.get("failed") or 0), "bytes_transferred": int(transfer.get("bytes") or 0), "average_bps": float(transfer.get("avg_bps") or 0), "total_sessions": int(sessions.get("total") or 0), "active_sessions": int(sessions.get("active") or 0)}
