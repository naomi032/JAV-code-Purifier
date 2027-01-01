"""Filesystem + SQLite service for actor-based library filing.

Safety boundaries
-----------------
* The library is the only destination root; a work is moved to
  ``library / category / actor / existing-work-folder-name``.
* A source must be a direct child of a configured inbox and must still be a
  real folder containing at least one top-level video file.
* Nothing is overwritten.  Rename is same-volume; cross-volume moves are
  refused instead of being emulated with a partial copy.
* Actor/category names are validated as single path components, never paths.
* Every move is recorded in SQLite and can be moved back.
"""

from __future__ import annotations

import errno
import os
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from ..core.rules import validate_target_name
from ..core.scanner import natural_key
from ..operations import OperationError
from ..paths import call_with_volume_retry, normalize_path
from ..storage.store import Store
from .recognition import build_lexicon, extract_code, normalize_key, suggest_actors

DEFAULT_CATEGORIES: Tuple[str, ...] = ("妻之味", "熟之韵", "青柑", "形之美")

DEFAULT_SETTINGS: Dict[str, Any] = {
    "library_root": "",
    "inbox_paths": [],
    "nsfw_blur": True,
    "hover_video": True,
}

MAX_WORK_FOLDERS = 500

VIDEO_EXTENSIONS = frozenset(
    {
        ".mp4", ".mkv", ".webm", ".avi", ".mov", ".m4v", ".wmv", ".ts",
        ".m2ts", ".flv", ".rmvb", ".rm", ".mpg", ".mpeg", ".vob", ".3gp", ".ogv",
    }
)
IMAGE_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"})
SUBTITLE_EXTENSIONS = frozenset({".srt", ".ass", ".ssa", ".vtt", ".sub", ".idx", ".sup"})
SYSTEM_NAMES = frozenset(
    {"thumbs.db", "desktop.ini", "$recycle.bin", "system volume information", "lost+found"}
)
_FILE_ATTRIBUTE_HIDDEN = 0x2
_FILE_ATTRIBUTE_SYSTEM = 0x4
_POSTER_WORDS = ("poster", "cover", "folder", "fanart", "thumb", "海报", "封面")
_PREVIEW_WORDS = ("preview", "sample", "screenshot", "截图", "预览")


def default_settings() -> Dict[str, Any]:
    return {
        "library_root": "",
        "inbox_paths": [],
        "nsfw_blur": True,
        "hover_video": True,
    }


def _bool_setting(value: Any, default: bool) -> bool:
    if isinstance(value, str):
        return value.strip().lower() not in {"0", "false", "no", "off", ""}
    if value is None:
        return default
    return bool(value)


def get_settings(store: Store) -> Dict[str, Any]:
    raw = store.get_setting("scratch", {})
    raw = raw if isinstance(raw, dict) else {}
    library = raw.get("library_root", "")
    library = str(library).strip() if isinstance(library, str) else ""
    inboxes: List[str] = []
    raw_inboxes = raw.get("inbox_paths", [])
    if isinstance(raw_inboxes, str):
        raw_inboxes = [raw_inboxes]
    if isinstance(raw_inboxes, list):
        for value in raw_inboxes:
            if isinstance(value, str) and value.strip():
                inboxes.append(value.strip())
    return {
        "library_root": library,
        "inbox_paths": inboxes,
        "nsfw_blur": _bool_setting(raw.get("nsfw_blur"), True),
        "hover_video": _bool_setting(raw.get("hover_video"), True),
    }


def _save_settings(store: Store, settings: Dict[str, Any]) -> None:
    store.set_setting("scratch", settings)


def _path_key(value: Any) -> str:
    return os.path.normcase(str(normalize_path(value)))


def _same_path(first: Any, second: Any) -> bool:
    return _path_key(first) == _path_key(second)


def _is_within(child: Any, parent: Any) -> bool:
    """Lexical containment (no ``resolve()`` so cloud/network drives work)."""

    child_key = _path_key(child)
    parent_key = _path_key(parent)
    try:
        return os.path.commonpath([child_key, parent_key]) == parent_key
    except ValueError:  # different drives on Windows
        return False


def _is_inside_inbox(path: Any, inboxes: Iterable[str]) -> bool:
    return any(_is_within(inbox, path) for inbox in inboxes)


def _is_hidden(name: str) -> bool:
    return name.startswith(".") or name.casefold() in SYSTEM_NAMES


def _stat_is_hidden(stat_result: os.stat_result) -> bool:
    attributes = getattr(stat_result, "st_file_attributes", 0)
    return bool(attributes & (_FILE_ATTRIBUTE_HIDDEN | _FILE_ATTRIBUTE_SYSTEM))


def _require_dir(value: str, label: str) -> Path:
    path = normalize_path(value)
    if not path.exists():
        raise OperationError("not_found", f"{label}不存在: {path}")
    if not path.is_dir():
        raise OperationError("bad_request", f"{label}不是文件夹: {path}")
    # Probe with retry, matching the scanner's CloudDrive behaviour.
    with call_with_volume_retry(lambda: os.scandir(path)) as iterator:
        next(iterator, None)
    return path


def _direct_subdirs(path: Path) -> List[os.DirEntry]:
    entries: List[os.DirEntry] = []
    try:
        with os.scandir(path) as iterator:
            for entry in iterator:
                if _is_hidden(entry.name):
                    continue
                try:
                    if not entry.is_dir(follow_symlinks=False):
                        continue
                    if _stat_is_hidden(entry.stat(follow_symlinks=False)):
                        continue
                except OSError:
                    continue
                entries.append(entry)
    except OSError:
        raise
    entries.sort(key=lambda entry: natural_key(entry.name))
    return entries


def _dedupe_paths(values: Iterable[str]) -> List[str]:
    result: List[str] = []
    seen = set()
    for value in values:
        path = normalize_path(value)
        key = _path_key(path)
        if key in seen:
            continue
        seen.add(key)
        result.append(str(path))
    return result


def _parse_config(data: Dict[str, Any], previous: Dict[str, Any]) -> Dict[str, Any]:
    library_raw = data.get("library_root", previous.get("library_root", ""))
    if not isinstance(library_raw, str) or not library_raw.strip():
        raise OperationError("bad_request", "请填写素材库根目录")
    library = str(normalize_path(library_raw.strip()))

    if "inbox_paths" in data:
        raw_inboxes = data.get("inbox_paths")
        if isinstance(raw_inboxes, str):
            raw_inboxes = [raw_inboxes]
    elif "inbox_path" in data:
        raw_inboxes = [data.get("inbox_path")]
    else:
        raw_inboxes = previous.get("inbox_paths", [])
    if not isinstance(raw_inboxes, list):
        raise OperationError("bad_request", "inbox_paths 必须是路径数组")
    inboxes: List[str] = []
    for value in raw_inboxes:
        if not isinstance(value, str):
            raise OperationError("bad_request", "待归类目录路径必须是字符串")
        if value.strip():
            inboxes.append(str(normalize_path(value.strip())))
    inboxes = _dedupe_paths(inboxes)
    if not inboxes:
        raise OperationError("bad_request", "请至少填写一个待归类目录")
    if len(inboxes) > 20:
        raise OperationError("bad_request", "待归类目录最多 20 个")

    for inbox in inboxes:
        if _same_path(library, inbox):
            raise OperationError("bad_request", "素材库根目录不能与待归类目录相同")
        if _is_within(library, inbox):
            raise OperationError("bad_request", "素材库根目录不能放在待归类目录内部")

    return {
        "library_root": library,
        "inbox_paths": inboxes,
        "nsfw_blur": _bool_setting(data.get("nsfw_blur"), bool(previous.get("nsfw_blur", True))),
        "hover_video": _bool_setting(data.get("hover_video"), bool(previous.get("hover_video", True))),
    }


def configure(store: Store, data: Dict[str, Any]) -> Dict[str, Any]:
    """Validate roots, remember them and learn the existing library layout."""

    previous = get_settings(store)
    settings = _parse_config(data, previous)
    _require_dir(settings["library_root"], "素材库根目录")
    for inbox in settings["inbox_paths"]:
        _require_dir(inbox, "待归类目录")
    _save_settings(store, settings)
    sync_library(store, settings)
    return get_state(store)


def update_settings(store: Store, data: Dict[str, Any]) -> Dict[str, Any]:
    settings = get_settings(store)
    if "nsfw_blur" in data:
        settings["nsfw_blur"] = _bool_setting(data.get("nsfw_blur"), settings["nsfw_blur"])
    if "hover_video" in data:
        settings["hover_video"] = _bool_setting(data.get("hover_video"), settings["hover_video"])
    _save_settings(store, settings)
    return get_state(store)


def sync_library(store: Store, settings: Optional[Dict[str, Any]] = None) -> List[str]:
    """Learn ``category / actor`` folders already present in the library.

    Existing profiles are never overwritten with a different category.  If the
    same actor folder appears under two categories, the first assignment wins
    and a warning is returned for the UI.
    """

    settings = settings or get_settings(store)
    library = settings.get("library_root", "")
    if not library:
        return []
    root = normalize_path(library)
    if not root.is_dir():
        return []

    inboxes = settings.get("inbox_paths", [])
    profiles = {profile["key"]: profile for profile in store.list_scratch_actors()}
    warnings: List[str] = []
    for category_entry in _direct_subdirs(root):
        category_path = Path(category_entry.path)
        if _is_inside_inbox(category_path, inboxes):
            # An inbox can live inside the library.  It is staging space, not
            # a category (and its work folders must not become actors).
            continue
        category = category_entry.name
        for actor_entry in _direct_subdirs(category_path):
            actor_path = Path(actor_entry.path)
            if _is_inside_inbox(actor_path, inboxes):
                continue
            actor = actor_entry.name
            actor_key = normalize_key(actor)
            if not actor_key:
                continue
            profile = profiles.get(actor_key)
            if profile is None:
                profiles[actor_key] = store.upsert_scratch_actor(actor_key, actor, category)
            elif not profile.get("category"):
                profiles[actor_key] = store.upsert_scratch_actor(actor_key, profile["name"], category)
            elif profile["category"] != category:
                warnings.append(
                    f"演员「{profile['name']}」同时出现在「{profile['category']}」和「{category}」，沿用前者"
                )
    return warnings


def list_categories(store: Store, settings: Optional[Dict[str, Any]] = None) -> List[str]:
    settings = settings or get_settings(store)
    values: List[str] = list(DEFAULT_CATEGORIES)
    library = settings.get("library_root", "")
    if library:
        root = normalize_path(library)
        if root.is_dir():
            inboxes = settings.get("inbox_paths", [])
            for entry in _direct_subdirs(root):
                category_path = Path(entry.path)
                if _is_inside_inbox(category_path, inboxes):
                    continue
                values.append(entry.name)
    values.extend(store.list_scratch_categories())
    values.extend(profile["category"] for profile in store.list_scratch_actors() if profile.get("category"))
    result: List[str] = []
    seen = set()
    for value in values:
        key = value.casefold()
        if not value or key in seen:
            continue
        seen.add(key)
        result.append(value)
    return result


def get_state(store: Store) -> Dict[str, Any]:
    settings = get_settings(store)
    warnings: List[str] = []
    if settings["library_root"] and settings["inbox_paths"]:
        try:
            warnings = sync_library(store, settings)
        except OSError:
            # A temporarily unavailable cloud drive should not make the whole
            # scratch page unusable; scanning will report the path error.
            warnings = []
    profiles = store.list_scratch_actors()
    return {
        "settings": settings,
        "defaults": default_settings(),
        "categories": list_categories(store, settings),
        "default_categories": list(DEFAULT_CATEGORIES),
        "actors": build_lexicon(profiles, include_builtin=True),
        "profiles": profiles,
        "moves": store.list_scratch_moves(limit=50),
        "warnings": warnings,
        "configured": bool(settings["library_root"] and settings["inbox_paths"]),
    }


def _poster_priority(name: str) -> int:
    stem = os.path.splitext(name)[0].casefold()
    if any(word in stem for word in _POSTER_WORDS):
        return 0
    if any(word in stem for word in _PREVIEW_WORDS):
        return 1
    return 2


def _scan_work_files(folder: Path) -> Dict[str, List[Dict[str, Any]]]:
    videos: List[Dict[str, Any]] = []
    images: List[Dict[str, Any]] = []
    subtitles: List[str] = []
    try:
        with os.scandir(folder) as iterator:
            for entry in iterator:
                if _is_hidden(entry.name):
                    continue
                try:
                    if not entry.is_file(follow_symlinks=False):
                        continue
                    stat_result = entry.stat(follow_symlinks=False)
                    if _stat_is_hidden(stat_result):
                        continue
                except OSError:
                    continue
                extension = os.path.splitext(entry.name)[1].lower()
                if extension in VIDEO_EXTENSIONS:
                    videos.append(
                        {
                            "name": entry.name,
                            "path": str(Path(entry.path)),
                            "size": int(stat_result.st_size),
                            "mtime": float(stat_result.st_mtime),
                        }
                    )
                elif extension in IMAGE_EXTENSIONS:
                    images.append(
                        {
                            "name": entry.name,
                            "path": str(Path(entry.path)),
                            "size": int(stat_result.st_size),
                            "mtime": float(stat_result.st_mtime),
                        }
                    )
                elif extension in SUBTITLE_EXTENSIONS:
                    subtitles.append(entry.name)
    except OSError:
        raise
    videos.sort(key=lambda item: (-item["size"], natural_key(item["name"])))
    images.sort(key=lambda item: (_poster_priority(item["name"]), natural_key(item["name"])))
    subtitles.sort(key=natural_key)
    return {"videos": videos, "images": images, "subtitles": subtitles}


def _iter_inbox_works(
    inbox: Path, library: Path
) -> Iterable[Tuple[Path, List[str], Dict[str, List[Dict[str, Any]]]]]:
    """Yield work folders in either supported inbox layout.

    ``inbox / work / video`` is the original layout.  MDCx can also produce
    ``inbox / actor / work / video``; in that case the parent folder name is
    passed as a recognition hint for works whose own name is only a code or a
    title.  A folder that directly contains a video is always treated as one
    work and is never descended into, so extra subfolders inside a work cannot
    turn into duplicate scan rows.  Nesting is intentionally capped at two
    folder levels.
    """

    for top_entry in _direct_subdirs(inbox):
        top_path = Path(top_entry.path)
        if _same_path(top_path, library):
            continue
        top_files = _scan_work_files(top_path)
        if top_files["videos"]:
            yield top_path, [], top_files
            continue
        for child_entry in _direct_subdirs(top_path):
            child_path = Path(child_entry.path)
            if _same_path(child_path, library):
                continue
            child_files = _scan_work_files(child_path)
            if child_files["videos"]:
                yield child_path, [top_entry.name], child_files


def _status_for(top: Optional[Dict[str, Any]], ambiguous: bool, category: str) -> str:
    if top is None or top.get("score", 0) < 0.78:
        return "unresolved"
    if ambiguous or top.get("score", 0) < 0.95:
        return "review"
    if not category:
        return "needs_category"
    return "ready"


def _resolve_actor(profiles: List[Dict[str, Any]], actor_name: str) -> Dict[str, Any]:
    """Find the existing profile (or seeded canonical name) for a typed name.

    This lets API/CLI callers type any known alias and still land in the same
    actor folder as the UI's suggestion.  The normalized key is authoritative;
    the display spelling of an existing profile is never replaced.
    """

    key = normalize_key(actor_name)
    by_key = {profile["key"]: profile for profile in profiles}
    if key in by_key:
        profile = by_key[key]
        return {
            "key": profile["key"],
            "name": profile["name"],
            "category": profile.get("category") or "",
            "is_new": False,
        }
    for entry in build_lexicon(profiles, include_builtin=True):
        keys = {normalize_key(entry["name"])}
        keys.update(normalize_key(alias) for alias in entry.get("aliases", []))
        if key not in keys:
            continue
        profile = by_key.get(normalize_key(entry["name"]))
        if profile is not None:
            return {
                "key": profile["key"],
                "name": profile["name"],
                "category": profile.get("category") or "",
                "is_new": False,
            }
        # A seeded alias without a profile is only a *suggestion*.  A user who
        # explicitly typed the seed's Chinese spelling keeps that spelling for
        # the new folder instead of being silently renamed to the seed key.
    return {"key": key, "name": actor_name, "category": "", "is_new": True}


def _suggest_for_work(
    work_name: str,
    actor_hints: List[str],
    profiles: List[Dict[str, Any]],
    lexicon: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Recognise a work, using an optional actor-folder name as structure evidence.

    ``inbox / actor / work / video`` is already organised by actor.  The
    surrounding folder name is therefore a strong hint:

    * If it matches an existing profile, the profile's display name wins.
    * If it hits a built-in seed without a profile, the caller's literal folder
      spelling is preserved for the new actor folder instead of silently using
      the seed's canonical spelling.
    * If it is not in the lexicon at all and the work name has no exact match,
      it is proposed as a moderate-confidence actor candidate (review) rather
      than discarded.  A known actor in the work name still wins over this
      structural hint when it has an exact match.
    """

    combined = " ".join(actor_hints + [work_name])
    recognition = suggest_actors(combined, profiles, lexicon=lexicon, include_builtin=True)
    candidates = list(recognition.get("candidates") or [])
    top = recognition.get("best")
    ambiguous = bool(recognition.get("ambiguous"))
    if not actor_hints:
        return {"candidates": candidates, "best": top, "ambiguous": ambiguous}

    hint = actor_hints[0]
    hint_key = normalize_key(hint)
    hint_recognition = suggest_actors(hint, profiles, lexicon=lexicon, include_builtin=True)
    hint_best = hint_recognition.get("best")
    if hint_best is not None and hint_best.get("score", 0) >= 0.95:
        if not hint_best.get("known") and top is not None and top.get("name") == hint_best.get("name"):
            literal = {
                **top,
                "name": hint,
                "matched": hint_best.get("matched") or hint,
                "known": False,
            }
            candidates = [literal] + [item for item in candidates if item.get("name") != hint_best.get("name")]
            top = literal
    elif top is None or top.get("score", 0) < 0.95:
        # The folder structure says this is an actor folder even when the name
        # is not in the lexicon yet.  Keep it as a review candidate; the user
        # can still change it in the card.
        existing = next(
            (
                item
                for item in candidates
                if normalize_key(item.get("name")) == hint_key or item.get("name") == hint
            ),
            None,
        )
        if existing is None:
            existing = {
                "name": hint,
                "category": "",
                "known": False,
                "score": 0.84,
                "matched": hint,
                "confidence": "medium",
            }
            candidates = ([existing] + candidates)[:5]
        elif existing.get("score", 0) < 0.84:
            existing = {**existing, "score": 0.84, "confidence": "medium"}
            candidates = [existing if item is existing else item for item in candidates]
        others = sorted(
            (item for item in candidates if item is not existing and item.get("name") != existing.get("name")),
            key=lambda item: (
                -item.get("score", 0),
                -len(normalize_key(item.get("matched", ""))),
                item.get("name", ""),
            ),
        )
        # The structural actor folder is stronger evidence than a fuzzy hit
        # somewhere in the title, so it stays first (while any exact hit in the
        # work name above still takes precedence).
        candidates = [existing] + others
        top = existing

    ambiguous = (
        len(candidates) > 1
        and candidates[0].get("score", 0) >= 0.78
        and candidates[1].get("score", 0) >= 0.78
        and (candidates[0].get("score", 0) - candidates[1].get("score", 0)) < 0.08
    )
    return {"candidates": candidates, "best": top, "ambiguous": ambiguous}


def scan(store: Store) -> Dict[str, Any]:
    """Read work folders in the configured inboxes (no mutation).

    Both ``inbox/work/video`` and ``inbox/actor/work/video`` are supported.
    """

    settings = get_settings(store)
    if not settings["library_root"] or not settings["inbox_paths"]:
        raise OperationError("config_missing", "请先设置素材库根目录和待归类目录")
    library = _require_dir(settings["library_root"], "素材库根目录")
    if not library.exists():
        raise OperationError("not_found", f"素材库根目录不存在: {library}")

    warnings = sync_library(store, settings)
    categories = list_categories(store, settings)
    profiles = store.list_scratch_actors()
    lexicon = build_lexicon(profiles, include_builtin=True)
    items: List[Dict[str, Any]] = []
    truncated = False
    seen_sources = set()

    for inbox_raw in settings["inbox_paths"]:
        inbox = _require_dir(inbox_raw, "待归类目录")
        for folder, actor_hints, files in _iter_inbox_works(inbox, library):
            if _path_key(folder) in seen_sources:
                continue
            if len(items) >= MAX_WORK_FOLDERS:
                truncated = True
                break
            seen_sources.add(_path_key(folder))
            recognition = _suggest_for_work(folder.name, actor_hints, profiles, lexicon)
            candidates = recognition["candidates"]
            top = recognition["best"]
            category = ""
            if top is not None:
                category = str(top.get("category") or "")
            status = _status_for(top, bool(recognition["ambiguous"]), category)
            videos = files["videos"]
            images = files["images"]
            items.append(
                {
                    "id": str(folder),
                    "source": str(folder),
                    "inbox": str(inbox),
                    "folder": folder.name,
                    "code": extract_code(folder.name),
                    "actor_context": actor_hints[0] if actor_hints else "",
                    "layout": "actor-work" if actor_hints else "work",
                    "poster": images[0] if images else None,
                    "video": videos[0] if videos else None,
                    "media": {
                        "videos": [item["name"] for item in videos],
                        "images": [item["name"] for item in images],
                        "subtitles": list(files["subtitles"]),
                    },
                    "candidates": candidates,
                    "ambiguous": bool(recognition["ambiguous"]),
                    "status": status,
                    "actor": top["name"] if top is not None else "",
                    "category": category,
                }
            )
        if truncated:
            break

    counts = {key: 0 for key in ("ready", "needs_category", "review", "unresolved")}
    for item in items:
        counts[item["status"]] = counts.get(item["status"], 0) + 1
    return {
        "settings": settings,
        "categories": categories,
        "actors": lexicon,
        "profiles": profiles,
        "items": items,
        "total": len(items),
        "counts": counts,
        "truncated": truncated,
        "warnings": warnings,
        "moves": store.list_scratch_moves(limit=50),
    }


def _validate_component(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise OperationError("bad_request", f"请选择或填写{label}")
    name = value.strip()
    issue = validate_target_name(name)
    if issue is not None:
        raise OperationError("bad_request", f"{label}不合法：{issue.message}")
    if name in {".", ".."}:
        raise OperationError("bad_request", f"{label}不合法")
    return name


def _contains_video(folder: Path) -> bool:
    try:
        with os.scandir(folder) as iterator:
            for entry in iterator:
                if _is_hidden(entry.name):
                    continue
                try:
                    if entry.is_file(follow_symlinks=False) and os.path.splitext(entry.name)[1].lower() in VIDEO_EXTENSIONS:
                        return True
                except OSError:
                    continue
    except OSError:
        return False
    return False


def organize(store: Store, source: Any, actor: Any, category: Any) -> Dict[str, Any]:
    """Move one work folder into ``library/category/actor`` and remember it."""

    settings = get_settings(store)
    if not settings["library_root"] or not settings["inbox_paths"]:
        raise OperationError("config_missing", "请先设置素材库根目录和待归类目录")
    if not isinstance(source, str) or not source.strip() or "\x00" in source:
        raise OperationError("bad_request", "缺少有效的作品文件夹路径")
    actor_name = _validate_component(actor, "演员名称")
    category_name = _validate_component(category, "大类名称")
    actor_key = normalize_key(actor_name)
    if len(actor_key) < 2:
        raise OperationError("bad_request", "演员名称过短")

    src = normalize_path(source)
    library = _require_dir(settings["library_root"], "素材库根目录")
    direct_in_inbox = False
    nested_in_inbox = False
    for inbox_raw in settings["inbox_paths"]:
        inbox = normalize_path(inbox_raw)
        if _same_path(src.parent, inbox):
            direct_in_inbox = True
            break
        if _same_path(src.parent.parent, inbox):
            nested_in_inbox = True
    if not direct_in_inbox and not nested_in_inbox:
        raise OperationError("not_in_inbox", "只能归类来自已配置待归类目录的作品")
    if not src.exists():
        raise OperationError("not_found", f"作品文件夹不存在: {src}")
    if src.is_symlink():
        raise OperationError("bad_request", "不支持移动符号链接文件夹")
    if nested_in_inbox and not direct_in_inbox and src.parent.is_symlink():
        # For ``inbox/actor/work`` reject a junction/symlink actor container:
        # the scan skips linked directories, and moving out through one could
        # escape the configured inbox.
        raise OperationError("bad_request", "不支持通过符号链接 / 联接的演员目录移动作品")
    if not src.is_dir():
        raise OperationError("bad_request", f"不是文件夹: {src}")
    if not _contains_video(src):
        raise OperationError("no_video", "文件夹中没有可识别的视频文件")

    # Learn any actor directory the user added to the library since the last
    # scan, so a manual library edit cannot be bypassed into a duplicate actor
    # folder by a direct API/CLI call.
    sync_library(store, settings)
    profiles = store.list_scratch_actors()
    resolved = _resolve_actor(profiles, actor_name)
    actor_key = resolved["key"]
    profile = next((item for item in profiles if item["key"] == actor_key), None)
    previous_category = str(profile.get("category") or "") if profile else str(resolved.get("category") or "")
    was_new = profile is None
    if previous_category and previous_category != category_name:
        raise OperationError(
            "actor_category_conflict",
            f"演员「{profile['name']}」已归类到「{previous_category}」。请沿用已有分类，避免同一演员分散到两个大类。",
            {"category": previous_category, "actor": profile["name"]},
        )

    # If the actor is already known under another spelling (for example a
    # user-created "大槻响" profile), reuse that folder name instead of
    # creating a second actor directory for the same normalized key.
    target_actor = str(profile["name"]) if profile is not None else str(resolved["name"])
    destination = library / category_name / target_actor / src.name
    if _is_within(destination, src):
        raise OperationError("bad_path", "目标位置不能位于待移动文件夹内部")
    if _same_path(destination, src):
        raise OperationError("exists", "作品已经位于目标位置")
    if os.path.lexists(destination):
        raise OperationError("exists", f"目标文件夹已存在，未覆盖: {destination}")
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
    except OSError:
        raise
    if os.path.lexists(destination):
        raise OperationError("exists", f"目标文件夹已存在，未覆盖: {destination}")

    try:
        os.rename(str(src), str(destination))
    except OSError as exc:
        if exc.errno == errno.EXDEV:
            raise OperationError("cross_device", "素材库与待归类目录不在同一磁盘卷，未执行跨卷复制移动")
        if isinstance(exc, FileExistsError):
            raise OperationError("exists", f"目标文件夹已存在，未覆盖: {destination}")
        raise

    try:
        move_id = store.create_scratch_move(
            str(src),
            str(destination),
            target_actor,
            category_name,
            src.name,
            previous_category=previous_category,
            actor_was_new=was_new,
        )
    except Exception:
        # The rename succeeded but could not be journaled.  Put it back so the
        # filesystem and the local history never disagree.
        try:
            os.rename(str(destination), str(src))
        except OSError:
            pass
        raise

    try:
        store.upsert_scratch_actor(actor_key, target_actor, category_name)
        store.add_scratch_category(category_name)
    except Exception:
        # Keep the move: it is already journaled and can be undone.  A later
        # scan will re-learn the actor from the library layout.
        pass
    return {"move": store.get_scratch_move(move_id), "state": get_state(store)}


def undo_move(store: Store, move_id: Any) -> Dict[str, Any]:
    try:
        number = int(move_id)
    except (TypeError, ValueError):
        raise OperationError("bad_request", "无效的历史记录编号")
    move = store.get_scratch_move(number)
    if move is None:
        raise OperationError("not_found", "找不到该归类记录")
    if move["state"] != "applied":
        raise OperationError("already_undone", "该归类记录已经撤销")
    source = normalize_path(move["source"])
    destination = normalize_path(move["destination"])
    if not os.path.lexists(destination):
        raise OperationError("not_found", f"归类后的文件夹已不存在: {destination}")
    if not destination.is_dir() or destination.is_symlink():
        raise OperationError("bad_request", "归类后的目标不是普通文件夹，未执行撤销")
    if os.path.lexists(source):
        raise OperationError("exists", f"原位置已被占用，未覆盖: {source}")
    if not source.parent.is_dir():
        raise OperationError("not_found", f"原待归类目录不存在: {source.parent}")
    try:
        os.rename(str(destination), str(source))
    except OSError as exc:
        if exc.errno == errno.EXDEV:
            raise OperationError("cross_device", "原位置不在同一磁盘卷，未执行跨卷撤销")
        raise
    store.mark_scratch_move_undone(number)

    # Undoing the first move should also undo the implicit "remember this
    # actor's category" side effect, otherwise the next scan would silently
    # skip the first-time category prompt.
    actor_key = normalize_key(move["actor"])
    remaining = store.count_applied_scratch_moves(actor_key, exclude_id=number)
    folder_removed = False
    category_was_learned = bool(move.get("actor_was_new")) or (
        move.get("previous_category", "") != move["category"]
    )
    if remaining == 0 and category_was_learned:
        # The move created the destination actor directory on first use.  Once
        # the last moved work is back in the inbox, remove that now-empty
        # directory so a subsequent scan does not re-learn a stale mapping.
        try:
            if destination.parent.is_dir():
                destination.parent.rmdir()
            folder_removed = not destination.parent.exists()
        except OSError:
            folder_removed = False
    if move.get("actor_was_new") and remaining == 0 and folder_removed:
        store.delete_scratch_actor(actor_key)
    elif (
        move.get("previous_category", "") != move["category"]
        and remaining == 0
        and folder_removed
    ):
        profile = store.get_scratch_actor(actor_key)
        if profile is not None:
            store.upsert_scratch_actor(actor_key, profile["name"], move.get("previous_category", ""))
    return {"move": store.get_scratch_move(number), "state": get_state(store)}


def add_alias(store: Store, actor: Any, alias: Any, category: Any = None) -> Dict[str, Any]:
    actor_name = _validate_component(actor, "演员名称")
    if not isinstance(alias, str) or not alias.strip():
        raise OperationError("bad_request", "请填写别名")
    alias_text = alias.strip()
    if len(alias_text) > 200 or any(ord(char) < 32 or ord(char) == 127 for char in alias_text):
        raise OperationError("bad_request", "别名过长或包含控制字符")
    actor_key = normalize_key(actor_name)
    alias_key = normalize_key(alias_text)
    if len(actor_key) < 2 or len(alias_key) < 2:
        raise OperationError("bad_request", "演员名称或别名过短，无法用于匹配")

    profiles = store.list_scratch_actors()
    resolved = _resolve_actor(profiles, actor_name)
    actor_key = resolved["key"]
    actor_name = str(resolved["name"])

    conflict = store.find_scratch_actor_by_alias(alias_key)
    if conflict is not None and conflict["key"] != actor_key:
        raise OperationError(
            "alias_conflict",
            f"别名「{alias_text}」已属于演员「{conflict['name']}」",
            {"actor": conflict["name"]},
        )
    canonical_owner = store.get_scratch_actor(alias_key)
    if alias_key != actor_key and canonical_owner is not None and canonical_owner["key"] != actor_key:
        raise OperationError(
            "alias_conflict",
            f"别名「{alias_text}」与演员「{canonical_owner['name']}」重名",
            {"actor": canonical_owner["name"]},
        )

    profile = next((item for item in profiles if item["key"] == actor_key), None)
    category_name: Optional[str] = None
    if profile is None:
        if category is not None and str(category).strip():
            category_name = _validate_component(category, "大类名称")
        else:
            category_name = ""
        store.upsert_scratch_actor(actor_key, actor_name, category_name)
    elif profile["name"] != actor_name:
        store.upsert_scratch_actor(actor_key, profile["name"], None)
    store.add_scratch_alias(actor_key, alias_text, alias_key)
    return {"actor": store.get_scratch_actor(actor_key), "state": get_state(store)}


def remove_alias(store: Store, actor: Any, alias: Any) -> Dict[str, Any]:
    if not isinstance(actor, str) or not isinstance(alias, str):
        raise OperationError("bad_request", "参数不合法")
    actor_key = normalize_key(actor)
    alias_key = normalize_key(alias)
    store.remove_scratch_alias(actor_key, alias_key)
    return {"actor": store.get_scratch_actor(actor_key), "state": get_state(store)}


def add_category(store: Store, name: Any) -> Dict[str, Any]:
    category = _validate_component(name, "大类名称")
    settings = get_settings(store)
    existing = list_categories(store, settings)
    if any(item.casefold() == category.casefold() for item in existing):
        raise OperationError("exists", f"大类「{category}」已存在")
    library = settings.get("library_root", "")
    if library:
        root = _require_dir(library, "素材库根目录")
        for inbox in settings.get("inbox_paths", []):
            category_path = root / category
            if _same_path(category_path, inbox) or _is_within(inbox, category_path):
                raise OperationError("bad_request", "大类目录不能与待归类目录相同")
        try:
            (root / category).mkdir(parents=True, exist_ok=True)
        except OSError:
            raise
    store.add_scratch_category(category)
    return {"state": get_state(store)}
