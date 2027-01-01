"""Pure filename normalisation rules.

The engine is deliberately free of any UI, filesystem and settings concerns so
it can be unit-tested exhaustively and reused by the CLI, the web API and the
legacy migration layer.

Canonical output for a recognised code::

    SSIS00123  →  SSIS-123
    abp-001    →  ABP-001
    MIDE00099  →  MIDE-099
    T28-123    →  T28-123

Part and CD markers are preserved (``.partN`` / ``-cdN``); everything else is
cleaned away for primary video files. For non-video sidecar files (subtitles,
metadata, images…) a meaningful tail after the code is kept, so language tags
such as ``.chs`` are not lost.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Iterable, List, Optional, Tuple

from .models import CustomRule, Options, RenameOutcome

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

PRIMARY_EXTENSIONS = frozenset(
    {
        ".mp4", ".mkv", ".avi", ".wmv", ".mov", ".ts", ".m2ts", ".rmvb",
        ".rm", ".flv", ".webm", ".mpg", ".mpeg", ".m4v", ".vob", ".iso",
        ".3gp", ".f4v", ".asf", ".divx", ".ogv", ".tp", ".trp",
    }
)

# Tokens that look like a code (letters + digits) but are technical tags.
NOISE_PREFIXES = frozenset(
    {
        "fhd", "uhd", "hd", "sd", "hdr", "sdr", "qhd", "fullhd",
        "avc", "hevc", "xvid", "divx", "h264", "h265", "x264", "x265",
        "web", "webrip", "bluray", "bdrip", "dvdrip", "hdtv", "remux",
        "mp4", "mkv", "avi", "mov", "wmv", "flv", "mpeg", "mpg", "aac",
        "ac3", "dts", "mp3", "jpg", "jpeg", "png", "webp", "gif", "bmp",
        "video", "movie", "clip", "sample", "trailer", "teaser", "scene",
    }
)

MAX_NAME_LENGTH = 255

WINDOWS_RESERVED_NAMES = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)

PREFIX_RE = re.compile(r"^(?:[A-Za-z0-9][A-Za-z0-9._-]{0,63}@)+\s*")
KNOWN_PREFIX_RE = re.compile(r"^(?:hhd800\.com|www\.98T\.la)[\s._-]+", re.IGNORECASE)
HHB_RE = re.compile(r"(?i)[\s._-]*hhb.*$")

LEGACY_CD_RE = re.compile(r"_(\d{3})_\d{3}$")
CANONICAL_CD_RE = re.compile(r"(?i)(?:^|[\s._-])cd\s*0*(\d+)\s*$")
PART_RE = re.compile(r"(?i)(?<![A-Za-z])part[ _.-]*0*(\d+)(?![0-9])")

# Letters (2-6) or letter+2-3 digits studio prefix (e.g. T28), optional
# separator, then 2-5 digits. Leading zeros are consumed by ``0*``.
CODE_RE = re.compile(
    r"(?<![A-Za-z0-9])([A-Za-z]{2,6}|[A-Za-z]{1,2}\d{2,3})[-_ ]?0*(\d{2,5})(?![0-9A-Za-z])"
)
# FC2 product ids have longer numeric parts than standard studio codes and are
# normally written with a PPV marker.  Keep the numeric id untouched.
FC2_CODE_RE = re.compile(
    r"(?<![A-Za-z0-9])FC2[-_. ]?(?:PPV[-_. ]?)?(\d{3,9})(?![0-9A-Za-z])",
    re.IGNORECASE,
)

INVALID_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')
BRACKETS_RE = re.compile(r"\([^()]*\)|\[[^\[\]]*\]|【[^【】]*】|（[^（）]*）|\{[^{}]*\}")
RESOLUTION_RE = re.compile(
    r"(?i)(?:[\s._-]+(?:[48]k|2160p|1440p|1080p|720p|480p|360p|"
    r"hdrip|webrip|web-dl|bluray|bdrip|hdtv))+$"
)
RESOLUTION_ONLY_RE = re.compile(
    r"(?i)(?:[48]k|2160p|1440p|1080p|720p|480p|360p|"
    r"hdrip|webrip|web-dl|bluray|bdrip|hdtv)"
)
WHITESPACE_RE = re.compile(r"\s+")


# ---------------------------------------------------------------------------
# Small pure helpers
# ---------------------------------------------------------------------------


def is_primary_media(ext: str) -> bool:
    return ext.lower() in PRIMARY_EXTENSIONS


def strip_prefix(name: str) -> str:
    """Remove leading download-site tags such as ``hhd800.com@``."""

    stripped = PREFIX_RE.sub("", name, count=1)
    if stripped == name:
        stripped = KNOWN_PREFIX_RE.sub("", name, count=1)
    return stripped.strip()


def strip_hhb(name: str) -> str:
    """Remove an ``hhb`` marker and everything after it (a junk tail)."""

    return HHB_RE.sub("", name)


def extract_cd(name: str) -> Tuple[str, Optional[str]]:
    """Lift a canonical ``-cdN`` or legacy ``_NNN_NNN`` CD marker."""

    match = CANONICAL_CD_RE.search(name)
    if match:
        number = int(match.group(1))
        if number > 0:
            return name[: match.start()].rstrip(" ._-"), f"cd{number}"
    match = LEGACY_CD_RE.search(name)
    if match:
        number = int(match.group(1))
        if number > 0:
            return name[: match.start()].rstrip(" ._-"), f"cd{number}"
    return name, None


def extract_part(name: str) -> Tuple[str, Optional[str]]:
    """Lift a ``partN`` marker. Text after the marker is treated as noise."""

    match = PART_RE.search(name)
    if not match:
        return name, None
    number = int(match.group(1))
    if number <= 0:
        return name, None
    return name[: match.start()].rstrip(" ._-"), f"part{number}"


_DOMAIN_SUFFIX_RE = re.compile(r"\.[A-Za-z]{2,10}@")


def find_code(name: str) -> Optional[re.Match]:
    """Return the first plausible code token in *name* (or ``None``).

    Download-site tokens that look like codes (``hhd800.com@``) are skipped
    even when the user disabled prefix cleaning, so the real code is still
    found later in the name.
    """

    for match in CODE_RE.finditer(name):
        letters = match.group(1).lower()
        if letters in NOISE_PREFIXES:
            continue
        digits = match.group(2)
        if len(digits.replace("0", "")) == 0:
            # Pure zeros are never a real code number.
            continue
        # Require at least two significant digits overall.
        if len(str(int(digits))) < 2 and not digits.startswith("0"):
            continue
        tail = name[match.end():]
        if tail.startswith("@"):
            # Domain-style tag, e.g. "HHD800@SSIS00123".
            continue
        if (match.start() == 0 or name[match.start() - 1] in "@._") and _DOMAIN_SUFFIX_RE.match(tail):
            # Domain-style tag, e.g. "hhd800.com@SSIS00123".
            continue
        return match
    return None


def format_code(match: re.Match, pad_digits: bool = True) -> str:
    letters = match.group(1).upper()
    digits = match.group(2)
    try:
        number = str(int(digits))
    except ValueError:  # pragma: no cover - regex guarantees digits
        number = digits
    if pad_digits:
        number = number.zfill(3)
    return f"{letters}-{number}"


def _clean_tail(tail_raw: str, options: Options) -> str:
    """Normalise text after a code for non-primary (sidecar) files."""

    tail = tail_raw.strip()
    if not tail:
        return ""
    # A code wrapped in brackets leaves a dangling closer, e.g. ``[ABC-123].chs``.
    tail = re.sub(r"^[\]\)】）}]+", "", tail).strip()
    if not tail:
        return ""
    match = re.match(r"^([._\-\s]+)(.*)$", tail)
    if match:
        separators = match.group(1)
        if "." in separators:
            sep = "."
        elif "-" in separators:
            sep = "-"
        elif "_" in separators:
            sep = "_"
        else:
            sep = "-"
        rest = match.group(2)
    else:
        sep = "-"
        rest = tail
    rest = rest.strip()
    if not rest:
        return ""
    if options.clean_decorations:
        # Flatten brackets but keep their content (e.g. "(chs)" -> "chs",
        # "(1)" -> "1"), so language and index information survives.
        rest = BRACKETS_RE.sub(lambda m: m.group(0)[1:-1], rest)
        rest = RESOLUTION_RE.sub("", rest)
        rest = WHITESPACE_RE.sub(" ", rest).strip(" ._-")
        if not rest or RESOLUTION_ONLY_RE.fullmatch(rest):
            return ""
    return sep + rest


def clean_free_name(name: str, options: Options) -> str:
    """Clean a name that contains no recognised code."""

    if options.clean_decorations:
        name = BRACKETS_RE.sub(" ", name)
        name = RESOLUTION_RE.sub("", name)
    name = WHITESPACE_RE.sub(" ", name).strip()
    name = name.strip(" ._-")
    return name


def sanitize_name(name: str) -> str:
    """Remove characters that are invalid (or dangerous) in file names."""

    name = INVALID_CHARS_RE.sub("", name)
    name = WHITESPACE_RE.sub(" ", name).strip()
    return name.rstrip(" .")


def is_windows_reserved(name: str) -> bool:
    stem = name.split(".", 1)[0].strip().upper()
    return stem in WINDOWS_RESERVED_NAMES


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def rename_entry(
    filename: str,
    options: Optional[Options] = None,
    rules: Iterable[CustomRule] = (),
    is_dir: bool = False,
) -> RenameOutcome:
    """Apply the complete rule pipeline to one file/folder name.

    The extension (if any) is preserved verbatim. The returned outcome always
    carries a target; when nothing can be produced safely the original name is
    returned unchanged.
    """

    options = options or Options()
    rules = list(rules)
    original = filename

    if is_dir:
        base_name, ext = filename, ""
    else:
        base_name, ext = os.path.splitext(filename)
    if not base_name:
        return RenameOutcome(original=original, target=original, changed=False)

    notes: List[str] = []
    name = base_name.strip()
    if not name:
        return RenameOutcome(original=original, target=original, changed=False)

    # 1. Download-site prefixes -------------------------------------------------
    if options.clean_prefix:
        candidate = strip_prefix(name)
        if candidate != name:
            notes.append("prefix")
            name = candidate

    # 2. hhb junk tail -----------------------------------------------------------
    if options.remove_hhb:
        candidate = strip_hhb(name).strip()
        if candidate != name:
            notes.append("hhb")
            name = candidate

    # 3. CD and part markers are lifted before the code search ------------------
    name, cd = extract_cd(name)
    name, part = extract_part(name)

    # 4. Code extraction ---------------------------------------------------------
    code: Optional[str] = None
    fc2_match = FC2_CODE_RE.search(name)
    match = fc2_match if fc2_match is not None else find_code(name)
    if match is not None:
        if fc2_match is not None:
            code = "FC2-PPV-" + fc2_match.group(1)
        else:
            code = format_code(match, options.pad_digits)
        if len(code + ext) > MAX_NAME_LENGTH:
            return RenameOutcome(original=original, target=original, changed=False)
        if is_dir or is_primary_media(ext):
            core = code
        else:
            core = code + _clean_tail(name[match.end():], options)
        notes.append("code")
    else:
        core = clean_free_name(name, options)
        if core and options.clean_decorations:
            notes.append("cleanup")

    if not core:
        # Never turn a name into an empty string; fall back to the original.
        return RenameOutcome(original=original, target=original, changed=False)

    # 5. Re-attach preserved markers --------------------------------------------
    if part:
        core += "." + part
        notes.append("part")
    if cd:
        core += "-" + cd
        notes.append("cd")

    # 6. User rules, in declared order ------------------------------------------
    for index, rule in enumerate(rules):
        if not isinstance(rule, CustomRule):
            continue
        if rule.kind == "prefix":
            if rule.find and not core.startswith(rule.find):
                core = rule.find + core
                notes.append(f"rule:{index}:prefix")
        elif rule.kind == "suffix":
            if rule.find and not core.endswith(rule.find):
                core = core + rule.find
                notes.append(f"rule:{index}:suffix")
        elif rule.kind == "replace":
            if rule.find and rule.find in core:
                core = core.replace(rule.find, rule.replace)
                notes.append(f"rule:{index}:replace")

    # 7. Final sanitisation ------------------------------------------------------
    core = sanitize_name(core)
    if not core:
        return RenameOutcome(original=original, target=original, changed=False)

    target = core + ext
    if len(target) > MAX_NAME_LENGTH:
        return RenameOutcome(original=original, target=original, changed=False)

    return RenameOutcome(
        original=original,
        target=target,
        changed=target != original,
        code=code,
        notes=notes,
    )


@dataclass(frozen=True)
class ValidationIssue:
    code: str
    message: str


def validate_target_name(name: str, original: str = "") -> Optional[ValidationIssue]:
    """Validate a *user supplied* target name (basename only).

    Returns ``None`` when acceptable, otherwise a :class:`ValidationIssue` with
    a machine-readable code.
    """

    if not isinstance(name, str) or not name.strip():
        return ValidationIssue("empty", "名称不能为空")
    if name != name.strip():
        return ValidationIssue("whitespace", "名称首尾不能有空白")
    if name in {".", ".."}:
        return ValidationIssue("separator", "名称不合法")
    if any(ch in name for ch in '<>:"/\\|?*'):
        return ValidationIssue("invalid_chars", '名称不能包含 \\ / : * ? " < > | 等字符')
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in name):
        return ValidationIssue("invalid_chars", "名称不能包含控制字符")
    if name.endswith(".") or name.endswith(" "):
        return ValidationIssue("trailing", "名称不能以空格或点结尾")
    if os.path.splitext(name)[0] == "" and name.startswith("."):
        return ValidationIssue("empty", "名称不能只包含扩展名")
    if is_windows_reserved(name) or is_windows_reserved(os.path.splitext(name)[0] + ".x"):
        return ValidationIssue("reserved", "名称是系统保留名")
    if len(name) > MAX_NAME_LENGTH:
        return ValidationIssue("too_long", "名称超过 255 个字符")
    if original and name == original:
        return None
    return None
