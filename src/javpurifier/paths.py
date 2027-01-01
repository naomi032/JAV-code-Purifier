"""Application data locations (DB, cache) — never the current working directory."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def data_dir() -> Path:
    """Directory where the SQLite database and local state live.

    Override with the ``JAVPURIFIER_HOME`` environment variable (handy for
    tests and portable installs).
    """

    override = os.environ.get("JAVPURIFIER_HOME")
    if override:
        path = Path(override).expanduser()
    elif os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        path = Path(base) / "JAVCodePurifier"
    elif sys.platform == "darwin":
        path = Path.home() / "Library" / "Application Support" / "JAVCodePurifier"
    else:
        base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
        path = Path(base) / "javpurifier"
    path.mkdir(parents=True, exist_ok=True)
    return path


def default_db_path() -> Path:
    return data_dir() / "purifier.db"
