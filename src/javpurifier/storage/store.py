"""SQLite storage for settings, custom rules and rename history.

Design goals
------------
* One file, zero external services, safe for concurrent HTTP handler threads.
* Batch history is the source of truth for undo: each successful rename is an
  entry that records its directory, source and target relative paths.
* Legacy v1 history can be imported as archived (``undoable = 0``) batches.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Union

from ..core.models import BatchSummary, CustomRule, Options, normalize_custom_rules

SCHEMA_VERSION = 2

SETTING_KEYS = ("options", "last_folder", "scope", "recursive", "legacy_imports")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS custom_rules (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    position INTEGER NOT NULL,
    kind     TEXT NOT NULL,
    find     TEXT NOT NULL,
    replace  TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS batches (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    folder     TEXT NOT NULL,
    scope      TEXT NOT NULL DEFAULT 'files',
    recursive  INTEGER NOT NULL DEFAULT 0,
    status     TEXT NOT NULL DEFAULT 'applied',
    undoable   INTEGER NOT NULL DEFAULT 1,
    total      INTEGER NOT NULL DEFAULT 0,
    failed     INTEGER NOT NULL DEFAULT 0,
    note       TEXT NOT NULL DEFAULT '',
    undone_at  TEXT
);

CREATE TABLE IF NOT EXISTS batch_entries (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id   INTEGER NOT NULL REFERENCES batches(id) ON DELETE CASCADE,
    seq        INTEGER NOT NULL,
    source_rel TEXT NOT NULL,
    target_rel TEXT NOT NULL,
    state      TEXT NOT NULL DEFAULT 'applied',
    size       INTEGER NOT NULL DEFAULT 0,
    mtime      REAL NOT NULL DEFAULT 0,
    error      TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_entries_batch ON batch_entries(batch_id, seq);
CREATE INDEX IF NOT EXISTS idx_batches_status ON batches(status, id);

CREATE TABLE IF NOT EXISTS metadata_cache (
    code       TEXT PRIMARY KEY,
    payload    TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, db_path: Union[str, Path]):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._initialize()

    # ------------------------------------------------------------------ setup
    @contextmanager
    def _connection(self):
        """Yield a short-lived connection and always close it afterwards.

        ``sqlite3.Connection`` as a context manager only commits/rolls back; it
        does not close the handle. On Windows an unclosed handle keeps its WAL
        files locked, so we close explicitly.
        """

        connection = sqlite3.connect(str(self.db_path), timeout=15)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            yield connection
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._lock, self._connection() as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.executescript(_SCHEMA)
            connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            connection.commit()

    # ------------------------------------------------------------------ settings
    def get_setting(self, key: str, default: Any = None) -> Any:
        with self._lock, self._connection() as connection:
            row = connection.execute(
                "SELECT value FROM settings WHERE key = ?", (key,)
            ).fetchone()
        if row is None:
            return default
        try:
            return json.loads(row["value"])
        except (TypeError, ValueError):
            return default

    def set_setting(self, key: str, value: Any) -> None:
        payload = json.dumps(value, ensure_ascii=False)
        with self._lock, self._connection() as connection:
            connection.execute(
                "INSERT INTO settings(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, payload),
            )
            connection.commit()

    def get_options(self) -> Options:
        return Options.from_dict(self.get_setting("options", {}))

    def set_options(self, options: Options) -> None:
        self.set_setting("options", options.to_dict())

    # ------------------------------------------------------------------ rules
    def get_rules(self) -> List[CustomRule]:
        with self._lock, self._connection() as connection:
            rows = connection.execute(
                "SELECT kind, find, replace FROM custom_rules ORDER BY position, id"
            ).fetchall()
        return [CustomRule(kind=row["kind"], find=row["find"], replace=row["replace"]) for row in rows]

    def set_rules(self, rules: Iterable[CustomRule]) -> List[CustomRule]:
        cleaned = normalize_custom_rules(list(rules))
        with self._lock, self._connection() as connection:
            connection.execute("DELETE FROM custom_rules")
            connection.executemany(
                "INSERT INTO custom_rules(position, kind, find, replace) VALUES(?, ?, ?, ?)",
                [(index, rule.kind, rule.find, rule.replace) for index, rule in enumerate(cleaned)],
            )
            connection.commit()
        return cleaned

    def export_settings(self) -> Dict[str, Any]:
        """Everything the UI needs to render the workbench for the first time."""

        last_folder = self.get_setting("last_folder", "") or ""
        scope = self.get_setting("scope", "files")
        if scope not in ("files", "folders"):
            scope = "files"
        return {
            "options": self.get_options().to_dict(),
            "rules": [rule.to_dict() for rule in self.get_rules()],
            "last_folder": str(last_folder),
            "scope": scope,
            "recursive": bool(self.get_setting("recursive", False)),
        }

    # ------------------------------------------------------------------ history
    def create_batch(
        self,
        folder: Union[str, Path],
        scope: str,
        recursive: bool,
        entries: List[Dict[str, Any]],
        *,
        undoable: bool = True,
        status: str = "applied",
        failed: int = 0,
        note: str = "",
        created_at: Optional[str] = None,
    ) -> int:
        """Insert a batch and its entries atomically; returns the batch id."""

        created = created_at or utc_now()
        with self._lock, self._connection() as connection:
            cursor = connection.execute(
                "INSERT INTO batches(created_at, folder, scope, recursive, status, undoable, total, failed, note) "
                "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    created,
                    str(folder),
                    scope,
                    1 if recursive else 0,
                    status,
                    1 if undoable else 0,
                    len(entries),
                    int(failed),
                    note,
                ),
            )
            batch_id = int(cursor.lastrowid)
            connection.executemany(
                "INSERT INTO batch_entries(batch_id, seq, source_rel, target_rel, state, size, mtime, error) "
                "VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        batch_id,
                        index,
                        str(entry["source_rel"]),
                        str(entry["target_rel"]),
                        str(entry.get("state", "applied")),
                        int(entry.get("size", 0) or 0),
                        float(entry.get("mtime", 0.0) or 0.0),
                        str(entry.get("error", "") or ""),
                    )
                    for index, entry in enumerate(entries)
                ],
            )
            connection.commit()
        return batch_id

    def _entry_dict(self, row: sqlite3.Row) -> Dict[str, Any]:
        return {
            "id": row["id"],
            "seq": row["seq"],
            "source_rel": row["source_rel"],
            "target_rel": row["target_rel"],
            "state": row["state"],
            "size": row["size"],
            "mtime": row["mtime"],
            "error": row["error"],
        }

    def _batch_from_row(self, connection: sqlite3.Connection, row: sqlite3.Row) -> BatchSummary:
        entry_rows = connection.execute(
            "SELECT id, seq, source_rel, target_rel, state, size, mtime, error "
            "FROM batch_entries WHERE batch_id = ? ORDER BY seq",
            (row["id"],),
        ).fetchall()
        return BatchSummary(
            id=row["id"],
            created_at=row["created_at"],
            folder=row["folder"],
            scope=row["scope"],
            recursive=bool(row["recursive"]),
            status=row["status"],
            undoable=bool(row["undoable"]),
            total=row["total"],
            failed=row["failed"],
            note=row["note"] or "",
            undone_at=row["undone_at"],
            entries=[self._entry_dict(entry) for entry in entry_rows],
        )

    def get_batch(self, batch_id: int) -> Optional[BatchSummary]:
        with self._lock, self._connection() as connection:
            row = connection.execute("SELECT * FROM batches WHERE id = ?", (int(batch_id),)).fetchone()
            if row is None:
                return None
            return self._batch_from_row(connection, row)

    def list_batches(self, limit: int = 100) -> List[BatchSummary]:
        limit = max(1, min(int(limit), 500))
        with self._lock, self._connection() as connection:
            rows = connection.execute(
                "SELECT * FROM batches ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
            return [self._batch_from_row(connection, row) for row in rows]

    def newer_pending_batch(self, batch_id: int) -> Optional[BatchSummary]:
        """Return the newest later batch that is still applied (blocks undo)."""

        with self._lock, self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM batches WHERE id > ? AND undoable = 1 "
                "AND status IN ('applied', 'partially_undone') ORDER BY id DESC LIMIT 1",
                (int(batch_id),),
            ).fetchone()
            if row is None:
                return None
            return self._batch_from_row(connection, row)

    def latest_pending_batch(self) -> Optional[BatchSummary]:
        with self._lock, self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM batches WHERE undoable = 1 AND status IN ('applied', 'partially_undone') "
                "ORDER BY id DESC LIMIT 1"
            ).fetchone()
            if row is None:
                return None
            return self._batch_from_row(connection, row)

    def set_entry_state(self, entry_id: int, state: str, error: str = "") -> None:
        with self._lock, self._connection() as connection:
            connection.execute(
                "UPDATE batch_entries SET state = ?, error = ? WHERE id = ?",
                (state, error, int(entry_id)),
            )
            connection.commit()

    def set_batch_status(self, batch_id: int, status: str, undone_at: Optional[str] = None) -> None:
        with self._lock, self._connection() as connection:
            connection.execute(
                "UPDATE batches SET status = ?, undone_at = ? WHERE id = ?",
                (status, undone_at, int(batch_id)),
            )
            connection.commit()

    # ------------------------------------------------------------------ metadata
    def save_metadata(self, code: str, payload: Dict[str, Any]) -> None:
        """Insert or replace cached metadata for a code (from the MDCx bridge)."""

        code = str(code).strip()
        if not code:
            raise ValueError("metadata code must not be empty")
        serialized = json.dumps(payload, ensure_ascii=False)
        with self._lock, self._connection() as connection:
            connection.execute(
                "INSERT INTO metadata_cache(code, payload, updated_at) VALUES(?, ?, ?) "
                "ON CONFLICT(code) DO UPDATE SET payload = excluded.payload, updated_at = excluded.updated_at",
                (code, serialized, utc_now()),
            )
            connection.commit()

    def get_metadata(self, code: str) -> Optional[Dict[str, Any]]:
        with self._lock, self._connection() as connection:
            row = connection.execute(
                "SELECT payload, updated_at FROM metadata_cache WHERE code = ?", (str(code).strip(),)
            ).fetchone()
        if row is None:
            return None
        try:
            payload = json.loads(row["payload"])
        except (TypeError, ValueError):
            return None
        if isinstance(payload, dict):
            payload = dict(payload)
            payload.setdefault("cached_at", row["updated_at"])
            return payload
        return None

    def list_metadata(self, limit: int = 200) -> List[Dict[str, Any]]:
        limit = max(1, min(int(limit), 1000))
        with self._lock, self._connection() as connection:
            rows = connection.execute(
                "SELECT code, payload, updated_at FROM metadata_cache ORDER BY updated_at DESC, code ASC LIMIT ?",
                (limit,),
            ).fetchall()
        items: List[Dict[str, Any]] = []
        for row in rows:
            try:
                payload = json.loads(row["payload"])
            except (TypeError, ValueError):
                continue
            if isinstance(payload, dict):
                payload = dict(payload)
                payload.setdefault("code", row["code"])
                payload["cached_at"] = row["updated_at"]
                items.append(payload)
        return items

    def metadata_count(self) -> int:
        with self._lock, self._connection() as connection:
            row = connection.execute("SELECT COUNT(*) AS total FROM metadata_cache").fetchone()
        return int(row["total"]) if row else 0

    def close(self) -> None:  # pragma: no cover - convenience
        """Reserved for symmetry; connections are opened per operation."""


# Defaults used when a key is missing from the database.
DEFAULT_SETTINGS = {
    "options": Options().to_dict(),
    "last_folder": "",
    "scope": "files",
    "recursive": False,
}
