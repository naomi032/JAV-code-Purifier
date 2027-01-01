"""Filesystem operations: safe rename, apply a plan, undo a batch.

All mutations go through :func:`_move_no_overwrite`, which refuses to overwrite
an existing target and handles case-only renames on case-insensitive
filesystems (Windows / default macOS) via a temporary intermediate name.
"""

from __future__ import annotations

import errno
import os
import uuid
from pathlib import Path, PurePosixPath
from typing import Any, Dict, Iterable, List, Optional, Sequence

from .core.models import CustomRule, Options, Row
from .core.planner import build_plan
from .storage.store import Store, utc_now


class OperationError(Exception):
    """A user-presentable operation failure (HTTP 4xx / CLI error)."""

    def __init__(self, code: str, message: str, extra: Optional[Dict[str, Any]] = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.extra = extra or {}


def _safe_join(folder: Path, rel: str) -> Path:
    if not isinstance(rel, str) or not rel or "\\" in rel or "\x00" in rel:
        raise OperationError("bad_path", f"非法路径: {rel!r}")
    pure = PurePosixPath(rel)
    if pure.is_absolute() or any(part in ("", ".", "..") for part in pure.parts):
        raise OperationError("bad_path", f"非法路径: {rel!r}")
    return folder.joinpath(*pure.parts)


def _error_code(exc: BaseException) -> str:
    if isinstance(exc, FileNotFoundError):
        return "missing"
    if isinstance(exc, FileExistsError):
        return "exists"
    if isinstance(exc, PermissionError):
        return "permission"
    if isinstance(exc, OperationError):
        return exc.code
    return "error"


def _move_no_overwrite(src: Path, dst: Path) -> None:
    """Rename *src* to *dst* without overwriting an existing target."""

    src = Path(src)
    dst = Path(dst)
    if src == dst:
        return
    if not os.path.lexists(src):
        raise FileNotFoundError(errno.ENOENT, "源文件不存在", str(src))
    if src.parent != dst.parent:
        raise OperationError("bad_path", "只允许在同一目录内重命名")

    case_only = src.name != dst.name and src.name.casefold() == dst.name.casefold()

    if case_only:
        # Case-insensitive filesystems treat the old and new name as the same
        # entry; hop through a unique temporary name to force the spelling.
        temp = src.with_name(".purifier-tmp-" + uuid.uuid4().hex)
        os.rename(src, temp)
        try:
            if os.path.lexists(dst):
                try:
                    same = os.path.samefile(temp, dst)
                except OSError:
                    same = False
                if not same:
                    raise FileExistsError(errno.EEXIST, "目标名称已存在", str(dst))
            os.rename(temp, dst)
        except BaseException:
            try:
                if os.path.lexists(temp):
                    os.rename(temp, src)
            except OSError:  # pragma: no cover - best effort rollback
                pass
            raise
        return

    if os.path.lexists(dst):
        raise FileExistsError(errno.EEXIST, "目标名称已存在", str(dst))

    if os.name != "nt" and src.is_file() and not src.is_symlink():
        # On POSIX, hard-linking to the target is an atomic no-overwrite move
        # for files. Fall back to rename on filesystems without hard links.
        try:
            os.link(src, dst)
        except FileExistsError:
            raise
        except OSError as exc:
            if exc.errno not in (
                errno.EPERM,
                errno.EOPNOTSUPP,
                getattr(errno, "ENOTSUP", errno.EOPNOTSUPP),
                errno.EACCES,
                errno.EXDEV,
                errno.EMLINK,
            ):
                raise
        else:
            try:
                os.unlink(src)
            except BaseException:
                try:
                    os.unlink(dst)
                except OSError:  # pragma: no cover
                    pass
                raise
            return

    os.rename(src, dst)


def _same_entry(first: Path, second: Path) -> bool:
    try:
        return os.path.samefile(first, second)
    except OSError:
        return False


def apply_plan(
    folder: str,
    scope: str,
    recursive: bool,
    options: Options,
    rules: Iterable[CustomRule],
    included_ids: Iterable[str],
    overrides: Optional[Dict[str, str]],
    store: Store,
) -> Dict[str, Any]:
    """Recompute the plan from disk and apply the included, still-safe rows.

    The client is never trusted: the plan is rebuilt from the current state of
    the folder, so stale previews cannot cause wrong renames.
    """

    plan = build_plan(folder, scope, recursive, options, rules, overrides or {})
    included = [str(value) for value in included_ids]
    included_set = set(included)
    root = Path(plan.folder)

    applied: List[Dict[str, Any]] = []
    failed: List[Dict[str, Any]] = []
    skipped: List[Dict[str, Any]] = []
    batch_entries: List[Dict[str, Any]] = []
    seen: set = set()

    for row in plan.rows:
        if row.id not in included_set:
            continue
        seen.add(row.id)
        if row.status == "unchanged":
            skipped.append({"id": row.id, "name": row.name, "code": "unchanged", "reason": "名称未变化"})
            continue
        if row.status != "ok":
            skipped.append(
                {
                    "id": row.id,
                    "name": row.name,
                    "code": row.status,
                    "reason": row.reason or row.status,
                    "detail": row.reason,
                }
            )
            continue
        try:
            source = _safe_join(root, row.id)
            target = source.with_name(row.target)
            if row.kind == "file" and not source.is_file():
                raise FileNotFoundError(errno.ENOENT, "源文件不存在", str(source))
            if row.kind == "folder" and not source.is_dir():
                raise FileNotFoundError(errno.ENOENT, "源文件夹不存在", str(source))
            _move_no_overwrite(source, target)
        except Exception as exc:  # noqa: BLE001 - every row failure is reported
            failed.append(
                {
                    "id": row.id,
                    "name": row.name,
                    "target": row.target,
                    "code": _error_code(exc),
                    "error": str(exc),
                }
            )
            continue

        target_rel = f"{row.parent}/{row.target}" if row.parent else row.target
        applied.append({"id": row.id, "source": row.name, "target": row.target})
        batch_entries.append(
            {
                "source_rel": row.id,
                "target_rel": target_rel,
                "size": row.size,
                "mtime": row.mtime,
            }
        )

    for missing_id in included:
        if missing_id not in seen:
            skipped.append({"id": missing_id, "name": missing_id, "code": "not_found", "reason": "项目已不存在，请刷新预览"})

    batch_id: Optional[int] = None
    if batch_entries:
        batch_id = store.create_batch(
            plan.folder,
            plan.scope,
            plan.recursive,
            batch_entries,
            failed=len(failed),
        )

    return {
        "batch_id": batch_id,
        "renamed": len(applied),
        "applied": applied,
        "failed": failed,
        "skipped": skipped,
    }


def undo_batch(
    store: Store,
    batch_id: Optional[int] = None,
    entry_ids: Optional[Sequence[int]] = None,
) -> Dict[str, Any]:
    """Undo the latest applied batch, or selected entries within it.

    When *entry_ids* is omitted the whole still-applied part of the batch is
    reverted.  Supplying entry ids reverts only those rows, which makes a
    single mistaken rename recoverable without giving up the safe LIFO rule
    between batches.  Original names are still never overwritten.
    """

    if batch_id is None:
        batch = store.latest_pending_batch()
        if batch is None:
            raise OperationError("no_batch", "没有可撤销的重命名记录")
    else:
        batch = store.get_batch(int(batch_id))
        if batch is None:
            raise OperationError("not_found", "找不到该历史批次")
        if not batch.undoable or batch.status == "archived":
            raise OperationError("not_undoable", "旧版导入的历史仅供存档，无法撤销")
        if batch.status not in ("applied", "partially_undone"):
            raise OperationError("already_undone", "该批次已经撤销")

    if not batch.undoable or batch.status == "archived":
        raise OperationError("not_undoable", "旧版导入的历史仅供存档，无法撤销")
    if batch.status not in ("applied", "partially_undone"):
        raise OperationError("already_undone", "该批次已经撤销")

    blocking = store.newer_pending_batch(batch.id)
    if blocking is not None:
        raise OperationError(
            "not_latest",
            f"请先撤销更新的批次 #{blocking.id}",
            {"blocking_batch_id": blocking.id},
        )

    folder = Path(batch.folder)
    undone: List[Dict[str, Any]] = []
    failed: List[Dict[str, Any]] = []
    pending_before = [entry for entry in batch.entries if entry["state"] == "applied"]

    selected_ids: Optional[set] = None
    if entry_ids is not None:
        try:
            selected_ids = {int(value) for value in entry_ids}
        except (TypeError, ValueError):
            raise OperationError("bad_request", "entry_ids 必须是条目编号数组")
        if not selected_ids:
            raise OperationError("bad_request", "请选择要撤销的条目")

    candidates = [
        entry
        for entry in pending_before
        if selected_ids is None or entry["id"] in selected_ids
    ]
    if not candidates:
        raise OperationError("no_entries", "没有可撤销的已应用条目")

    for entry in reversed(candidates):
        try:
            current = _safe_join(folder, entry["target_rel"])
            original = _safe_join(folder, entry["source_rel"])
            if not os.path.lexists(current):
                raise FileNotFoundError(errno.ENOENT, "重命名后的文件不存在", str(current))
            if os.path.lexists(original) and not _same_entry(original, current):
                raise FileExistsError(errno.EEXIST, "原文件名已被占用", str(original))
            _move_no_overwrite(current, original)
        except Exception as exc:  # noqa: BLE001
            message = str(exc)
            store.set_entry_state(entry["id"], "applied", message)
            failed.append(
                {
                    "id": entry["id"],
                    "source": entry["source_rel"],
                    "target": entry["target_rel"],
                    "code": _error_code(exc),
                    "error": message,
                }
            )
            continue

        store.set_entry_state(entry["id"], "reverted", "")
        undone.append(
            {
                "id": entry["id"],
                "source": entry["source_rel"],
                "target": entry["target_rel"],
            }
        )

    refreshed = store.get_batch(batch.id)
    remaining = [entry for entry in (refreshed.entries if refreshed else []) if entry["state"] == "applied"]
    if not remaining:
        status = "undone"
        store.set_batch_status(batch.id, "undone", utc_now())
    elif len(remaining) < len(pending_before):
        status = "partially_undone"
        store.set_batch_status(batch.id, "partially_undone", utc_now())
    else:
        status = batch.status

    return {
        "batch_id": batch.id,
        "status": status,
        "undone": undone,
        "failed": failed,
        "undone_count": len(undone),
        "failed_count": len(failed),
        "entry_ids": [entry["id"] for entry in candidates],
    }
