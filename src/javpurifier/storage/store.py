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

SCHEMA_VERSION = 5

SETTING_KEYS = ("options", "last_folder", "scope", "recursive", "legacy_imports", "scratch")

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

-- Scratch (actor-based library filing).  These tables live in the same local
-- database as rename history and settings so the whole workflow stays
-- local-first and transactional.
CREATE TABLE IF NOT EXISTS scratch_actors (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_key  TEXT NOT NULL UNIQUE,
    name       TEXT NOT NULL,
    category   TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS scratch_aliases (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_id  INTEGER NOT NULL REFERENCES scratch_actors(id) ON DELETE CASCADE,
    alias     TEXT NOT NULL,
    alias_key TEXT NOT NULL,
    UNIQUE(actor_id, alias_key)
);

CREATE INDEX IF NOT EXISTS idx_scratch_aliases_key ON scratch_aliases(alias_key);

CREATE TABLE IF NOT EXISTS scratch_categories (
    name       TEXT PRIMARY KEY,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS scratch_moves (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at  TEXT NOT NULL,
    source      TEXT NOT NULL,
    destination TEXT NOT NULL,
    actor       TEXT NOT NULL,
    category    TEXT NOT NULL,
    work_name   TEXT NOT NULL,
    state       TEXT NOT NULL DEFAULT 'applied',
    undone_at   TEXT,
    previous_category TEXT NOT NULL DEFAULT '',
    actor_was_new     INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_scratch_moves_state ON scratch_moves(state, id);

-- MDCx → .strm target mirror mappings and run history.
CREATE TABLE IF NOT EXISTS sync_mappings (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    name             TEXT NOT NULL,
    source_path      TEXT NOT NULL,
    target_path      TEXT NOT NULL,
    enabled          INTEGER NOT NULL DEFAULT 1,
    auto_sync        INTEGER NOT NULL DEFAULT 1,
    settle_seconds   INTEGER NOT NULL DEFAULT 20,
    status           TEXT NOT NULL DEFAULT 'baseline_required',
    last_source_hash TEXT NOT NULL DEFAULT '',
    last_sync_at     TEXT,
    last_check_at    TEXT,
    last_error       TEXT NOT NULL DEFAULT '',
    last_run_id      INTEGER,
    created_at       TEXT NOT NULL,
    updated_at       TEXT NOT NULL,
    UNIQUE(source_path, target_path)
);

CREATE TABLE IF NOT EXISTS sync_runs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    mapping_id  INTEGER NOT NULL REFERENCES sync_mappings(id) ON DELETE CASCADE,
    trigger     TEXT NOT NULL,
    status      TEXT NOT NULL,
    started_at  TEXT NOT NULL,
    finished_at TEXT,
    source_hash TEXT NOT NULL DEFAULT '',
    counts_json TEXT NOT NULL DEFAULT '{}',
    error       TEXT NOT NULL DEFAULT '',
    trashed     INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_sync_runs_mapping ON sync_runs(mapping_id, id);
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
            # The v3.0 experiment stored optional MDCx metadata in this
            # database.  MDCx integration has been removed; clean up its cache
            # and settings when an old database is opened.  History, rules and
            # user preferences are untouched.
            connection.execute("DROP TABLE IF EXISTS metadata_cache")
            connection.execute("DELETE FROM settings WHERE key = 'mdcx'")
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

    # ------------------------------------------------------------------ scratch
    def list_scratch_actors(self) -> List[Dict[str, Any]]:
        """Return actor profiles (canonical folder name, category and aliases)."""

        with self._lock, self._connection() as connection:
            actor_rows = connection.execute(
                "SELECT id, actor_key, name, category FROM scratch_actors ORDER BY name COLLATE NOCASE"
            ).fetchall()
            alias_rows = connection.execute(
                "SELECT actor_id, alias FROM scratch_aliases ORDER BY id"
            ).fetchall()
        aliases: Dict[int, List[str]] = {}
        for row in alias_rows:
            aliases.setdefault(row["actor_id"], []).append(row["alias"])
        return [
            {
                "key": row["actor_key"],
                "name": row["name"],
                "category": row["category"] or "",
                "aliases": aliases.get(row["id"], []),
            }
            for row in actor_rows
        ]

    def get_scratch_actor(self, actor_key: str) -> Optional[Dict[str, Any]]:
        for actor in self.list_scratch_actors():
            if actor["key"] == actor_key:
                return actor
        return None

    def find_scratch_actor_by_alias(self, alias_key: str) -> Optional[Dict[str, Any]]:
        with self._lock, self._connection() as connection:
            row = connection.execute(
                "SELECT a.actor_key, a.name, a.category FROM scratch_aliases s "
                "JOIN scratch_actors a ON a.id = s.actor_id WHERE s.alias_key = ? LIMIT 1",
                (alias_key,),
            ).fetchone()
        if row is None:
            return None
        return {"key": row["actor_key"], "name": row["name"], "category": row["category"] or ""}

    def upsert_scratch_actor(
        self, actor_key: str, name: str, category: Optional[str] = None
    ) -> Dict[str, Any]:
        """Create or update one actor profile.

        ``category=None`` leaves an existing assignment untouched; an empty
        string explicitly clears it.  This is important for first-time actor
        classification, where the first confirmed move remembers the category.
        """

        now = utc_now()
        with self._lock, self._connection() as connection:
            row = connection.execute(
                "SELECT id, name, category FROM scratch_actors WHERE actor_key = ?", (actor_key,)
            ).fetchone()
            if row is None:
                connection.execute(
                    "INSERT INTO scratch_actors(actor_key, name, category, created_at, updated_at) "
                    "VALUES(?, ?, ?, ?, ?)",
                    (actor_key, name, category or "", now, now),
                )
            else:
                updated_category = row["category"] if category is None else (category or "")
                connection.execute(
                    "UPDATE scratch_actors SET name = ?, category = ?, updated_at = ? WHERE id = ?",
                    (name, updated_category, now, row["id"]),
                )
            connection.commit()
            saved = connection.execute(
                "SELECT id, actor_key, name, category FROM scratch_actors WHERE actor_key = ?",
                (actor_key,),
            ).fetchone()
            aliases = [
                item["alias"]
                for item in connection.execute(
                    "SELECT alias FROM scratch_aliases WHERE actor_id = ? ORDER BY id", (saved["id"],)
                ).fetchall()
            ]
        return {
            "key": saved["actor_key"],
            "name": saved["name"],
            "category": saved["category"] or "",
            "aliases": aliases,
        }

    def add_scratch_alias(self, actor_key: str, alias: str, alias_key: str) -> bool:
        with self._lock, self._connection() as connection:
            cursor = connection.execute(
                "INSERT OR IGNORE INTO scratch_aliases(actor_id, alias, alias_key) "
                "SELECT id, ?, ? FROM scratch_actors WHERE actor_key = ?",
                (alias, alias_key, actor_key),
            )
            connection.commit()
            return cursor.rowcount > 0

    def remove_scratch_alias(self, actor_key: str, alias_key: str) -> bool:
        with self._lock, self._connection() as connection:
            cursor = connection.execute(
                "DELETE FROM scratch_aliases WHERE alias_key = ? AND actor_id = "
                "(SELECT id FROM scratch_actors WHERE actor_key = ?)",
                (alias_key, actor_key),
            )
            connection.commit()
            return cursor.rowcount > 0

    def list_scratch_categories(self) -> List[str]:
        with self._lock, self._connection() as connection:
            rows = connection.execute(
                "SELECT name FROM scratch_categories ORDER BY name COLLATE NOCASE"
            ).fetchall()
        return [row["name"] for row in rows]

    def add_scratch_category(self, name: str) -> bool:
        with self._lock, self._connection() as connection:
            cursor = connection.execute(
                "INSERT OR IGNORE INTO scratch_categories(name, created_at) VALUES(?, ?)",
                (name, utc_now()),
            )
            connection.commit()
            return cursor.rowcount > 0

    def create_scratch_move(
        self,
        source: str,
        destination: str,
        actor: str,
        category: str,
        work_name: str,
        *,
        previous_category: str = "",
        actor_was_new: bool = False,
    ) -> int:
        with self._lock, self._connection() as connection:
            cursor = connection.execute(
                "INSERT INTO scratch_moves(created_at, source, destination, actor, category, work_name, state, "
                "previous_category, actor_was_new) VALUES(?, ?, ?, ?, ?, ?, 'applied', ?, ?)",
                (
                    utc_now(),
                    source,
                    destination,
                    actor,
                    category,
                    work_name,
                    previous_category,
                    1 if actor_was_new else 0,
                ),
            )
            connection.commit()
            return int(cursor.lastrowid)

    def _scratch_move_dict(self, row: sqlite3.Row) -> Dict[str, Any]:
        return {
            "id": row["id"],
            "created_at": row["created_at"],
            "source": row["source"],
            "destination": row["destination"],
            "actor": row["actor"],
            "category": row["category"],
            "work_name": row["work_name"],
            "state": row["state"],
            "undone_at": row["undone_at"],
            "can_undo": row["state"] == "applied",
            "previous_category": row["previous_category"] or "",
            "actor_was_new": bool(row["actor_was_new"]),
        }

    def get_scratch_move(self, move_id: int) -> Optional[Dict[str, Any]]:
        with self._lock, self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM scratch_moves WHERE id = ?", (int(move_id),)
            ).fetchone()
        return self._scratch_move_dict(row) if row is not None else None

    def list_scratch_moves(self, limit: int = 50) -> List[Dict[str, Any]]:
        limit = max(1, min(int(limit), 500))
        with self._lock, self._connection() as connection:
            rows = connection.execute(
                "SELECT * FROM scratch_moves ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [self._scratch_move_dict(row) for row in rows]

    def mark_scratch_move_undone(self, move_id: int) -> bool:
        with self._lock, self._connection() as connection:
            cursor = connection.execute(
                "UPDATE scratch_moves SET state = 'undone', undone_at = ? "
                "WHERE id = ? AND state = 'applied'",
                (utc_now(), int(move_id)),
            )
            connection.commit()
            return cursor.rowcount > 0

    def count_applied_scratch_moves(self, actor_key: str, exclude_id: Optional[int] = None) -> int:
        """Count moves that still justify an actor profile (used by undo)."""

        from ..scratch.recognition import normalize_key

        with self._lock, self._connection() as connection:
            rows = connection.execute(
                "SELECT id, actor FROM scratch_moves WHERE state = 'applied'"
            ).fetchall()
        count = 0
        for row in rows:
            if exclude_id is not None and row["id"] == int(exclude_id):
                continue
            if normalize_key(row["actor"]) == actor_key:
                count += 1
        return count

    def delete_scratch_actor(self, actor_key: str) -> bool:
        with self._lock, self._connection() as connection:
            cursor = connection.execute(
                "DELETE FROM scratch_actors WHERE actor_key = ?", (actor_key,)
            )
            connection.commit()
            return cursor.rowcount > 0

    # ------------------------------------------------------------------ sync
    def _sync_mapping_dict(self, row: sqlite3.Row) -> Dict[str, Any]:
        return {
            "id": row["id"],
            "name": row["name"],
            "source_path": row["source_path"],
            "target_path": row["target_path"],
            "enabled": bool(row["enabled"]),
            "auto_sync": bool(row["auto_sync"]),
            "settle_seconds": int(row["settle_seconds"]),
            "status": row["status"],
            "last_source_hash": row["last_source_hash"] or "",
            "last_sync_at": row["last_sync_at"],
            "last_check_at": row["last_check_at"],
            "last_error": row["last_error"] or "",
            "last_run_id": row["last_run_id"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def list_sync_mappings(self) -> List[Dict[str, Any]]:
        with self._lock, self._connection() as connection:
            rows = connection.execute("SELECT * FROM sync_mappings ORDER BY id").fetchall()
        return [self._sync_mapping_dict(row) for row in rows]

    def get_sync_mapping(self, mapping_id: int) -> Optional[Dict[str, Any]]:
        with self._lock, self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM sync_mappings WHERE id = ?", (int(mapping_id),)
            ).fetchone()
        return self._sync_mapping_dict(row) if row is not None else None

    def create_sync_mapping(
        self,
        name: str,
        source_path: str,
        target_path: str,
        *,
        settle_seconds: int = 20,
        enabled: bool = True,
        auto_sync: bool = True,
    ) -> Dict[str, Any]:
        now = utc_now()
        status = "baseline_required" if auto_sync else "manual"
        with self._lock, self._connection() as connection:
            cursor = connection.execute(
                "INSERT INTO sync_mappings(name, source_path, target_path, enabled, auto_sync, "
                "settle_seconds, status, created_at, updated_at) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    name,
                    source_path,
                    target_path,
                    1 if enabled else 0,
                    1 if auto_sync else 0,
                    int(settle_seconds),
                    status,
                    now,
                    now,
                ),
            )
            connection.commit()
            mapping_id = int(cursor.lastrowid)
        mapping = self.get_sync_mapping(mapping_id)
        if mapping is None:  # pragma: no cover - insert just succeeded
            raise RuntimeError("sync mapping insert did not persist")
        return mapping

    def update_sync_mapping(self, mapping_id: int, **fields: Any) -> Optional[Dict[str, Any]]:
        allowed = {
            "name",
            "enabled",
            "auto_sync",
            "settle_seconds",
            "status",
            "last_source_hash",
            "last_sync_at",
            "last_check_at",
            "last_error",
            "last_run_id",
        }
        updates = {key: value for key, value in fields.items() if key in allowed}
        if not updates:
            return self.get_sync_mapping(mapping_id)
        assignments: List[str] = []
        values: List[Any] = []
        for key, value in updates.items():
            if key in {"enabled", "auto_sync"}:
                value = 1 if value else 0
            assignments.append(f"{key} = ?")
            values.append(value)
        assignments.append("updated_at = ?")
        values.append(utc_now())
        values.append(int(mapping_id))
        with self._lock, self._connection() as connection:
            connection.execute(
                f"UPDATE sync_mappings SET {', '.join(assignments)} WHERE id = ?", values
            )
            connection.commit()
        return self.get_sync_mapping(mapping_id)

    def delete_sync_mapping(self, mapping_id: int) -> bool:
        with self._lock, self._connection() as connection:
            cursor = connection.execute(
                "DELETE FROM sync_mappings WHERE id = ?", (int(mapping_id),)
            )
            connection.commit()
            return cursor.rowcount > 0

    def _sync_run_dict(self, row: sqlite3.Row) -> Dict[str, Any]:
        try:
            counts = json.loads(row["counts_json"] or "{}")
        except (TypeError, ValueError):
            counts = {}
        return {
            "id": row["id"],
            "mapping_id": row["mapping_id"],
            "trigger": row["trigger"],
            "status": row["status"],
            "started_at": row["started_at"],
            "finished_at": row["finished_at"],
            "source_hash": row["source_hash"] or "",
            "counts": counts if isinstance(counts, dict) else {},
            "error": row["error"] or "",
            "trashed": int(row["trashed"] or 0),
        }

    def create_sync_run(
        self,
        mapping_id: int,
        trigger: str,
        *,
        status: str = "running",
        source_hash: str = "",
    ) -> int:
        with self._lock, self._connection() as connection:
            cursor = connection.execute(
                "INSERT INTO sync_runs(mapping_id, trigger, status, started_at, source_hash) "
                "VALUES(?, ?, ?, ?, ?)",
                (int(mapping_id), trigger, status, utc_now(), source_hash),
            )
            connection.commit()
            return int(cursor.lastrowid)

    def finish_sync_run(
        self,
        run_id: int,
        status: str,
        *,
        source_hash: str = "",
        counts: Optional[Dict[str, Any]] = None,
        error: str = "",
        trashed: int = 0,
    ) -> Optional[Dict[str, Any]]:
        with self._lock, self._connection() as connection:
            connection.execute(
                "UPDATE sync_runs SET status = ?, finished_at = ?, source_hash = ?, counts_json = ?, "
                "error = ?, trashed = ? WHERE id = ?",
                (
                    status,
                    utc_now(),
                    source_hash,
                    json.dumps(counts or {}, ensure_ascii=False),
                    error,
                    int(trashed),
                    int(run_id),
                ),
            )
            connection.commit()
        return self.get_sync_run(run_id)

    def get_sync_run(self, run_id: int) -> Optional[Dict[str, Any]]:
        with self._lock, self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM sync_runs WHERE id = ?", (int(run_id),)
            ).fetchone()
        return self._sync_run_dict(row) if row is not None else None

    def list_sync_runs(self, mapping_id: Optional[int] = None, limit: int = 50) -> List[Dict[str, Any]]:
        limit = max(1, min(int(limit), 500))
        with self._lock, self._connection() as connection:
            if mapping_id is None:
                rows = connection.execute(
                    "SELECT * FROM sync_runs ORDER BY id DESC LIMIT ?", (limit,)
                ).fetchall()
            else:
                rows = connection.execute(
                    "SELECT * FROM sync_runs WHERE mapping_id = ? ORDER BY id DESC LIMIT ?",
                    (int(mapping_id), limit),
                ).fetchall()
        return [self._sync_run_dict(row) for row in rows]

    def close(self) -> None:  # pragma: no cover - convenience
        """Reserved for symmetry; connections are opened per operation."""


# Defaults used when a key is missing from the database.
DEFAULT_SETTINGS = {
    "options": Options().to_dict(),
    "last_folder": "",
    "scope": "files",
    "recursive": False,
    "scratch": {},
}
