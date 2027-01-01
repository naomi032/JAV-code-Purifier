"""Typed domain models shared by the engine, planner, storage and web API."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional


class Scope(str, Enum):
    """Which kind of entries the user wants to rename."""

    FILES = "files"
    FOLDERS = "folders"

    @classmethod
    def parse(cls, value: Any) -> "Scope":
        if isinstance(value, cls):
            return value
        try:
            return cls(str(value).strip().lower())
        except Exception as exc:  # pragma: no cover - defensive
            raise ValueError(f"unsupported scope: {value!r}") from exc


class Status(str, Enum):
    """Outcome of planning a single entry."""

    OK = "ok"
    UNCHANGED = "unchanged"
    CONFLICT = "conflict"
    INVALID = "invalid"


@dataclass(frozen=True)
class Options:
    """User-facing toggles for the built-in rules.

    The defaults reproduce the intent of the original v1 release: clean download
    prefixes, strip ``hhb`` tails, pad codes to three digits and clean
    decoration such as brackets / resolution tags.
    """

    clean_prefix: bool = True
    remove_hhb: bool = True
    pad_digits: bool = True
    clean_decorations: bool = True

    def to_dict(self) -> Dict[str, bool]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Optional[Dict[str, Any]]) -> "Options":
        data = data if isinstance(data, dict) else {}
        defaults = cls()

        def flag(name: str) -> bool:
            value = data.get(name, getattr(defaults, name))
            if isinstance(value, str):
                return value.strip().lower() not in {"0", "false", "no", "off", ""}
            return bool(value)

        return cls(
            clean_prefix=flag("clean_prefix"),
            remove_hhb=flag("remove_hhb"),
            pad_digits=flag("pad_digits"),
            clean_decorations=flag("clean_decorations"),
        )


RULE_KINDS = ("prefix", "suffix", "replace")


@dataclass(frozen=True)
class CustomRule:
    """A user-defined literal rule.

    ``prefix`` / ``suffix`` use :attr:`find` as the text to add; ``replace``
    replaces every literal occurrence of :attr:`find` with :attr:`replace`.
    Rules are applied in list order after the built-in pipeline.
    """

    kind: str
    find: str = ""
    replace: str = ""

    def to_dict(self) -> Dict[str, str]:
        return {"kind": self.kind, "find": self.find, "replace": self.replace}


def normalize_custom_rules(raw: Any) -> List[CustomRule]:
    """Coerce arbitrary JSON into a clean, bounded list of custom rules.

    Accepts the new ``{kind, find, replace}`` dictionaries, legacy ``[old, new]``
    tuples and ``("PREFIX", value)`` / ``("SUFFIX", value)`` pairs.
    """

    if not isinstance(raw, list):
        return []
    result: List[CustomRule] = []
    seen = set()
    for item in raw:
        rule: Optional[CustomRule] = None
        if isinstance(item, CustomRule):
            rule = item
        elif isinstance(item, dict):
            kind = str(item.get("kind", "")).strip().lower()
            find = item.get("find", item.get("value", ""))
            replace = item.get("replace", "")
            rule = _make_rule(kind, find, replace)
        elif isinstance(item, (list, tuple)) and len(item) == 2:
            first, second = item
            key = str(first).strip()
            if key.upper() in {"PREFIX", "SUFFIX"}:
                rule = _make_rule(key.lower(), second, "")
            else:
                rule = _make_rule("replace", first, second)
        if rule is None:
            continue
        fingerprint = (rule.kind, rule.find, rule.replace)
        if fingerprint in seen:
            continue
        seen.add(fingerprint)
        result.append(rule)
        if len(result) >= 200:
            break
    return result


def _make_rule(kind: Any, find: Any, replace: Any) -> Optional[CustomRule]:
    kind = str(kind).strip().lower()
    if kind not in RULE_KINDS:
        return None
    find = "" if find is None else str(find)
    replace = "" if replace is None else str(replace)
    # Control characters would make file names invalid; drop them early.
    find = "".join(ch for ch in find if ch >= " " and ch != "\x7f")[:200]
    replace = "".join(ch for ch in replace if ch >= " " and ch != "\x7f")[:200]
    if kind == "replace":
        if not find:
            return None
    elif not find:
        return None
    return CustomRule(kind=kind, find=find, replace=replace)


@dataclass
class RenameOutcome:
    """Result of applying the rules to one file or folder name."""

    original: str
    target: str
    changed: bool
    code: Optional[str] = None
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "original": self.original,
            "target": self.target,
            "changed": self.changed,
            "code": self.code,
            "notes": list(self.notes),
        }


@dataclass
class Entry:
    """One filesystem entry discovered by the scanner."""

    id: str  # relative POSIX path for files, plain name for folders
    name: str
    parent: str  # relative POSIX directory ("" for root)
    kind: str  # "file" | "folder"
    size: int = 0
    mtime: float = 0.0
    ext: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ScanResult:
    entries: List[Entry]
    truncated: bool = False
    skipped: int = 0


@dataclass
class Row:
    """A planned row sent to the UI / CLI."""

    id: str
    name: str
    parent: str
    kind: str
    ext: str
    size: int
    mtime: float
    target: str
    suggested: str
    status: str
    reason: str = ""
    code: Optional[str] = None
    notes: List[str] = field(default_factory=list)
    overridden: bool = False
    case_only: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class Plan:
    folder: str
    scope: str
    recursive: bool
    rows: List[Row]
    truncated: bool = False
    generated_at: str = ""

    def counts(self) -> Dict[str, int]:
        counts = {"total": len(self.rows), "ok": 0, "unchanged": 0, "conflict": 0, "invalid": 0}
        for row in self.rows:
            if row.status in counts:
                counts[row.status] += 1
        return counts

    def to_dict(self) -> Dict[str, Any]:
        return {
            "folder": self.folder,
            "scope": self.scope,
            "recursive": self.recursive,
            "rows": [row.to_dict() for row in self.rows],
            "counts": self.counts(),
            "truncated": self.truncated,
            "generated_at": self.generated_at,
        }


@dataclass
class BatchSummary:
    id: int
    created_at: str
    folder: str
    scope: str
    recursive: bool
    status: str
    undoable: bool
    total: int
    failed: int
    note: str = ""
    undone_at: Optional[str] = None
    entries: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
