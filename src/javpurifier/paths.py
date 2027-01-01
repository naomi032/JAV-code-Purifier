"""Path and application-data helpers.

Important: user-supplied folders are *normalised*, never passed through
``Path.resolve()``. Cloud-drive filesystems such as CloudDrive (115 / 百度网盘
/ Google Drive mounts) can list directories normally while ``resolve()`` fails
with ``WinError 1005`` ("the volume does not contain a recognized file
system"). ``os.path.abspath`` only normalises the string and does not open a
filesystem handle, so it works on those volumes too.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path
from typing import Callable, Optional, TypeVar

T = TypeVar("T")

# Errors that typically mean "the drive / network mount is not ready yet".
_TRANSIENT_WINERRORS = frozenset({21, 53, 64, 1005, 1231})


def normalize_path(value: object) -> Path:
    """Return an absolute, lexically normalised path without touching handles.

    Environment variables and ``~`` are expanded. Symlinks / junctions are not
    resolved (deliberately — see module docstring).
    """

    text = os.path.expandvars(os.path.expanduser(str(value)))
    return Path(os.path.abspath(os.path.normpath(text)))


def call_with_volume_retry(func: Callable[[], T], attempts: int = 3, delay: float = 0.35) -> T:
    """Call *func*, retrying briefly for transient "volume not ready" errors.

    Only Windows errors in :data:`_TRANSIENT_WINERRORS` are retried. Real
    problems (missing path, permission denied, not a directory) propagate
    immediately.
    """

    for index in range(max(1, attempts)):
        try:
            return func()
        except OSError as error:
            transient = getattr(error, "winerror", None) in _TRANSIENT_WINERRORS
            if not transient or index >= attempts - 1:
                raise
            time.sleep(delay * (index + 1))
    raise AssertionError("unreachable")  # pragma: no cover


def friendly_path_error(error: BaseException, path: Optional[object] = None) -> str:
    """Turn filesystem errors (including Windows winerrors) into actionable text."""

    target = f" {path}" if path else ""
    winerror = getattr(error, "winerror", None)
    if winerror == 1005:
        return (
            f"无法读取{target}：此卷暂不包含可识别的文件系统。若它是 CloudDrive 或网络磁盘，"
            "请先在文件资源管理器中打开一次、等待挂载完成，然后重试（或稍后重新打开本页面）。"
        )
    if winerror == 21:
        return f"设备尚未就绪{target}，请等待磁盘或网盘挂载完成后重试。"
    if winerror in (53, 64, 67, 1231):
        return f"网络路径不可用{target}，请检查网盘 / 网络连接后重试。"
    if isinstance(error, NotADirectoryError):
        return f"{target or '该路径'} 不是文件夹。"
    if isinstance(error, PermissionError):
        return f"没有权限访问{target or '该路径'}。"
    if isinstance(error, FileNotFoundError):
        return f"文件夹不存在{target or ''}。"
    return f"无法访问{target or '该路径'}：{error}"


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
