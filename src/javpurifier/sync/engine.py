"""One-way source → .strm mirror planning and execution.

The source directory is never modified.  Every regular source file is
mirrored to the target; recognized video files are represented by a ``.strm``
file containing the latest absolute source path.  Target files that are no
longer present in the source are moved into a retention-controlled trash
directory inside the target root, never permanently deleted during sync.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from ..core.rules import PRIMARY_EXTENSIONS
from ..paths import normalize_path

TRASH_DIR_NAME = ".purifier-sync-trash"
TRASH_RETENTION_DAYS = 30
MAX_SYNC_ENTRIES = 100_000
VIDEO_EXTENSIONS = frozenset(PRIMARY_EXTENSIONS)
_CASE_INSENSITIVE_PATHS = os.name == "nt"


class SyncError(Exception):
    """A user-presentable sync error (also mapped to HTTP responses)."""

    def __init__(
        self,
        code: str,
        message: str,
        status: int = 400,
        extra: Optional[Dict[str, Any]] = None,
    ):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.extra = extra or {}


IGNORED_NAMES = frozenset(
    {
        ".DS_Store",
        "Thumbs.db",
        "thumbs.db",
        "desktop.ini",
        "@eaDir",
        "#recycle",
        "$RECYCLE.BIN",
        "System Volume Information",
        "lost+found",
    }
)
IGNORED_SUFFIXES = frozenset(
    {
        ".tmp",
        ".temp",
        ".part",
        ".partial",
        ".crdownload",
        ".download",
        ".filepart",
        ".aria2",
        ".downloading",
        ".lock",
    }
)
_IGNORED_NAMES_CASEFOLD = frozenset(item.casefold() for item in IGNORED_NAMES)


def is_ignored_name(name: str) -> bool:
    """Names that are system files, hidden metadata or in-progress writes."""

    if not name or name.startswith("."):
        return True
    if name in IGNORED_NAMES:
        return True
    lowered = name.lower()
    if lowered in _IGNORED_NAMES_CASEFOLD:
        return True
    if lowered.endswith(tuple(IGNORED_SUFFIXES)):
        return True
    if name.endswith("~"):
        return True
    return False


@dataclass(frozen=True)
class FileMeta:
    rel: str
    size: int
    mtime_ns: int


@dataclass(frozen=True)
class TreeSnapshot:
    dirs: Tuple[str, ...]
    files: Tuple[FileMeta, ...]
    links: Tuple[str, ...] = ()

    def file_count(self) -> int:
        return len(self.files)

    def has_entries(self) -> bool:
        return bool(self.dirs or self.files or self.links)


@dataclass(frozen=True)
class ExpectedFile:
    target_rel: str
    source_rel: str
    mode: str  # "strm" | "copy"


@dataclass(frozen=True)
class PlannedWrite:
    target_rel: str
    source_rel: str
    mode: str
    action: str  # "create" | "update"


@dataclass(frozen=True)
class SyncPlan:
    source_path: str
    target_path: str
    mapping_id: Optional[int]
    source_hash: str
    writes: Tuple[PlannedWrite, ...]
    dirs_to_create: Tuple[str, ...]
    conflict_roots: Tuple[str, ...]
    cleanup_roots: Tuple[str, ...]
    counts: Dict[str, int]
    empty_source_blocked: bool
    source_empty: bool
    generated_at: str

    @property
    def has_changes(self) -> bool:
        return self.counts.get("total_changes", 0) > 0 or self.empty_source_blocked

    def to_dict(self, sample_limit: int = 80) -> Dict[str, Any]:
        writes = [
            {
                "action": item.action,
                "kind": item.mode,
                "target": item.target_rel,
                "source": item.source_rel,
            }
            for item in self.writes[:sample_limit]
        ]
        removals = [
            {"path": path, "reason": "conflict", "kind": "pre_write_blocker"}
            for path in self.conflict_roots[:sample_limit]
        ]
        remaining = max(0, sample_limit - len(removals))
        removals.extend(
            {"path": path, "reason": "extra", "kind": "target_extra"}
            for path in self.cleanup_roots[:remaining]
        )
        return {
            "mapping_id": self.mapping_id,
            "source": self.source_path,
            "target": self.target_path,
            "source_hash": self.source_hash,
            "source_empty": self.source_empty,
            "empty_source_blocked": self.empty_source_blocked,
            "blocked": self.empty_source_blocked,
            "counts": dict(self.counts),
            "writes": writes,
            "removals": removals,
            "writes_truncated": len(self.writes) > len(writes),
            "removals_truncated": (len(self.conflict_roots) + len(self.cleanup_roots)) > len(removals),
            "generated_at": self.generated_at,
        }


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _key(rel: str) -> str:
    return rel.casefold() if _CASE_INSENSITIVE_PATHS else rel


def _join_rel(parent: str, name: str) -> str:
    return f"{parent}/{name}" if parent else name


def _is_link_entry(entry: os.DirEntry) -> bool:
    try:
        if entry.is_symlink():
            return True
    except OSError:
        return True
    is_junction = getattr(entry, "is_junction", None)
    if callable(is_junction):
        try:
            if is_junction():
                return True
        except OSError:
            return True
    return False


def _scan_tree(root: Path, *, include_links: bool = False) -> TreeSnapshot:
    dirs: List[str] = []
    files: List[FileMeta] = []
    links: List[str] = []
    count = 0

    def visit(directory: Path, rel_dir: str) -> None:
        nonlocal count
        try:
            entries = sorted(os.scandir(directory), key=lambda item: item.name.casefold())
        except OSError:
            raise
        for entry in entries:
            if is_ignored_name(entry.name):
                continue
            rel = _join_rel(rel_dir, entry.name)
            try:
                if _is_link_entry(entry):
                    if include_links:
                        links.append(rel)
                    continue
                if entry.is_dir(follow_symlinks=False):
                    count += 1
                    if count > MAX_SYNC_ENTRIES:
                        raise SyncError("too_many_entries", "目录条目超过同步上限（100000）")
                    dirs.append(rel)
                    visit(Path(entry.path), rel)
                elif entry.is_file(follow_symlinks=False):
                    stat_result = entry.stat(follow_symlinks=False)
                    count += 1
                    if count > MAX_SYNC_ENTRIES:
                        raise SyncError("too_many_entries", "目录条目超过同步上限（100000）")
                    files.append(FileMeta(rel=rel, size=int(stat_result.st_size), mtime_ns=int(stat_result.st_mtime_ns)))
            except OSError:
                raise

    visit(root, "")
    dirs.sort()
    files.sort(key=lambda item: item.rel)
    links.sort()
    return TreeSnapshot(dirs=tuple(dirs), files=tuple(files), links=tuple(links))


def _manifest_hash(snapshot: TreeSnapshot) -> str:
    digest = hashlib.sha256()
    digest.update(b"purifier-sync-v1\0")
    for directory in snapshot.dirs:
        digest.update(b"D\0")
        digest.update(directory.encode("utf-8", "surrogatepass"))
        digest.update(b"\0")
    for item in snapshot.files:
        digest.update(b"F\0")
        digest.update(item.rel.encode("utf-8", "surrogatepass"))
        digest.update(f"\0{item.size}\0{item.mtime_ns}\0".encode("ascii"))
    return digest.hexdigest()


def build_source_manifest(root: Any) -> TreeSnapshot:
    """Read-only source manifest used by planning and the watcher."""

    source = normalize_path(root)
    if not source.exists():
        raise SyncError("source_missing", f"源目录不存在: {source}", status=404)
    if not source.is_dir():
        raise SyncError("not_a_directory", f"源路径不是文件夹: {source}")
    return _scan_tree(source)


def source_manifest_hash(root: Any) -> str:
    return _manifest_hash(build_source_manifest(root))


def _safe_rel_path(rel: str) -> PurePosixPath:
    if not isinstance(rel, str) or not rel or "\\" in rel or "\x00" in rel:
        raise SyncError("bad_path", f"非法同步路径: {rel!r}")
    pure = PurePosixPath(rel)
    if pure.is_absolute() or any(part in ("", ".", "..") for part in pure.parts):
        raise SyncError("bad_path", f"非法同步路径: {rel!r}")
    return pure


def _target_abs(target_root: Path, rel: str) -> Path:
    pure = _safe_rel_path(rel)
    return target_root.joinpath(*pure.parts)


def _ancestors(rel: str) -> Iterable[str]:
    pure = PurePosixPath(rel)
    parents = pure.parents
    for parent in reversed(parents):
        if str(parent) not in ("", "."):
            yield parent.as_posix()


def _under_any(path: str, roots: Sequence[str]) -> bool:
    path_key = _key(path)
    for root in roots:
        root_key = _key(root)
        if path_key == root_key or path_key.startswith(root_key + "/"):
            return True
    return False


def _topmost(paths: Iterable[str]) -> Tuple[str, ...]:
    selected: List[str] = []
    selected_keys: List[str] = []
    for path in sorted(set(paths), key=lambda item: (item.count("/"), _key(item), item)):
        path_key = _key(path)
        if any(path_key == root_key or path_key.startswith(root_key + "/") for root_key in selected_keys):
            continue
        selected.append(path)
        selected_keys.append(path_key)
    return tuple(selected)


def _expected_files(source_root: Path, manifest: TreeSnapshot) -> Tuple[Set[str], Dict[str, ExpectedFile]]:
    expected_dirs = set(manifest.dirs)
    expected_dir_keys = {_key(directory) for directory in expected_dirs}
    expected: Dict[str, ExpectedFile] = {}
    expected_keys: Set[str] = set()
    for item in manifest.files:
        pure = PurePosixPath(item.rel)
        mode = "copy"
        target_rel = item.rel
        if pure.suffix.lower() in VIDEO_EXTENSIONS:
            mode = "strm"
            target_rel = str(pure.with_suffix(".strm"))
        target_key = _key(target_rel)
        if target_key in expected_keys:
            raise SyncError(
                "target_collision",
                f"多个源文件映射到同一目标文件: {target_rel}",
                extra={
                    "target": target_rel,
                    "source": item.rel,
                    "other": next(entry.source_rel for key, entry in expected.items() if _key(key) == target_key),
                },
            )
        if target_key in expected_dir_keys:
            raise SyncError(
                "target_collision",
                f"目标文件与目标文件夹冲突: {target_rel}",
                extra={"target": target_rel, "source": item.rel},
            )
        expected[target_rel] = ExpectedFile(
            target_rel=target_rel,
            source_rel=item.rel,
            mode=mode,
        )
        expected_keys.add(target_key)
    return expected_dirs, expected


def _expected_target_bytes(source_abs: Path, mode: str) -> Optional[bytes]:
    if mode == "strm":
        return (str(source_abs) + "\n").encode("utf-8")
    return None


def plan_sync(source: Any, target: Any, mapping_id: Optional[int] = None) -> SyncPlan:
    """Build a read-only mirror plan.  Target directories are never mutated."""

    source_root = normalize_path(source)
    target_root = normalize_path(target)
    manifest = build_source_manifest(source_root)
    if not target_root.exists():
        raise SyncError("target_missing", f"目标目录不存在: {target_root}", status=404)
    if not target_root.is_dir():
        raise SyncError("not_a_directory", f"目标路径不是文件夹: {target_root}")
    target_snapshot = _scan_tree(target_root, include_links=True)
    expected_dirs, expected_files = _expected_files(source_root, manifest)
    source_files = {item.rel: item for item in manifest.files}
    expected_dir_keys = {_key(directory): directory for directory in expected_dirs}
    expected_file_keys = {_key(path): path for path in expected_files}
    target_dir_keys = {_key(path) for path in target_snapshot.dirs}
    target_files_by_key = {_key(item.rel): item for item in target_snapshot.files}

    conflict_candidates: List[str] = []
    for path in target_snapshot.files:
        if _key(path.rel) in expected_dir_keys:
            conflict_candidates.append(path.rel)
    for path in target_snapshot.dirs:
        if _key(path) in expected_file_keys:
            conflict_candidates.append(path)
    for path in target_snapshot.links:
        if _key(path) in expected_dir_keys or _key(path) in expected_file_keys:
            conflict_candidates.append(path)
    conflict_roots = _topmost(conflict_candidates)

    candidate_dirs = [
        path
        for path in target_snapshot.dirs
        if _key(path) not in expected_dir_keys and not _under_any(path, conflict_roots)
    ]
    cleanup_dirs = list(_topmost(candidate_dirs))
    cleanup_files: List[str] = []
    for path in target_snapshot.files:
        if (
            _key(path.rel) in expected_file_keys
            or _key(path.rel) in expected_dir_keys
            or _under_any(path.rel, conflict_roots)
        ):
            continue
        if not _under_any(path.rel, cleanup_dirs):
            cleanup_files.append(path.rel)
    for path in target_snapshot.links:
        if _key(path) in expected_file_keys or _key(path) in expected_dir_keys or _under_any(path, conflict_roots):
            continue
        if not _under_any(path, cleanup_dirs):
            cleanup_files.append(path)
    cleanup_roots = tuple(cleanup_dirs) + tuple(sorted(set(cleanup_files)))

    dirs_to_create = tuple(
        sorted(directory for directory in expected_dirs if _key(directory) not in target_dir_keys)
    )
    writes: List[PlannedWrite] = []
    unchanged = 0
    for target_rel, expected in sorted(expected_files.items()):
        source_abs = _target_abs(source_root, expected.source_rel)
        target_abs = _target_abs(target_root, target_rel)
        existing = target_files_by_key.get(_key(target_rel))
        action = "create"
        if existing is not None:
            action = "update"
            if expected.mode == "strm":
                expected_bytes = _expected_target_bytes(source_abs, "strm")
                try:
                    if expected_bytes == target_abs.read_bytes():
                        unchanged += 1
                        continue
                except OSError:
                    raise SyncError("target_unreadable", f"无法读取目标文件: {target_abs}")
            else:
                # Quick check like rsync: never read large metadata files from
                # CloudDrive / NAS just to preview. copy2 preserves mtimes, so
                # our own writes compare equal on the next plan; pre-existing
                # mirrors created later usually have a newer target mtime.
                source_meta = source_files[expected.source_rel]
                if existing.size == source_meta.size and existing.mtime_ns >= source_meta.mtime_ns:
                    unchanged += 1
                    continue
        writes.append(
            PlannedWrite(
                target_rel=target_rel,
                source_rel=expected.source_rel,
                mode=expected.mode,
                action=action,
            )
        )

    source_empty = not manifest.files
    empty_source_blocked = source_empty and target_snapshot.has_entries()
    removed_files = 0
    removed_dirs = 0
    for path in (*conflict_roots, *cleanup_roots):
        prefix = path + "/"
        removed_files += sum(1 for item in target_snapshot.files if item.rel == path or item.rel.startswith(prefix))
        removed_files += sum(1 for item in target_snapshot.links if item == path or item.startswith(prefix))
        removed_dirs += sum(1 for item in target_snapshot.dirs if item == path or item.startswith(prefix))
    create_copy = sum(1 for item in writes if item.action == "create" and item.mode == "copy")
    update_copy = sum(1 for item in writes if item.action == "update" and item.mode == "copy")
    create_strm = sum(1 for item in writes if item.action == "create" and item.mode == "strm")
    update_strm = sum(1 for item in writes if item.action == "update" and item.mode == "strm")
    counts = {
        "source_dirs": len(manifest.dirs),
        "source_files": len(manifest.files),
        "target_dirs": len(target_snapshot.dirs),
        "target_files": len(target_snapshot.files),
        "dirs_create": len(dirs_to_create),
        "copy_create": create_copy,
        "copy_update": update_copy,
        "strm_create": create_strm,
        "strm_update": update_strm,
        "files_unchanged": unchanged,
        "conflict_roots": len(conflict_roots),
        "cleanup_roots": len(cleanup_roots),
        "removed_files": removed_files,
        "removed_dirs": removed_dirs,
        "total_changes": len(dirs_to_create) + len(writes) + len(conflict_roots) + len(cleanup_roots),
    }
    return SyncPlan(
        source_path=str(source_root),
        target_path=str(target_root),
        mapping_id=mapping_id,
        source_hash=_manifest_hash(manifest),
        writes=tuple(writes),
        dirs_to_create=dirs_to_create,
        conflict_roots=conflict_roots,
        cleanup_roots=cleanup_roots,
        counts=counts,
        empty_source_blocked=empty_source_blocked,
        source_empty=source_empty,
        generated_at=_utc_now(),
    )


def _new_run_id() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:10]


def _ensure_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def _move_to_trash(target_root: Path, trash_run_root: Path, rel: str) -> bool:
    source = _target_abs(target_root, rel)
    if not os.path.lexists(source):
        return False
    destination = trash_run_root.joinpath("trash", *_safe_rel_path(rel).parts)
    destination.parent.mkdir(parents=True, exist_ok=True)
    os.replace(source, destination)
    return True


def _prune_old_trash(trash_root: Path, retention_days: int, keep_name: Optional[str]) -> int:
    if not trash_root.is_dir():
        return 0
    cutoff = datetime.now(timezone.utc).timestamp() - retention_days * 86400
    removed = 0
    try:
        entries = list(os.scandir(trash_root))
    except OSError:
        return 0
    for entry in entries:
        if entry.name == keep_name or not entry.name[0].isdigit():
            continue
        try:
            if not entry.is_dir(follow_symlinks=False):
                continue
            if entry.stat(follow_symlinks=False).st_mtime >= cutoff:
                continue
            shutil.rmtree(entry.path)
            removed += 1
        except OSError:
            continue
    return removed


def apply_sync(
    source: Any,
    target: Any,
    plan: SyncPlan,
    *,
    confirm_empty_source: bool = False,
    retention_days: int = TRASH_RETENTION_DAYS,
) -> Dict[str, Any]:
    """Apply a previously computed plan after rechecking the source hash."""

    if plan.empty_source_blocked and not confirm_empty_source:
        raise SyncError(
            "empty_source",
            "源目录没有任何文件，但目标目录仍有内容；为防挂载异常误删，自动同步已跳过。确认源目录确实为空后可手动强制执行。",
            status=409,
            extra={"plan": plan.to_dict()},
        )
    source_root = normalize_path(source)
    target_root = normalize_path(target)
    current = build_source_manifest(source_root)
    if _manifest_hash(current) != plan.source_hash:
        raise SyncError(
            "source_changed",
            "源目录在生成计划后发生了变化，请重新预览 / 同步。",
            status=409,
        )
    if not target_root.is_dir():
        raise SyncError("target_missing", f"目标目录不存在: {target_root}", status=404)

    trash_root = target_root / TRASH_DIR_NAME
    run_id = _new_run_id()
    run_trash_root = trash_root / run_id
    staging = run_trash_root / "_staging"
    trash_touched = False
    trashed: List[Dict[str, str]] = []
    write_count = 0

    def ensure_trash() -> None:
        nonlocal trash_touched
        _ensure_dir(staging)
        trash_touched = True

    try:
        for rel in plan.conflict_roots:
            ensure_trash()
            if _move_to_trash(target_root, run_trash_root, rel):
                trashed.append({"path": rel, "reason": "conflict"})

        for rel in sorted(plan.dirs_to_create, key=lambda item: (item.count("/"), item)):
            _ensure_dir(_target_abs(target_root, rel))

        for index, action in enumerate(plan.writes):
            ensure_trash()
            source_abs = _target_abs(source_root, action.source_rel)
            target_abs = _target_abs(target_root, action.target_rel)
            _ensure_dir(target_abs.parent)
            stage_path = staging / f"file-{index}"
            if action.mode == "copy":
                try:
                    shutil.copy2(source_abs, stage_path)
                except OSError as exc:
                    raise SyncError("copy_failed", f"复制文件失败: {action.source_rel}: {exc}")
            else:
                content = _expected_target_bytes(source_abs, "strm")
                if content is None:
                    raise SyncError("sync_failed", "无法生成 .strm 内容")
                try:
                    stage_path.write_bytes(content)
                except OSError as exc:
                    raise SyncError("write_failed", f"写入 .strm 失败: {action.target_rel}: {exc}")
            try:
                os.replace(stage_path, target_abs)
            except OSError as exc:
                raise SyncError("write_failed", f"替换目标文件失败: {action.target_rel}: {exc}")
            write_count += 1

        for rel in plan.cleanup_roots:
            ensure_trash()
            try:
                if _move_to_trash(target_root, run_trash_root, rel):
                    trashed.append({"path": rel, "reason": "extra"})
            except OSError as exc:
                raise SyncError("cleanup_failed", f"清理目标旧内容失败: {rel}: {exc}")
    finally:
        if trash_touched:
            _prune_old_trash(trash_root, retention_days, run_id)
            try:
                # Leave the trash run folder for manual recovery, but remove an
                # empty staging directory so the trash layout stays readable.
                if staging.is_dir() and not any(staging.iterdir()):
                    staging.rmdir()
            except OSError:
                pass

    if trash_touched and not any(run_trash_root.glob("trash/**/*")) and not any(run_trash_root.joinpath("trash").glob("*")):
        # Nothing was actually moved and all staged files were replaced; do
        # not leave an empty run folder behind.
        try:
            if run_trash_root.exists():
                shutil.rmtree(run_trash_root)
        except OSError:
            pass

    return {
        "counts": dict(plan.counts),
        "writes": write_count,
        "trashed_roots": trashed,
        "trash_run": run_id if trash_touched and run_trash_root.exists() else "",
    }
