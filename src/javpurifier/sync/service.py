"""Database-backed mapping service and MDCx-completion watcher."""

from __future__ import annotations

import os
import sqlite3
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ..paths import normalize_path
from ..storage.store import Store
from .engine import (
    TRASH_DIR_NAME,
    TRASH_RETENTION_DAYS,
    SyncError,
    SyncPlan,
    apply_sync,
    build_source_manifest,
    plan_sync,
)
from .engine import _manifest_hash

DEFAULT_SETTLE_SECONDS = 20
DEFAULT_POLL_SECONDS = 5.0
RETRY_SECONDS = 60.0


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _path_key(value: Any) -> str:
    return os.path.normcase(str(normalize_path(value)))


def _same_path(first: Any, second: Any) -> bool:
    return _path_key(first) == _path_key(second)


def _is_within(child: Any, parent: Any) -> bool:
    child_key = _path_key(child)
    parent_key = _path_key(parent)
    try:
        return os.path.commonpath([child_key, parent_key]) == parent_key
    except ValueError:
        return False


def _require_existing_dir(path: Path, label: str, code_prefix: str) -> None:
    if not path.exists():
        raise SyncError(f"{code_prefix}_missing", f"{label}不存在: {path}", status=404)
    if not path.is_dir():
        raise SyncError("not_a_directory", f"{label}不是文件夹: {path}")


def _bool(value: Any, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, str):
        return value.strip().lower() not in {"0", "false", "no", "off", ""}
    return bool(value)


def _validate_settle(value: Any) -> int:
    if isinstance(value, bool):
        raise SyncError("bad_request", "settle_seconds 必须是整数")
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise SyncError("bad_request", "settle_seconds 必须是整数")
    if number < 1 or number > 3600:
        raise SyncError("bad_request", "settle_seconds 必须在 1–3600 秒之间")
    return number


class SyncService:
    """Mapping CRUD, preview and manual/auto execution over one SQLite store."""

    def __init__(self, store: Store, *, retention_days: int = TRASH_RETENTION_DAYS):
        self.store = store
        self.retention_days = int(retention_days)
        self._lock = threading.RLock()
        self._watcher_ref = None

    # ------------------------------------------------------------------ mapping
    def add_mapping(self, data: Dict[str, Any]) -> Dict[str, Any]:
        raw_source = data.get("source_path")
        raw_target = data.get("target_path")
        if not isinstance(raw_source, str) or not raw_source.strip():
            raise SyncError("bad_request", "请填写源目录")
        if not isinstance(raw_target, str) or not raw_target.strip():
            raise SyncError("bad_request", "请填写目标目录")
        source = normalize_path(raw_source.strip())
        target = normalize_path(raw_target.strip())
        _require_existing_dir(source, "源目录", "source")
        _require_existing_dir(target, "目标目录", "target")
        if _same_path(source, target) or _is_within(source, target) or _is_within(target, source):
            raise SyncError("path_overlap", "源目录与目标目录不能相同，也不能互相包含")
        settle = _validate_settle(data.get("settle_seconds", DEFAULT_SETTLE_SECONDS))
        enabled = _bool(data.get("enabled"), True)
        auto_sync = _bool(data.get("auto_sync"), True)
        name = str(data.get("name") or "").strip()[:120] or f"{source.name} → {target.name}"
        with self._lock:
            for existing in self.store.list_sync_mappings():
                if _same_path(existing["source_path"], source) and _same_path(existing["target_path"], target):
                    raise SyncError("mapping_exists", "相同的源 / 目标映射已经存在", status=409)
            try:
                return self.store.create_sync_mapping(
                    name,
                    str(source),
                    str(target),
                    settle_seconds=settle,
                    enabled=enabled,
                    auto_sync=auto_sync,
                )
            except sqlite3.IntegrityError:
                raise SyncError("mapping_exists", "相同的源 / 目标映射已经存在", status=409)

    def update_mapping(self, mapping_id: Any, data: Dict[str, Any]) -> Dict[str, Any]:
        number = self._mapping_id(mapping_id)
        fields: Dict[str, Any] = {}
        if "name" in data:
            name = str(data.get("name") or "").strip()[:120]
            if name:
                fields["name"] = name
        if "settle_seconds" in data:
            fields["settle_seconds"] = _validate_settle(data.get("settle_seconds"))
        if "enabled" in data:
            fields["enabled"] = _bool(data.get("enabled"), True)
        if "auto_sync" in data:
            fields["auto_sync"] = _bool(data.get("auto_sync"), True)
            mapping = self._mapping(number)
            if not mapping["last_source_hash"]:
                fields["status"] = "baseline_required" if fields["auto_sync"] else "manual"
        with self._lock:
            mapping = self._mapping(number)
            if fields.get("auto_sync") is True and not mapping["last_source_hash"]:
                fields["status"] = "baseline_required"
            updated = self.store.update_sync_mapping(number, **fields)
        if updated is None:  # pragma: no cover - mapping was fetched above
            raise SyncError("not_found", "同步映射不存在", status=404)
        return updated

    def delete_mapping(self, mapping_id: Any) -> bool:
        number = self._mapping_id(mapping_id)
        with self._lock:
            self._mapping(number)
            return self.store.delete_sync_mapping(number)

    def _mapping_id(self, value: Any) -> int:
        try:
            number = int(value)
        except (TypeError, ValueError):
            raise SyncError("bad_request", "无效的同步映射编号")
        return number

    def _mapping(self, mapping_id: int) -> Dict[str, Any]:
        mapping = self.store.get_sync_mapping(int(mapping_id))
        if mapping is None:
            raise SyncError("not_found", "同步映射不存在", status=404)
        return mapping

    def _validate_mapping_roots(self, mapping: Dict[str, Any]) -> Tuple[Path, Path]:
        source = normalize_path(mapping["source_path"])
        target = normalize_path(mapping["target_path"])
        _require_existing_dir(source, "源目录", "source")
        _require_existing_dir(target, "目标目录", "target")
        if _same_path(source, target) or _is_within(source, target) or _is_within(target, source):
            raise SyncError("path_overlap", "源目录与目标目录不能相同，也不能互相包含")
        return source, target

    # ------------------------------------------------------------------ preview / run
    def plan(self, mapping_id: Any) -> Dict[str, Any]:
        number = self._mapping_id(mapping_id)
        with self._lock:
            mapping = self._mapping(number)
        # Planning is read-only. Scanning a large existing .strm library can
        # take a few seconds, so do not hold the mutation lock (state / auto
        # sync polling must stay responsive). run() always rebuilds its own
        # plan under the lock before changing anything.
        source, target = self._validate_mapping_roots(mapping)
        try:
            plan = plan_sync(source, target, mapping_id=number)
        except SyncError as exc:
            self.store.update_sync_mapping(
                number, status="error", last_error=exc.message, last_check_at=_utc_now()
            )
            raise
        return plan.to_dict()

    def run(
        self,
        mapping_id: Any,
        *,
        trigger: str = "manual",
        confirm_empty_source: bool = False,
    ) -> Dict[str, Any]:
        number = self._mapping_id(mapping_id)
        if trigger not in {"manual", "auto", "notify"}:
            trigger = "manual"
        with self._lock:
            mapping = self._mapping(number)
            source, target = self._validate_mapping_roots(mapping)
            try:
                plan = plan_sync(source, target, mapping_id=number)
            except SyncError as exc:
                self.store.update_sync_mapping(
                    number, status="error", last_error=exc.message, last_check_at=_utc_now()
                )
                raise

            if plan.empty_source_blocked and not confirm_empty_source:
                message = (
                    "源目录没有任何文件，但目标目录仍有内容；为防挂载异常误删，已跳过清理。"
                    "确认源目录确实为空后可手动强制执行。"
                )
                run_id = self.store.create_sync_run(
                    number, trigger, status="blocked", source_hash=plan.source_hash
                )
                self.store.finish_sync_run(
                    run_id,
                    "blocked",
                    source_hash=plan.source_hash,
                    counts=plan.counts,
                    error="empty_source",
                )
                updated = self.store.update_sync_mapping(
                    number,
                    status="blocked",
                    last_error=message,
                    last_check_at=_utc_now(),
                    last_run_id=run_id,
                )
                return {
                    "mapping": updated,
                    "plan": plan.to_dict(),
                    "result": {
                        "run_id": run_id,
                        "status": "blocked",
                        "code": "empty_source",
                        "message": message,
                        "writes": 0,
                        "trashed_roots": [],
                        "trash_run": "",
                    },
                }

            run_id = self.store.create_sync_run(
                number, trigger, status="running", source_hash=plan.source_hash
            )
            self.store.update_sync_mapping(
                number,
                status="syncing",
                last_error="",
                last_check_at=_utc_now(),
                last_run_id=run_id,
            )
            try:
                result = apply_sync(
                    source,
                    target,
                    plan,
                    confirm_empty_source=confirm_empty_source,
                    retention_days=self.retention_days,
                )
            except SyncError as exc:
                self.store.finish_sync_run(
                    run_id,
                    "failed",
                    source_hash=plan.source_hash,
                    counts=plan.counts,
                    error=exc.message,
                )
                self.store.update_sync_mapping(
                    number,
                    status="error",
                    last_error=exc.message,
                    last_check_at=_utc_now(),
                    last_run_id=run_id,
                )
                raise
            except Exception as exc:  # noqa: BLE001
                message = str(exc)
                self.store.finish_sync_run(
                    run_id,
                    "failed",
                    source_hash=plan.source_hash,
                    counts=plan.counts,
                    error=message,
                )
                self.store.update_sync_mapping(
                    number,
                    status="error",
                    last_error=message,
                    last_check_at=_utc_now(),
                    last_run_id=run_id,
                )
                raise SyncError("sync_failed", message, status=400)

            finished = _utc_now()
            self.store.finish_sync_run(
                run_id,
                "succeeded",
                source_hash=plan.source_hash,
                counts=plan.counts,
                trashed=len(result.get("trashed_roots", [])),
            )
            updated = self.store.update_sync_mapping(
                number,
                status="idle",
                last_source_hash=plan.source_hash,
                last_sync_at=finished,
                last_check_at=finished,
                last_error="",
                last_run_id=run_id,
            )
            return {
                "mapping": updated,
                "plan": plan.to_dict(),
                "result": {
                    "run_id": run_id,
                    "status": "succeeded",
                    "writes": result["writes"],
                    "trashed_roots": result["trashed_roots"],
                    "trash_run": result["trash_run"],
                },
            }

    def notify(self, mapping_id: Any) -> Dict[str, Any]:
        return self.run(mapping_id, trigger="notify", confirm_empty_source=False)

    # ------------------------------------------------------------------ state
    def get_state(self, watcher: Optional["SyncWatcher"] = None) -> Dict[str, Any]:
        with self._lock:
            mappings = self.store.list_sync_mappings()
            runs = self.store.list_sync_runs(limit=80)
        watcher_obj = watcher if watcher is not None else self._watcher_ref
        return {
            "mappings": mappings,
            "runs": runs,
            "defaults": {
                "settle_seconds": DEFAULT_SETTLE_SECONDS,
                "enabled": True,
                "auto_sync": True,
                "retention_days": self.retention_days,
                "trash_dir": TRASH_DIR_NAME,
            },
            "watcher": {
                "running": bool(watcher_obj.running()) if watcher_obj is not None else False,
                "poll_seconds": watcher_obj.poll_seconds if watcher_obj is not None else None,
            },
        }


class SyncWatcher:
    """Polling watcher that auto-syncs after a stable, previously baselined change.

    Automatic sync deliberately requires a successful manual/notify sync before
    it can act for a mapping (``last_source_hash`` is non-empty).  A mapping
    never auto-cleans based only on a first observation.  After a change, the
    source manifest must stay identical for the mapping's ``settle_seconds``.
    """

    def __init__(
        self,
        service: SyncService,
        *,
        poll_seconds: float = DEFAULT_POLL_SECONDS,
        clock=time.monotonic,
        retry_seconds: float = RETRY_SECONDS,
    ):
        self.service = service
        self.store = service.store
        self.poll_seconds = max(0.2, float(poll_seconds))
        self.clock = clock
        self.retry_seconds = float(retry_seconds)
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._runtime: Dict[int, Dict[str, Any]] = {}
        self._runtime_lock = threading.Lock()
        service._watcher_ref = self

    def running(self) -> bool:
        return bool(self._thread is not None and self._thread.is_alive())

    def start(self) -> None:
        if self.running():
            return
        self._stop_event.clear()
        self._wake_event.clear()
        self._thread = threading.Thread(target=self._loop, name="javpurifier-sync-watcher", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop_event.set()
        self._wake_event.set()
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=timeout)
        self._thread = None

    def wake(self) -> None:
        self._wake_event.set()

    def _loop(self) -> None:
        # Establish statuses immediately, then wait for changes.
        try:
            self.poll_once()
        except Exception:  # pragma: no cover - defensive daemon boundary
            pass
        while not self._stop_event.is_set():
            self._wake_event.wait(self.poll_seconds)
            self._wake_event.clear()
            if self._stop_event.is_set():
                break
            try:
                self.poll_once()
            except Exception:  # pragma: no cover - keep the watcher alive
                continue

    def _signature(self, mapping: Dict[str, Any]) -> Tuple[str, str, int]:
        return (
            mapping["source_path"],
            mapping["target_path"],
            int(mapping["settle_seconds"]),
        )

    def poll_once(self, now: Optional[float] = None) -> Dict[str, str]:
        """One deterministic watcher tick; *now* can be injected by tests."""

        current = self.clock() if now is None else float(now)
        results: Dict[str, str] = {}
        mappings = self.store.list_sync_mappings()
        for mapping in mappings:
            mapping_id = int(mapping["id"])
            if not mapping["enabled"] or not mapping["auto_sync"]:
                continue
            try:
                manifest = build_source_manifest(mapping["source_path"])
                current_hash = _manifest_hash(manifest)
            except SyncError as exc:
                self.store.update_sync_mapping(
                    mapping_id, status="error", last_error=exc.message, last_check_at=_utc_now()
                )
                results[str(mapping_id)] = "error"
                continue
            target_root = normalize_path(mapping["target_path"])
            if not target_root.is_dir():
                self.store.update_sync_mapping(
                    mapping_id,
                    status="error",
                    last_error=f"目标目录不存在或不是文件夹: {target_root}",
                    last_check_at=_utc_now(),
                )
                results[str(mapping_id)] = "error"
                continue
            applied_hash = mapping["last_source_hash"]
            with self._runtime_lock:
                runtime = self._runtime.setdefault(
                    mapping_id,
                    {
                        "signature": None,
                        "applied_hash": None,
                        "last_seen": None,
                        "dirty_since": None,
                        "cooldown_until": 0.0,
                    },
                )
                signature = self._signature(mapping)
                if runtime["signature"] != signature or runtime["applied_hash"] != applied_hash:
                    runtime["signature"] = signature
                    runtime["applied_hash"] = applied_hash
                    runtime["last_seen"] = current_hash
                    runtime["dirty_since"] = current if applied_hash and current_hash != applied_hash else None
                    runtime["cooldown_until"] = 0.0
                else:
                    if current_hash != runtime["last_seen"]:
                        runtime["last_seen"] = current_hash
                        runtime["dirty_since"] = current
                    elif current_hash == applied_hash:
                        runtime["dirty_since"] = None

                if not applied_hash:
                    self.store.update_sync_mapping(
                        mapping_id,
                        status="baseline_required",
                        last_check_at=_utc_now(),
                    )
                    results[str(mapping_id)] = "baseline_required"
                    continue
                if runtime["dirty_since"] is None:
                    self.store.update_sync_mapping(
                        mapping_id, status="idle", last_check_at=_utc_now()
                    )
                    results[str(mapping_id)] = "idle"
                    continue
                settle = int(mapping["settle_seconds"])
                if current - runtime["dirty_since"] < settle or current < runtime["cooldown_until"]:
                    self.store.update_sync_mapping(
                        mapping_id, status="pending", last_check_at=_utc_now()
                    )
                    results[str(mapping_id)] = "pending"
                    continue
                self.store.update_sync_mapping(
                    mapping_id, status="syncing", last_check_at=_utc_now()
                )

            try:
                outcome = self.service.run(mapping_id, trigger="auto", confirm_empty_source=False)
            except SyncError as exc:
                with self._runtime_lock:
                    runtime["cooldown_until"] = current + self.retry_seconds
                    if exc.code == "empty_source":
                        runtime["dirty_since"] = None
                results[str(mapping_id)] = "blocked" if exc.code == "empty_source" else "error"
                continue
            if outcome.get("result", {}).get("status") == "blocked":
                with self._runtime_lock:
                    runtime["dirty_since"] = None
                results[str(mapping_id)] = "blocked"
                continue
            new_hash = outcome["plan"]["source_hash"]
            with self._runtime_lock:
                runtime["last_seen"] = new_hash
                runtime["applied_hash"] = new_hash
                runtime["dirty_since"] = None
                runtime["cooldown_until"] = 0.0
            results[str(mapping_id)] = "synced"
        return results
