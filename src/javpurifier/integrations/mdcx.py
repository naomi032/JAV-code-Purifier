"""Bridge to the optional MDCx metadata engine.

MDCx / MDCx-New (https://github.com/longyudev/mdcx-new, a maintained fork of
https://github.com/sqzw-x/mdcx) is a separate GPLv3 project.  We do not copy,
vendor or import its source into this MIT project.  Instead we drive its own
command line crawler as an isolated subprocess and parse the JSON it writes.
That keeps MDCx's dependencies (Python 3.13.4+, Qt, patchright, ...) out of
this zero-dependency application and allows both projects to keep their own
licenses.

The Release ``MDCx-*.exe`` is a windowed PyInstaller build of ``main.py`` and
has no command-line crawler entry point.  It can be used on its own, but the
scraping bridge requires a source checkout containing ``mdcx/cmd/crawl.py``.

The integration surface is intentionally small:

* ``status()``   – is a usable MDCx installation configured?
* ``search()``   – fetch metadata for one code from the configured sites.
* ``launch_gui()`` – open MDCx's own full desktop workbench (optional).

Everything is local.  Network requests, when scraping, are made by MDCx.
"""

from __future__ import annotations

import copy
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from ..paths import friendly_path_error, normalize_path

# Site ids understood by MDCx's Website enum (offer hints in the settings UI).
KNOWN_SITES: Tuple[str, ...] = (
    # Site ids in the maintained longyudev/mdcx-new fork.
    "airav_cc", "avsex", "avsox", "cableav", "cnmdb", "dmm", "fantastica", "fc2",
    "fc2hub", "fc2ppvdb", "freejavbt", "getchu", "giga", "hdouban", "hscangku",
    "iqqtv", "jable", "jav321", "javbus", "javday", "javdb", "javfree",
    "javlibrary", "kin8", "lulubar", "madou", "madouqu", "mdtv", "mgstage",
    "7mmtv", "mywife", "theporndb", "xcity", "dahlia", "getchu_dmm", "official",
    # Older sqzw-x/mdcx checkouts still accept these; they are hints only, not
    # a whitelist.  The CLI in use ultimately decides which sites exist.
    "airav", "faleno", "fc2club", "love6", "prestige",
)
DEFAULT_SITES: Tuple[str, ...] = ("airav_cc", "javbus")

_SITE_RE = re.compile(r"^[a-z0-9_]{2,24}$")
_CODE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{1,31}$")
_ANSI_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
_STATUS_TTL = 20.0

INSTALL_HINTS = [
    "准备源码版（不是 exe）：git clone https://github.com/longyudev/mdcx-new.git D:\\tools\\mdcx-new",
    "在源码目录执行 uv sync（MDCx 要求 Python >= 3.13.4，会创建 .venv 并安装抓取依赖）",
    "填写源码根目录（必须包含 mdcx/cmd/crawl.py）；Python 留空时会自动尝试 .venv",
    "Release 的 MDCx-*.exe 只有图形界面入口，不能用于本应用的自动刮削；MDCx 是独立 GPLv3 项目，本应用不分发其代码",
]


class MdcxError(Exception):
    """A user-presentable MDCx bridge error."""


class MdcxUnavailable(MdcxError):
    """Raised when no usable MDCx installation is configured."""


@dataclass
class MdcxConfig:
    home: str = ""
    python: str = ""
    sites: List[str] = field(default_factory=lambda: list(DEFAULT_SITES))
    proxy: str = ""
    timeout: int = 20
    retries: int = 1

    def to_dict(self) -> Dict[str, Any]:
        return {
            "home": self.home,
            "python": self.python,
            "sites": list(self.sites),
            "proxy": self.proxy,
            "timeout": int(self.timeout),
            "retries": int(self.retries),
        }

    @classmethod
    def from_dict(cls, data: Any) -> "MdcxConfig":
        data = data if isinstance(data, dict) else {}

        def clean_text(value: Any, limit: int = 1024) -> str:
            if value is None:
                return ""
            return str(value).strip()[:limit]

        raw_sites = data.get("sites", list(DEFAULT_SITES))
        if isinstance(raw_sites, str):
            raw_sites = re.split(r"[\s,，、;；]+", raw_sites)
        sites: List[str] = []
        if isinstance(raw_sites, (list, tuple)):
            for item in raw_sites:
                site = str(item).strip().lower()
                if _SITE_RE.match(site) and site not in sites:
                    sites.append(site)
        if not sites:
            sites = list(DEFAULT_SITES)

        def clamp_int(value: Any, default: int, low: int, high: int) -> int:
            try:
                number = int(value)
            except (TypeError, ValueError):
                return default
            return max(low, min(high, number))

        return cls(
            home=clean_text(data.get("home")),
            python=clean_text(data.get("python")),
            sites=sites[:8],
            proxy=clean_text(data.get("proxy"), 512),
            timeout=clamp_int(data.get("timeout"), 20, 5, 120),
            retries=clamp_int(data.get("retries"), 1, 0, 3),
        )


def normalize_code(value: Any) -> str:
    """Validate and normalise a code such as ``ssis-123`` → ``SSIS-123``."""

    text = str(value or "").strip()
    if not text:
        raise ValueError("番号不能为空")
    if not _CODE_RE.match(text):
        raise ValueError(f"番号格式不正确：{text!r}（只允许字母、数字、点、横线和下划线，长度 2–32）")
    return text.upper()


def _python_tokens(value: Any) -> Optional[List[str]]:
    """Turn a configured Python value (path or command) into argv tokens."""

    text = str(value or "").strip()
    if not text:
        return None
    expanded = os.path.expandvars(os.path.expanduser(text))
    candidate = Path(expanded)
    try:
        if candidate.is_file():
            return [str(candidate)]
    except OSError:
        pass
    try:
        parts = shlex.split(expanded, posix=False)
    except ValueError:
        parts = [expanded]
    parts = [part.strip('"').strip("'") for part in parts if part.strip()]
    return parts or None


def _clean_output(text: str, limit: int = 320) -> str:
    text = _ANSI_RE.sub("", text or "")
    text = re.sub(r"\s+", " ", text).strip()
    return text[-limit:] if len(text) > limit else text


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class MdcxBridge:
    def __init__(self, config: Optional[MdcxConfig] = None, data_dir: Optional[Path] = None):
        self.config = config or MdcxConfig()
        self.data_dir = Path(data_dir) if data_dir else None
        self._status_cache: Optional[Tuple[float, Dict[str, Any]]] = None

    # ------------------------------------------------------------------ resolve
    def repo_root(self) -> Path:
        return Path(__file__).resolve().parents[3]

    def resolve_home(self) -> Optional[Path]:
        candidates: List[Any] = [
            self.config.home,
            os.environ.get("JAVPURIFIER_MDCX_HOME", ""),
            os.environ.get("MDCX_HOME", ""),
        ]
        root = self.repo_root()
        candidates += [
            root / "mdcx-new",
            root / "mdcx",
            root / "third_party" / "mdcx-new",
            root / "third_party" / "mdcx",
            root.parent / "mdcx-new",
            root.parent / "mdcx",
            root.parent / "references" / "mdcx-new",
            root.parent / "references" / "mdcx",
            Path.cwd() / "mdcx-new",
            Path.cwd() / "mdcx",
            Path.home() / "mdcx-new",
            Path.home() / "mdcx",
        ]
        seen = set()
        for raw in candidates:
            if not raw:
                continue
            try:
                candidate = normalize_path(raw)
            except (OSError, ValueError):
                continue
            key = str(candidate).casefold()
            if key in seen:
                continue
            seen.add(key)
            if (candidate / "mdcx" / "cmd" / "crawl.py").is_file():
                return candidate
        return None

    def _exe_only_home(self) -> Optional[Path]:
        """Return an explicitly configured folder that looks like an MDCx exe release.

        The PyInstaller Release executable is built from ``main.py`` with
        ``-w`` and has no CLI entry point.  Pointing the source-directory
        setting at it therefore cannot work; recognising it lets the status
        report explain that instead of claiming MDCx was not found.
        """

        explicit: List[Any] = [
            self.config.home,
            os.environ.get("JAVPURIFIER_MDCX_HOME", ""),
            os.environ.get("MDCX_HOME", ""),
        ]
        for raw in explicit:
            if not raw:
                continue
            try:
                candidate = normalize_path(raw)
            except (OSError, ValueError):
                continue
            try:
                if not candidate.is_dir():
                    continue
                if (candidate / "mdcx" / "cmd" / "crawl.py").is_file():
                    continue
                for entry in candidate.iterdir():
                    if entry.is_file() and entry.suffix.lower() == ".exe" and "mdcx" in entry.name.lower():
                        return candidate
            except OSError:
                continue
        return None

    def _python_candidates(self, home: Path) -> List[List[str]]:
        raw_values: List[Any] = [
            self.config.python,
            os.environ.get("JAVPURIFIER_MDCX_PYTHON", ""),
            os.environ.get("MDCX_PYTHON", ""),
            home / ".venv" / "Scripts" / "python.exe",
            home / ".venv" / "bin" / "python",
            sys.executable,
            "python",
            "python3",
            "py -3.13",
            "py -3",
        ]
        result: List[List[str]] = []
        seen = set()
        for value in raw_values:
            tokens = _python_tokens(value)
            if not tokens:
                continue
            key = tuple(tokens)
            if key in seen:
                continue
            seen.add(key)
            result.append(tokens)
        return result

    # ------------------------------------------------------------------ process helpers
    def _env(self, home: Optional[Path]) -> Dict[str, str]:
        env = os.environ.copy()
        if home is not None:
            previous = env.get("PYTHONPATH", "")
            env["PYTHONPATH"] = str(home) + (os.pathsep + previous if previous else "")
        # Patchright/Playwright creates browser artifact and profile
        # directories with mkdtemp.  The user's default Windows TEMP can be
        # unavailable to a child process (controlled folders, sandboxed
        # launchers, strict ACLs), which surfaces as
        # "BrowserType.launch: EPERM: operation not permitted, mkdtemp".
        # Give MDCx a dedicated, plainly-created writable temp directory under
        # our data directory instead.  Do not use tempfile.mkdtemp here: on
        # Windows it may install an ACL that the child process cannot write.
        override = self._temp_override()
        temp_dir: Optional[Path] = None
        if override is not None:
            temp_dir = override
        elif self.data_dir is not None:
            temp_dir = Path(self.data_dir) / "mdcx-tmp"
        if temp_dir is not None:
            try:
                temp_dir.mkdir(parents=True, exist_ok=True)
            except OSError:
                pass
            else:
                for key in ("TEMP", "TMP", "TMPDIR"):
                    env[key] = str(temp_dir)
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        return env

    def _temp_override(self) -> Optional[Path]:
        """A user-selected writable root for MDCx temp files and work outputs.

        This is mainly for sandboxed service runtimes where the default user
        TEMP and even AppData child writes are restricted.  In a normal
        desktop launch it is unset and the app data directory is used.
        """

        raw = os.environ.get("JAVPURIFIER_MDCX_TMPDIR", "").strip()
        if not raw:
            return None
        try:
            return normalize_path(raw)
        except (OSError, ValueError):
            return None

    def _run(self, tokens: Sequence[str], timeout: float, home: Path) -> subprocess.CompletedProcess:
        kwargs: Dict[str, Any] = {}
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        return subprocess.run(
            list(tokens),
            cwd=str(home),
            env=self._env(home),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            **kwargs,
        )

    # ------------------------------------------------------------------ status
    def _unavailable(self, home: Optional[Path], error: str, issues: List[str]) -> Dict[str, Any]:
        return {
            "available": False,
            "home": str(home) if home else "",
            "python": "",
            "python_version": "",
            "sites": list(self.config.sites),
            "config": self.config.to_dict(),
            "error": error,
            "exe_only": False,
            "issues": issues,
            "hints": list(INSTALL_HINTS),
            "known_sites": list(KNOWN_SITES),
            "checked_at": _utc_now(),
        }

    def status(self, force: bool = False) -> Dict[str, Any]:
        now = time.monotonic()
        if not force and self._status_cache is not None and now - self._status_cache[0] < _STATUS_TTL:
            return copy.deepcopy(self._status_cache[1])

        exe_home = self._exe_only_home()
        if exe_home is not None:
            result = self._unavailable(
                exe_home,
                f"检测到 MDCx 的 exe 发行版（{exe_home}），但该目录不包含源码入口 mdcx/cmd/crawl.py，"
                "不能作为本应用的自动刮削引擎。请改用源码版（填写源码根目录），或继续单独运行这个 exe。",
                [],
            )
            result["exe_only"] = True
            self._status_cache = (now, result)
            return copy.deepcopy(result)

        home = self.resolve_home()
        if home is None:
            result = self._unavailable(
                None,
                "未找到 MDCx 源码目录。请准备源码版（不是 exe），或填写包含 mdcx/cmd/crawl.py 的源码根目录。",
                [],
            )
            self._status_cache = (now, result)
            return copy.deepcopy(result)

        probe_script = (
            "import sys\n"
            "try:\n"
            "    import mdcx.cmd.crawl as c\n"
            "    print('MDCX_PROBE_OK', int(hasattr(c, 'app')), '%d.%d.%d' % sys.version_info[:3])\n"
            "except Exception as exc:\n"
            "    print('MDCX_PROBE_FAIL', type(exc).__name__, (str(exc).splitlines() or [''])[0])\n"
        )
        issues: List[str] = []
        for tokens in self._python_candidates(home):
            label = " ".join(tokens)
            try:
                process = self._run(tokens + ["-c", probe_script], timeout=max(10, min(35, self.config.timeout + 15)), home=home)
            except FileNotFoundError:
                issues.append(f"{label}: 未找到该 Python 解释器")
                continue
            except PermissionError:
                issues.append(f"{label}: 没有执行权限")
                continue
            except subprocess.TimeoutExpired:
                issues.append(f"{label}: 探测超时（可能正在首次启动 MDCx / 浏览器）")
                continue
            except OSError as error:
                issues.append(f"{label}: {friendly_path_error(error)}")
                continue
            output = process.stdout or ""
            match = re.search(r"MDCX_PROBE_OK\s+(\d)\s+([0-9.]+)", output)
            if process.returncode == 0 and match and match.group(1) == "1":
                version = match.group(2)
                try:
                    parts = tuple(int(p) for p in version.split(".")[:3])
                    if parts < (3, 13, 4):
                        issues.append(f"当前 Python {version} 低于 MDCx 官方要求的 3.13.4；若抓取异常请升级。")
                except ValueError:
                    pass
                result = {
                    "available": True,
                    "home": str(home),
                    "python": label,
                    "python_version": version,
                    "sites": list(self.config.sites),
                    "config": self.config.to_dict(),
                    "error": "",
                    "exe_only": False,
                    "issues": issues,
                    "hints": [],
                    "known_sites": list(KNOWN_SITES),
                    "checked_at": _utc_now(),
                }
                self._status_cache = (now, result)
                return copy.deepcopy(result)
            failure = re.search(r"MDCX_PROBE_FAIL\s+([^\n]+)", output)
            if failure:
                reason = failure.group(1).strip()
            else:
                stderr = _clean_output(process.stderr or "", 200)
                stdout = _clean_output(output, 200)
                reason = stderr or stdout or f"退出码 {process.returncode}"
            issues.append(f"{label}（Python {self._guess_version(tokens, home)}）: {reason[:260]}")

        message = "找到了 MDCx 源码目录，但没有可用的 Python 环境能导入 mdcx.cmd.crawl。"
        if home is not None and not self._has_venv(home):
            message += "该目录尚未检测到 .venv；请先在 MDCx 目录执行 uv sync。"
        result = self._unavailable(home, message, issues)
        self._status_cache = (now, result)
        return copy.deepcopy(result)

    def _has_venv(self, home: Path) -> bool:
        return (home / ".venv" / "Scripts" / "python.exe").is_file() or (home / ".venv" / "bin" / "python").is_file()

    def _guess_version(self, tokens: Sequence[str], home: Path) -> str:
        try:
            process = self._run(list(tokens) + ["-c", "import sys; print('%d.%d.%d' % sys.version_info[:3])"], timeout=6, home=home)
            version = (process.stdout or "").strip().splitlines()
            return version[-1] if version else "未知"
        except Exception:  # noqa: BLE001 - informational only
            return "未知"

    # ------------------------------------------------------------------ search
    def _clean_sites(self, sites: Optional[Iterable[str]]) -> List[str]:
        raw: Iterable[Any] = sites if sites is not None else self.config.sites
        if isinstance(raw, str):
            raw = re.split(r"[\s,，、;；]+", raw)
        result: List[str] = []
        for item in raw:
            site = str(item).strip().lower()
            if _SITE_RE.match(site) and site not in result:
                result.append(site)
        if not result:
            raise MdcxError("未配置有效的 MDCx 站点")
        return result[:8]

    def _extract_error(self, process: subprocess.CompletedProcess) -> str:
        combined = (process.stdout or "") + "\n" + (process.stderr or "")
        cleaned = _ANSI_RE.sub("", combined)
        lines = [re.sub(r"\s+", " ", line).strip() for line in cleaned.splitlines() if line.strip()]
        preferred = [line for line in lines if any(word in line.lower() for word in ("失败", "错误", "异常", "error", "exception", "no result"))]
        chosen = preferred[-1] if preferred else (lines[-1] if lines else "")
        if not chosen:
            return f"MDCx 未返回结果（退出码 {process.returncode}）"
        return chosen[:320]

    def _run_site(self, code: str, site: str, home: Path, tokens: Sequence[str], temp_root: Path) -> Dict[str, Any]:
        out_path = temp_root / f"{site}.json"
        command: List[str] = list(tokens) + [
            "-m", "mdcx.cmd.crawl",
            "--site", site,
            "--number", code,
            "--output", str(out_path),
            "--timeout", str(self.config.timeout),
            "--retry", str(self.config.retries),
        ]
        if self.config.proxy.strip():
            command += ["--proxy", self.config.proxy.strip()]
        try:
            process = self._run(
                command,
                timeout=self.config.timeout * (self.config.retries + 1) + 25,
                home=home,
            )
        except subprocess.TimeoutExpired:
            return {"site": site, "ok": False, "error": f"站点 {site} 请求超时", "data": None}
        except OSError as error:
            return {"site": site, "ok": False, "error": friendly_path_error(error), "data": None}

        data: Optional[Dict[str, Any]] = None
        parse_error = ""
        if out_path.is_file():
            try:
                loaded = json.loads(out_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict) and loaded:
                    data = loaded
            except (OSError, ValueError) as error:
                parse_error = f"结果解析失败：{error}"
        if data is None:
            return {"site": site, "ok": False, "error": parse_error or self._extract_error(process), "data": None}
        return {"site": site, "ok": True, "error": "", "data": data}

    def _merge(self, requested_code: str, results: List[Dict[str, Any]]) -> Dict[str, Any]:
        ok_results = [item for item in results if item["ok"] and isinstance(item.get("data"), dict)]

        def first_text(*keys: str) -> str:
            for item in ok_results:
                data = item["data"]
                for key in keys:
                    value = data.get(key)
                    if value not in (None, "", [], {}):
                        if isinstance(value, (list, tuple)):
                            return ", ".join(str(v) for v in value if str(v).strip())
                        return str(value).strip()
            return ""

        def first_list(*keys: str) -> List[str]:
            for item in ok_results:
                data = item["data"]
                for key in keys:
                    value = data.get(key)
                    if isinstance(value, (list, tuple)):
                        cleaned = [str(v).strip() for v in value if str(v).strip()]
                        if cleaned:
                            return cleaned
            return []

        def union_list(key: str) -> List[str]:
            merged: List[str] = []
            for item in ok_results:
                value = item["data"].get(key)
                if isinstance(value, (list, tuple)):
                    for entry in value:
                        text = str(entry).strip()
                        if text and text not in merged:
                            merged.append(text)
            return merged

        ok_sites = [item["site"] for item in ok_results]
        fetched_at = _utc_now()
        metadata: Dict[str, Any] = {
            "code": first_text("number") or requested_code,
            "requested_code": requested_code,
            "title": first_text("title"),
            "original_title": first_text("originaltitle"),
            "outline": first_text("outline"),
            "original_outline": first_text("originalplot"),
            "actors": first_list("actors"),
            "directors": first_list("directors"),
            "studio": first_text("studio"),
            "publisher": first_text("publisher"),
            "series": first_text("series"),
            "release": first_text("release"),
            "year": first_text("year"),
            "runtime": first_text("runtime"),
            "score": first_text("score"),
            "tags": union_list("tags"),
            "poster": first_text("poster"),
            "thumb": first_text("thumb"),
            "trailer": first_text("trailer"),
            "mosaic": first_text("mosaic"),
            "source": ", ".join(ok_sites),
            "sites": ok_sites,
            "failed_sites": [{"site": item["site"], "error": item["error"]} for item in results if not item["ok"]],
            "site_results": [{"site": item["site"], "ok": item["ok"], "error": item["error"]} for item in results],
            "fetched_at": fetched_at,
        }
        return metadata

    def search(self, code: str, sites: Optional[Iterable[str]] = None) -> Dict[str, Any]:
        """Fetch metadata for one code using MDCx's command line crawler."""

        normalized = normalize_code(code)
        site_list = self._clean_sites(sites)
        status = self.status()
        if not status["available"]:
            raise MdcxUnavailable(status.get("error") or "MDCx 引擎不可用")
        home = Path(status["home"])
        tokens = _python_tokens(status["python"])
        if not tokens:
            raise MdcxUnavailable("未找到可用的 MDCx Python 解释器")

        base = (
            self._temp_override()
            or self.data_dir
            or (Path(tempfile.gettempdir()) / "javpurifier-mdcx")
        )
        temp_root = Path(base) / "scrape-tmp"
        temp_root.mkdir(parents=True, exist_ok=True)
        # Do not use tempfile.mkdtemp here: on Windows Python 3.12 it creates a
        # directory with a restrictive ACL that the MDCx child process cannot
        # write its JSON result into. A plain mkdir inherits normal ACLs.
        workdir = temp_root / f"job-{uuid.uuid4().hex[:12]}"
        workdir.mkdir(parents=True, exist_ok=True)
        results: List[Dict[str, Any]] = []
        try:
            for site in site_list:
                results.append(self._run_site(normalized, site, home, tokens, workdir))
        finally:
            shutil.rmtree(workdir, ignore_errors=True)

        site_summaries = [{"site": item["site"], "ok": item["ok"], "error": item["error"]} for item in results]
        if not any(item["ok"] for item in results):
            detail = next((item["error"] for item in results if item["error"]), "未获取到数据")
            return {
                "ok": False,
                "code": normalized,
                "metadata": None,
                "sites": site_summaries,
                "error": f"所有来源均未返回结果：{detail}",
            }
        metadata = self._merge(normalized, results)
        return {"ok": True, "code": normalized, "metadata": metadata, "sites": site_summaries, "error": ""}

    # ------------------------------------------------------------------ launch full MDCx workbench
    def launch_gui(self) -> Dict[str, Any]:
        status = self.status()
        if not status["available"]:
            raise MdcxUnavailable(status.get("error") or "MDCx 引擎不可用")
        home = Path(status["home"])
        tokens = _python_tokens(status["python"])
        if not tokens:
            raise MdcxUnavailable("未找到可用的 MDCx Python 解释器")
        main_script = home / "main.py"
        if not main_script.is_file():
            raise MdcxError(f"MDCx 目录中缺少 main.py：{home}")
        kwargs: Dict[str, Any] = {}
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        try:
            process = subprocess.Popen(
                list(tokens) + [str(main_script)],
                cwd=str(home),
                env=self._env(home),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL,
                **kwargs,
            )
        except OSError as error:
            raise MdcxError(f"无法启动 MDCx：{friendly_path_error(error)}")
        return {"launched": True, "pid": process.pid, "home": str(home)}
