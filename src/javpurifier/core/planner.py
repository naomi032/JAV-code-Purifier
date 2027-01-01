"""Build a safe, deterministic rename plan from scanned entries.

The planner is pure with respect to the filesystem: it only *reads* directory
listings to detect target collisions. Nothing is renamed here.

Status rules
------------
``unchanged``  target equals the current name.
``invalid``    target is empty, too long, contains separators or illegal
               characters, is a Windows reserved name, or was rejected by the
               rule engine.
``conflict``   target already exists (case-insensitively) in the same parent
               directory, or two changed entries in the same directory would
               end up with the same target.
``ok``         safe to rename. ``case_only`` marks renames that only change
               letter case (needs an intermediate temporary name on
               case-insensitive filesystems).
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Set, Union

from .models import (
    CustomRule,
    Entry,
    Options,
    Plan,
    Row,
    ScanResult,
    Scope,
    Status,
)
from ..paths import normalize_path
from .rules import rename_entry, validate_target_name
from .scanner import scan_folder


class ExistingNamesCache:
    """Caches case-folded directory listings used for collision detection."""

    def __init__(self, root: Path):
        self.root = root
        self._cache: Dict[str, Set[str]] = {}

    def get(self, parent: str) -> Set[str]:
        if parent not in self._cache:
            directory = self.root.joinpath(*parent.split("/")) if parent else self.root
            names: Set[str] = set()
            try:
                with os.scandir(directory) as iterator:
                    for item in iterator:
                        names.add(item.name.casefold())
            except OSError:
                names = set()
            self._cache[parent] = names
        return self._cache[parent]


def _target_key(parent: str, name: str) -> tuple:
    return (parent.casefold(), name.casefold())


def build_plan(
    folder: Union[str, os.PathLike],
    scope: Union[Scope, str] = Scope.FILES,
    recursive: bool = False,
    options: Optional[Options] = None,
    rules: Iterable[CustomRule] = (),
    overrides: Optional[Dict[str, str]] = None,
) -> Plan:
    """Scan *folder* and produce a :class:`Plan`."""

    options = options or Options()
    rules = list(rules)
    scope = Scope.parse(scope)
    if scope is Scope.FOLDERS:
        recursive = False
    # Do NOT use Path.resolve() here: CloudDrive / network volumes can list
    # reliably while resolve() fails with WinError 1005. normalize_path only
    # performs lexical normalisation (abspath + normpath).
    resolved = normalize_path(folder)
    scan_result = scan_folder(resolved, scope, recursive)
    return plan_entries(
        resolved,
        scan_result.entries,
        scope=scope,
        recursive=recursive,
        options=options,
        rules=rules,
        overrides=overrides or {},
        truncated=scan_result.truncated,
    )


def plan_entries(
    folder: Path,
    entries: List[Entry],
    scope: Scope,
    recursive: bool,
    options: Options,
    rules: List[CustomRule],
    overrides: Optional[Dict[str, str]] = None,
    truncated: bool = False,
) -> Plan:
    """Turn scanned *entries* into a validated plan (no filesystem mutation)."""

    overrides = overrides or {}
    existing = ExistingNamesCache(folder)

    outcomes = {}
    for entry in entries:
        outcomes[entry.id] = rename_entry(
            entry.name, options, rules, is_dir=(entry.kind == "folder")
        )

    # First pass: compute each row's intended target and validity.
    draft: List[Row] = []
    target_claims: Dict[tuple, List[str]] = {}
    for entry in entries:
        outcome = outcomes[entry.id]
        suggested = outcome.target
        overridden = entry.id in overrides and overrides[entry.id] is not None
        target = str(overrides[entry.id]) if overridden else suggested
        reason = ""
        invalid = False

        if overridden:
            issue = validate_target_name(target)
            if issue is not None:
                reason = issue.code
                invalid = True

        if not invalid:
            # The engine already sanitises suggestions; double-check so that a
            # future engine bug can never produce an unsafe target.
            if not overridden:
                issue = validate_target_name(target)
                if issue is not None:
                    reason = issue.code
                    invalid = True

        case_only = False
        if not invalid and target != entry.name:
            case_only = target.casefold() == entry.name.casefold()
            target_claims.setdefault(_target_key(entry.parent, target), []).append(entry.id)

        status = Status.OK.value
        if invalid:
            status = Status.INVALID.value
        elif target == entry.name:
            status = Status.UNCHANGED.value

        row = Row(
            id=entry.id,
            name=entry.name,
            parent=entry.parent,
            kind=entry.kind,
            ext=entry.ext,
            size=entry.size,
            mtime=entry.mtime,
            target=target,
            suggested=suggested,
            status=status,
            reason=reason,
            code=outcome.code,
            notes=list(outcome.notes),
            overridden=overridden,
            case_only=case_only,
        )
        draft.append(row)

    # Second pass: resolve conflicts deterministically.
    for row in draft:
        if row.status != Status.OK.value:
            continue
        key = _target_key(row.parent, row.target)
        claims = target_claims.get(key, [])
        if len(claims) > 1:
            row.status = Status.CONFLICT.value
            row.reason = "duplicate"
            continue
        # Case-insensitive existence check. A case-only rename refers to itself.
        if row.target.casefold() in existing.get(row.parent):
            if row.target != row.name:
                if row.case_only:
                    # The only on-disk match is the entry's own old name. If a
                    # second entry shares that folded name, it is a real clash.
                    on_disk_matches = _count_on_disk(existing, folder, row.parent, row.target)
                    if on_disk_matches > 1:
                        row.status = Status.CONFLICT.value
                        row.reason = "exists"
                else:
                    row.status = Status.CONFLICT.value
                    row.reason = "exists"

    return Plan(
        folder=str(folder),
        scope=scope.value,
        recursive=bool(recursive),
        rows=draft,
        truncated=truncated,
        generated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )


def _count_on_disk(cache: ExistingNamesCache, folder: Path, parent: str, target: str) -> int:
    """Count entries in *parent* matching *target* case-insensitively."""

    directory = folder.joinpath(*parent.split("/")) if parent else folder
    folded = target.casefold()
    count = 0
    try:
        with os.scandir(directory) as iterator:
            for item in iterator:
                if item.name.casefold() == folded:
                    count += 1
    except OSError:
        return 0
    return count
