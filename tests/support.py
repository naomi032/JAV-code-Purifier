"""Test helpers: workspace-local temp directories.

Python 3.12's ``tempfile`` applies restrictive ACLs on Windows which can block
the current sandboxed user token. Tests therefore create plain directories
under ``<repo>/.tmp`` (git-ignored) and clean them up best-effort.
"""

from __future__ import annotations

import shutil
import uuid
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TMP_ROOT = REPO_ROOT / ".tmp"


class TempWorkspace:
    def __init__(self, prefix: str = "ws"):
        TMP_ROOT.mkdir(parents=True, exist_ok=True)
        self.path = TMP_ROOT / f"{prefix}_{uuid.uuid4().hex[:12]}"
        self.path.mkdir(parents=True, exist_ok=True)

    def cleanup(self) -> None:
        shutil.rmtree(self.path, ignore_errors=True)


def make_workspace(prefix: str = "ws") -> TempWorkspace:
    return TempWorkspace(prefix)
