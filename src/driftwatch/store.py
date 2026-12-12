from __future__ import annotations

import sqlite3
import threading
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

from .models import Validators, Watch

_SCHEMA = """
CREATE TABLE IF NOT EXISTS watches (
    url TEXT PRIMARY KEY,
    name TEXT NOT NULL DEFAULT '',
    etag TEXT,
    last_modified TEXT,
    last_checked_at TEXT,
    last_outcome TEXT
);
CREATE TABLE IF NOT EXISTS snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    url TEXT NOT NULL REFERENCES watches(url),
    checked_at TEXT NOT NULL,
    status_code INTEGER,
    content_hash TEXT NOT NULL,
    text TEXT NOT NULL,
    truncated INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS checks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    url TEXT NOT NULL REFERENCES watches(url),
    checked_at TEXT NOT NULL,
    outcome TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_snapshots_url ON snapshots(url, id);
CREATE INDEX IF NOT EXISTS idx_checks_url ON checks(url, id);
"""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class Store:
    """SQLite persistence for watches, snapshots, and check history.

    A single connection guarded by a lock keeps concurrent check workers
    simple and safe; SQLite serializes writers anyway, so the store is
    the natural place for that lock.
    """

    def __init__(
        self,
        path: str | Path = ":memory:",
        *,
        clock: Callable[[], str] = _utc_now_iso,
    ) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.executescript(_SCHEMA)
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def upsert_watch(self, watch: Watch) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO watches (url, name) VALUES (?, ?) "
                "ON CONFLICT(url) DO UPDATE SET name = excluded.name",
                (watch.url, watch.name),
            )
            self._conn.commit()

    def validators(self, url: str) -> Validators:
        with self._lock:
            row = self._conn.execute(
                "SELECT etag, last_modified FROM watches WHERE url = ?", (url,)
            ).fetchone()
        if row is None:
            return Validators()
        return Validators(etag=row["etag"], last_modified=row["last_modified"])

    def latest_snapshot(self, url: str) -> sqlite3.Row | None:
        with self._lock:
            return self._conn.execute(
                "SELECT * FROM snapshots WHERE url = ? ORDER BY id DESC LIMIT 1",
                (url,),
            ).fetchone()

    def snapshots(self, url: str, limit: int = 20) -> list[sqlite3.Row]:
        with self._lock:
            return list(
                self._conn.execute(
                    "SELECT * FROM snapshots WHERE url = ? ORDER BY id DESC LIMIT ?",
                    (url, limit),
                )
            )

    def checks(self, url: str | None = None, limit: int = 50) -> list[sqlite3.Row]:
        with self._lock:
            if url is None:
                return list(
                    self._conn.execute(
                        "SELECT * FROM checks ORDER BY id DESC LIMIT ?", (limit,)
                    )
                )
            return list(
                self._conn.execute(
                    "SELECT * FROM checks WHERE url = ? ORDER BY id DESC LIMIT ?",
                    (url, limit),
                )
            )

    def latest_change_pair(self, url: str) -> tuple[sqlite3.Row, sqlite3.Row] | None:
        """Newest snapshot plus the newest earlier snapshot with a different hash."""
        rows = self.snapshots(url, limit=100)
        if len(rows) < 2:
            return None
        newest = rows[0]
        for older in rows[1:]:
            if older["content_hash"] != newest["content_hash"]:
                return older, newest
        return None

    def record(
        self,
        watch: Watch,
        *,
        outcome: str,
        detail: str = "",
        validators: Validators | None = None,
        status_code: int | None = None,
        content_hash: str | None = None,
        text: str | None = None,
        truncated: bool = False,
    ) -> int | None:
        """Record one check in a single transaction; returns snapshot id if any."""
        checked_at = self._clock()
        with self._lock:
            cursor = self._conn.cursor()
            try:
                cursor.execute(
                    "UPDATE watches SET last_checked_at = ?, last_outcome = ? WHERE url = ?",
                    (checked_at, outcome, watch.url),
                )
                if validators is not None:
                    cursor.execute(
                        "UPDATE watches SET etag = ?, last_modified = ? WHERE url = ?",
                        (validators.etag, validators.last_modified, watch.url),
                    )
                snapshot_id: int | None = None
                if text is not None and content_hash is not None:
                    cursor.execute(
                        "INSERT INTO snapshots "
                        "(url, checked_at, status_code, content_hash, text, truncated) "
                        "VALUES (?, ?, ?, ?, ?, ?)",
                        (
                            watch.url,
                            checked_at,
                            status_code,
                            content_hash,
                            text,
                            1 if truncated else 0,
                        ),
                    )
                    snapshot_id = cursor.lastrowid
                cursor.execute(
                    "INSERT INTO checks (url, checked_at, outcome, detail) VALUES (?, ?, ?, ?)",
                    (watch.url, checked_at, outcome, detail),
                )
                self._conn.commit()
                return snapshot_id
            except Exception:
                self._conn.rollback()
                raise
