"""Import settings, custom rules and archived history from v1 data files.

Reads the files that lived next to the old scripts:

* ``config.ini``        – last opened folder (``[Settings] last_path``)
* ``state.json``        – rule switches (``replace_00``, ``remove_prefix`` …)
* ``custom_rules.json`` – legacy custom rules (list of pairs)
* ``history.json``      – either the simple app's list of ``[old, new]`` pairs or
  the beta app's ``{original_path: [[timestamp, new_path], ...]}`` mapping

Imported history is stored as *archived* batches (not undoable): we do not know
whether those files still exist, so undoing them automatically would be unsafe.
"""

from __future__ import annotations

import configparser
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .core.models import CustomRule, Options, normalize_custom_rules
from .paths import normalize_path
from .storage.store import Store


class MigrationError(Exception):
    pass


LEGACY_FILES = ("config.ini", "state.json", "custom_rules.json", "history.json")


def _read_json(path: Path) -> Optional[Any]:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise MigrationError(f"无法读取 {path.name}: {exc}")


def _basename(value: Any) -> str:
    text = str(value or "").replace("\\", "/").rstrip("/")
    return text.rsplit("/", 1)[-1]


def _truthy(value: Any, default: bool = True) -> bool:
    if value is None:
        return default
    if isinstance(value, str):
        return value.strip().lower() not in {"0", "false", "no", "off", ""}
    return bool(value)


def _parse_config(path: Path) -> Optional[str]:
    if not path.exists():
        return None
    parser = configparser.ConfigParser()
    try:
        parser.read(path, encoding="utf-8")
    except (OSError, configparser.Error):
        return None
    if parser.has_option("Settings", "last_path"):
        value = parser.get("Settings", "last_path", fallback="").strip()
        return value or None
    return None


def import_legacy(store: Store, legacy_dir: str, overwrite_settings: bool = False) -> Dict[str, Any]:
    folder = normalize_path(legacy_dir)
    try:
        folder_ok = folder.is_dir()
    except OSError as exc:
        raise MigrationError(f"无法读取旧版目录: {exc}")
    if not folder_ok:
        raise MigrationError(f"旧版目录不存在: {folder}")
    present = [name for name in LEGACY_FILES if (folder / name).is_file()]
    if not present:
        raise MigrationError(
            "该目录中没有找到旧版数据文件（config.ini / state.json / custom_rules.json / history.json）"
        )

    folder_key = str(normalize_path(folder))
    already = store.get_setting("legacy_imports", [])
    if not isinstance(already, list):
        already = []
    if folder_key in already:
        return {
            "already_imported": True,
            "legacy_dir": folder_key,
            "files": present,
            "options_imported": False,
            "rules_imported": 0,
            "history_entries": 0,
            "batches_created": 0,
            "warnings": ["该目录已经导入过，跳过以避免重复历史记录。"],
        }

    warnings: List[str] = []
    state = _read_json(folder / "state.json") or {}
    if not isinstance(state, dict):
        warnings.append("state.json 格式无法识别，已忽略。")
        state = {}
    last_path = _parse_config(folder / "config.ini") or str(state.get("last_path") or "") or None

    # ------------------------------------------------------------------ options
    options_imported = False
    has_option_keys = any(key in state for key in ("remove_prefix", "remove_hhb", "retain_digits"))
    if has_option_keys and (overwrite_settings or store.get_setting("options", None) is None):
        options = Options(
            clean_prefix=_truthy(state.get("remove_prefix")),
            remove_hhb=_truthy(state.get("remove_hhb")),
            pad_digits=_truthy(state.get("retain_digits")),
            clean_decorations=True,
        )
        store.set_options(options)
        options_imported = True

    if last_path and (overwrite_settings or not store.get_setting("last_folder", "")):
        store.set_setting("last_folder", last_path)

    if overwrite_settings or store.get_setting("scope", None) is None:
        mode = str(state.get("rename_mode", "files")).strip().lower()
        store.set_setting("scope", "folders" if mode == "folders" else "files")
    if overwrite_settings or store.get_setting("recursive", None) is None:
        # The beta app walked subfolders; its state contains "rename_mode".
        store.set_setting("recursive", "rename_mode" in state)

    # -------------------------------------------------------------------- rules
    imported_rules: List[CustomRule] = []
    prefix = str(state.get("custom_prefix") or "")
    suffix = str(state.get("custom_suffix") or "")
    if prefix:
        imported_rules.append(CustomRule("prefix", prefix))
    if suffix:
        imported_rules.append(CustomRule("suffix", suffix))
    raw_rules = _read_json(folder / "custom_rules.json")
    if raw_rules is not None:
        imported_rules.extend(normalize_custom_rules(raw_rules))

    existing_rules = [] if overwrite_settings else store.get_rules()
    merged = normalize_custom_rules([rule.to_dict() for rule in existing_rules] + [rule.to_dict() for rule in imported_rules])
    added_rules = len(merged) - len(existing_rules)
    if imported_rules:
        store.set_rules(merged)

    # ------------------------------------------------------------------ history
    history_entries = 0
    batches_created = 0
    history = _read_json(folder / "history.json")
    if history is not None:
        if isinstance(history, list):
            entries: List[Dict[str, Any]] = []
            for item in history:
                if isinstance(item, (list, tuple)) and len(item) >= 2:
                    source = _basename(item[0])
                    target = _basename(item[1])
                    if source and target and source != target:
                        entries.append({"source_rel": source, "target_rel": target})
            if entries:
                store.create_batch(
                    last_path or "",
                    "files",
                    False,
                    entries,
                    undoable=False,
                    status="archived",
                    note="旧版 v1 历史导入（仅存档，不可撤销）",
                )
                history_entries += len(entries)
                batches_created += 1
        elif isinstance(history, dict):
            grouped: Dict[str, List[Dict[str, Any]]] = {}
            for original_path, records in history.items():
                if not isinstance(records, list):
                    continue
                source = _basename(original_path)
                normalized = str(original_path or "").replace("\\", "/")
                parent = normalized.rsplit("/", 1)[0] if "/" in normalized else ""
                parent = parent.rstrip("/")
                if parent in ("", "."):
                    parent = last_path or ""
                for record in records:
                    new_path = None
                    if isinstance(record, (list, tuple)) and len(record) >= 2:
                        new_path = record[1]
                    elif isinstance(record, dict):
                        new_path = record.get("new_path") or record.get("target")
                    target = _basename(new_path)
                    if source and target and source != target:
                        grouped.setdefault(parent, []).append(
                            {"source_rel": source, "target_rel": target}
                        )
            for directory, entries in grouped.items():
                store.create_batch(
                    directory,
                    "files",
                    False,
                    entries,
                    undoable=False,
                    status="archived",
                    note="旧版 beta 历史导入（仅存档，不可撤销）",
                )
                history_entries += len(entries)
                batches_created += 1
        else:
            warnings.append("history.json 格式无法识别，已忽略。")

    already.append(folder_key)
    store.set_setting("legacy_imports", already)

    return {
        "already_imported": False,
        "legacy_dir": folder_key,
        "files": present,
        "options_imported": options_imported,
        "rules_imported": added_rules,
        "history_entries": history_entries,
        "batches_created": batches_created,
        "last_folder_imported": last_path or "",
        "warnings": warnings,
    }
