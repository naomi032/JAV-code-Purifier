"""Filesystem scanning for candidate files / folders (read-only)."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import List, Union

from ..paths import call_with_volume_retry, normalize_path
from .models import Entry, ScanResult, Scope

MAX_ITEMS = 5000

# Incomplete downloads and tool artefacts should never be renamed by the app.
SKIP_FILE_EXTENSIONS = frozenset(
    {".tmp", ".crdownload", ".part", ".download", ".!qb", ".aria2", ".bak", ".lock"}
)
SYSTEM_NAMES = frozenset(
    {"thumbs.db", "desktop.ini", "$recycle.bin", "system volume information", "lost+found"}
)
_FILE_ATTRIBUTE_HIDDEN = 0x2
_FILE_ATTRIBUTE_SYSTEM = 0x4
_NATURAL_PART_RE = re.compile(r"(\d+)")


def natural_key(value: str) -> List[object]:
    """Case-insensitive natural sort key (``a2`` sorts before ``a10``)."""

    return [int(part) if part.isdigit() else part.casefold() for part in _NATURAL_PART_RE.split(value)]


def _is_hidden(name: str) -> bool:
    return name.startswith(".")


def _is_system(name: str) -> bool:
    return name.casefold() in SYSTEM_NAMES


def _has_hidden_or_system_attribute(stat_result: os.stat_result) -> bool:
    """True for Windows entries marked hidden/system (0 elsewhere)."""

    attributes = getattr(stat_result, "st_file_attributes", 0)
    return bool(attributes & (_FILE_ATTRIBUTE_HIDDEN | _FILE_ATTRIBUTE_SYSTEM))


def scan_folder(
    folder: Union[str, os.PathLike],
    scope: Union[Scope, str] = Scope.FILES,
    recursive: bool = False,
    limit: int = MAX_ITEMS,
) -> ScanResult:
    """List candidate entries directly inside *folder*.

    * Only regular files / real directories are listed (symlinks are skipped).
    * Hidden entries, system files and incomplete downloads are ignored.
    * Folder scope is always non-recursive; renaming nested folders in one pass
      is intentionally not attempted for safety.
    """

    root = normalize_path(folder)
    if not root.exists():
        raise FileNotFoundError(f"文件夹不存在: {root}")
    if not root.is_dir():
        raise NotADirectoryError(f"不是文件夹: {root}")
    scope = Scope.parse(scope)

    # Cloud-drive mounts can return a transient WinError 1005 on the very
    # first directory open. Probe (and retry) once before the real scan so the
    # user's configured default folder works without manual warm-up.
    def _probe() -> None:
        with os.scandir(root) as iterator:
            next(iterator, None)

    call_with_volume_retry(_probe)

    entries: List[Entry] = []
    truncated = False
    skipped = 0

    if scope is Scope.FOLDERS:
        recursive = False
        try:
            with os.scandir(root) as iterator:
                for item in iterator:
                    name = item.name
                    if _is_hidden(name) or _is_system(name):
                        skipped += 1
                        continue
                    try:
                        if not item.is_dir(follow_symlinks=False):
                            continue
                        if _has_hidden_or_system_attribute(item.stat(follow_symlinks=False)):
                            skipped += 1
                            continue
                        entries.append(
                            Entry(id=name, name=name, parent="", kind="folder", ext="")
                        )
                    except OSError:
                        skipped += 1
        except PermissionError:
            raise
    elif recursive:
        for dirpath, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
            # Prune hidden/system symlinked directories in place.
            kept = []
            for dirname in dirnames:
                if _is_hidden(dirname) or _is_system(dirname):
                    continue
                full = os.path.join(dirpath, dirname)
                try:
                    if os.path.islink(full) or _has_hidden_or_system_attribute(os.stat(full, follow_symlinks=False)):
                        continue
                except OSError:
                    continue
                kept.append(dirname)
            kept.sort(key=natural_key)
            dirnames[:] = kept

            rel_dir = os.path.relpath(dirpath, root)
            if rel_dir == ".":
                rel_dir = ""
            else:
                rel_dir = rel_dir.replace(os.sep, "/")
            for filename in filenames:
                if _is_hidden(filename) or _is_system(filename):
                    skipped += 1
                    continue
                full = os.path.join(dirpath, filename)
                try:
                    if os.path.islink(full) or not os.path.isfile(full):
                        continue
                    stat_result = os.stat(full)
                except OSError:
                    skipped += 1
                    continue
                if _has_hidden_or_system_attribute(stat_result):
                    skipped += 1
                    continue
                ext = os.path.splitext(filename)[1]
                if ext.lower() in SKIP_FILE_EXTENSIONS:
                    skipped += 1
                    continue
                rel = f"{rel_dir}/{filename}" if rel_dir else filename
                entries.append(
                    Entry(
                        id=rel,
                        name=filename,
                        parent=rel_dir,
                        kind="file",
                        size=stat_result.st_size,
                        mtime=stat_result.st_mtime,
                        ext=ext,
                    )
                )
    else:
        try:
            with os.scandir(root) as iterator:
                for item in iterator:
                    name = item.name
                    if _is_hidden(name) or _is_system(name):
                        skipped += 1
                        continue
                    try:
                        if item.is_symlink() or not item.is_file(follow_symlinks=False):
                            continue
                        ext = os.path.splitext(name)[1]
                        if ext.lower() in SKIP_FILE_EXTENSIONS:
                            skipped += 1
                            continue
                        stat_result = item.stat(follow_symlinks=False)
                    except OSError:
                        skipped += 1
                        continue
                    if _has_hidden_or_system_attribute(stat_result):
                        skipped += 1
                        continue
                    entries.append(
                        Entry(
                            id=name,
                            name=name,
                            parent="",
                            kind="file",
                            size=stat_result.st_size,
                            mtime=stat_result.st_mtime,
                            ext=ext,
                        )
                    )
        except PermissionError:
            raise

    entries.sort(key=lambda entry: natural_key(entry.id))
    if len(entries) > limit:
        entries = entries[:limit]
        truncated = True
    return ScanResult(entries=entries, truncated=truncated, skipped=skipped)
