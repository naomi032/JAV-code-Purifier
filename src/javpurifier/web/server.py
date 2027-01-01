"""Local HTTP server for the SPA and JSON API.

Security model
--------------
* Bind to loopback only; reject non-loopback ``Host`` headers (DNS rebinding).
* A random per-process token is embedded in the served HTML (as a meta tag)
  and must be sent in ``X-Purifier-Token`` for every ``/api/*`` request. It is
  never served from a standalone script URL that another page could include.
* Static files are served from the package's ``static`` directory only.
* A restrictive Content-Security-Policy is sent with every response; the SPA
  makes no external network requests at all.
"""

from __future__ import annotations

import hmac
import json
import mimetypes
import os
import re
import secrets
import subprocess
import sys
import threading
import time
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, unquote, urlsplit

from .. import APP_NAME, __version__
from .. import migrate as migrate_module
from ..integrations.mdcx import MdcxConfig, MdcxError, MdcxUnavailable
from ..services.scrape import ScrapeService
from ..core.models import Options, Scope, normalize_custom_rules
from ..core.planner import build_plan
from ..core.rules import rename_entry
from ..core.scanner import natural_key
from ..operations import OperationError, apply_plan, undo_batch
from ..paths import call_with_volume_retry, friendly_path_error, normalize_path
from ..storage.store import Store

MAX_BODY_BYTES = 4 * 1024 * 1024
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}

CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; font-src 'self'; connect-src 'self'; "
    "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
)


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, extra: Optional[Dict[str, Any]] = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.extra = extra or {}


class ServerState:
    def __init__(self, store: Store, token: str, scrape: Optional[ScrapeService] = None):
        self.store = store
        self.token = token
        self.static_dir = Path(__file__).resolve().parent / "static"
        self.scrape = scrape or ScrapeService(store)


class PurifierHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, server_address, handler, state: ServerState):
        self.state = state
        super().__init__(server_address, handler)

    def handle_error(self, request, client_address) -> None:
        # Browsers close idle keep-alive sockets all the time; that is not an
        # application error worth printing a traceback for.
        import sys as _sys

        exc = _sys.exc_info()[1]
        if isinstance(exc, (ConnectionResetError, ConnectionAbortedError, BrokenPipeError)):
            return
        super().handle_error(request, client_address)


def create_server(store: Store, host: str = "127.0.0.1", port: int = 0) -> PurifierHTTPServer:
    if host not in LOOPBACK_HOSTS:
        raise ValueError("出于安全考虑，服务只允许绑定到本机回环地址 (127.0.0.1 / localhost)")
    state = ServerState(store, secrets.token_urlsafe(32))
    return PurifierHTTPServer((host, int(port)), PurifierRequestHandler, state)


# ---------------------------------------------------------------------------
# Filesystem helper endpoints
# ---------------------------------------------------------------------------


def _root_entries() -> Dict[str, Any]:
    home = str(Path.home())
    roots: List[Dict[str, str]] = []
    if os.name == "nt":
        try:
            import ctypes

            bitmask = ctypes.windll.kernel32.GetLogicalDrives()
            for index in range(26):
                if bitmask & (1 << index):
                    drive = f"{chr(65 + index)}:\\"
                    roots.append({"label": drive, "path": drive})
        except Exception:  # pragma: no cover - non-standard Windows
            pass
    else:
        roots.append({"label": "/", "path": "/"})
    if not roots:
        roots.append({"label": home, "path": home})
    shortcuts = [{"label": "主目录", "path": home}]
    for name, relative in (("桌面", "Desktop"), ("下载", "Downloads"), ("文档", "Documents")):
        candidate = Path(home) / relative
        if candidate.is_dir():
            shortcuts.append({"label": name, "path": str(candidate)})
    return {"roots": roots, "home": home, "shortcuts": shortcuts, "cwd": os.getcwd()}


def _list_directories(raw: Optional[str]) -> Dict[str, Any]:
    raw = (raw or "").strip()
    # Never Path.resolve() here: CloudDrive/115 mounts can list directories
    # normally while resolve() raises WinError 1005. normalize_path only
    # normalises the string and scandir is retried briefly for transient
    # "volume not ready" errors.
    path = normalize_path(raw) if raw else normalize_path(Path.home())

    entries: List[Dict[str, Any]] = []
    truncated = False
    try:
        with call_with_volume_retry(lambda: os.scandir(path)) as iterator:
            for item in iterator:
                name = item.name
                if name.startswith(".") or name.casefold() in {"system volume information", "$recycle.bin"}:
                    continue
                try:
                    if not item.is_dir():
                        continue
                except OSError:
                    continue
                entries.append({"name": name, "path": str(Path(item.path))})
    except FileNotFoundError:
        raise ApiError(404, "not_found", f"文件夹不存在: {path}")
    except NotADirectoryError:
        raise ApiError(400, "not_a_folder", f"不是文件夹: {path}")
    except PermissionError:
        raise ApiError(403, "permission", f"没有权限读取该文件夹: {path}")
    except OSError as exc:
        raise ApiError(503, "path_unavailable", friendly_path_error(exc, path))

    entries.sort(key=lambda entry: natural_key(entry["name"]))
    if len(entries) > 500:
        entries = entries[:500]
        truncated = True
    parent = str(path.parent) if path.parent != path else None
    return {"path": str(path), "parent": parent, "is_root": parent is None, "entries": entries, "truncated": truncated}


def _open_in_file_manager(path_value: str) -> None:
    target = normalize_path(path_value)
    try:
        exists = target.exists()
    except OSError as exc:
        raise ApiError(503, "path_unavailable", friendly_path_error(exc, target))
    if not exists:
        raise ApiError(404, "not_found", f"路径不存在: {target}")
    try:
        if target.is_dir():
            directory = target
        else:
            directory = target.parent
    except OSError:
        directory = target.parent
    try:
        if os.name == "nt":
            os.startfile(str(directory))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(directory)])
        else:
            subprocess.Popen(["xdg-open", str(directory)])
    except Exception as exc:  # noqa: BLE001
        raise ApiError(500, "open_failed", f"无法打开文件夹: {exc}")


# ---------------------------------------------------------------------------
# Request handler
# ---------------------------------------------------------------------------


class PurifierRequestHandler(BaseHTTPRequestHandler):
    server_version = "Purifier/" + __version__
    protocol_version = "HTTP/1.1"

    # -- plumbing -----------------------------------------------------------
    @property
    def state(self) -> ServerState:
        return self.server.state  # type: ignore[attr-defined]

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        if os.environ.get("JAVPURIFIER_DEBUG"):
            super().log_message(format, *args)

    def _send_common_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")

    def _send_bytes(self, body: bytes, status: int, content_type: str, cache: str = "no-store") -> None:
        self.send_response(status)
        self._send_common_headers()
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass

    def _send_json(self, payload: Any, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self._send_bytes(body, status, "application/json; charset=utf-8")

    def _send_api_error(self, error: ApiError) -> None:
        payload = {"error": {"code": error.code, "message": error.message}}
        payload["error"].update(error.extra)
        self._send_json(payload, error.status)

    def _host_allowed(self) -> bool:
        host_header = (self.headers.get("Host") or "").strip().lower()
        if not host_header:
            return False
        if host_header.startswith("["):
            hostname = host_header[1:].split("]", 1)[0]
        else:
            hostname = host_header.rsplit(":", 1)[0]
        return hostname in LOOPBACK_HOSTS

    def _require_token(self) -> None:
        provided = self.headers.get("X-Purifier-Token") or ""
        if not hmac.compare_digest(provided, self.state.token):
            raise ApiError(403, "forbidden", "会话令牌无效或已过期，请刷新页面后重试")

    def _json_body(self) -> Dict[str, Any]:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length <= 0:
            return {}
        if length > MAX_BODY_BYTES:
            raise ApiError(413, "too_large", "请求体过大")
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ApiError(400, "bad_json", "请求内容不是有效的 JSON")
        if not isinstance(data, dict):
            raise ApiError(400, "bad_request", "请求内容必须是 JSON 对象")
        return data

    # -- entry points -------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802
        self._handle("GET")

    def do_POST(self) -> None:  # noqa: N802
        self._handle("POST")

    def do_PUT(self) -> None:  # noqa: N802
        self._handle("PUT")

    def do_PATCH(self) -> None:  # noqa: N802
        self._handle("PATCH")

    def do_HEAD(self) -> None:  # noqa: N802
        self._handle("GET")

    def do_OPTIONS(self) -> None:  # noqa: N802
        # No CORS: cross-origin browsers must never be able to call the API.
        self.send_response(204)
        self._send_common_headers()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _handle(self, method: str) -> None:
        try:
            if not self._host_allowed():
                raise ApiError(403, "bad_host", "仅允许通过本机回环地址访问")
            self._dispatch(method)
        except ApiError as error:
            self._send_api_error(error)
        except OperationError as error:
            status = 409 if error.code == "not_latest" else 400
            self._send_api_error(ApiError(status, error.code, error.message, error.extra))
        except FileNotFoundError as error:
            self._send_api_error(ApiError(404, "not_found", str(error)))
        except NotADirectoryError as error:
            self._send_api_error(ApiError(400, "not_a_folder", str(error)))
        except PermissionError as error:
            self._send_api_error(ApiError(403, "permission", str(error)))
        except OSError as error:
            # Unavailable / not-yet-mounted volumes (e.g. CloudDrive WinError
            # 1005), broken network drives, etc.
            self._send_api_error(ApiError(503, "path_unavailable", friendly_path_error(error)))
        except ValueError as error:
            self._send_api_error(ApiError(400, "bad_request", str(error)))
        except Exception:  # noqa: BLE001
            if os.environ.get("JAVPURIFIER_DEBUG"):
                traceback.print_exc()
            try:
                self._send_api_error(ApiError(500, "internal", "服务器内部错误，请查看终端日志"))
            except Exception:  # pragma: no cover
                pass

    # -- routing ------------------------------------------------------------
    def _dispatch(self, method: str) -> None:
        parsed = urlsplit(self.path)
        path = unquote(parsed.path)
        query = parse_qs(parsed.query)

        if method == "GET":
            if path in ("/", "/index.html"):
                return self._serve_index()
            if path.startswith(("/css/", "/js/", "/assets/")):
                return self._serve_static(path)
            if path == "/favicon.ico":
                self.send_response(204)
                self._send_common_headers()
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if path.startswith("/api/"):
                self._require_token()
                return self._api_get(path, query)
            raise ApiError(404, "not_found", "页面不存在")

        if path.startswith("/api/"):
            self._require_token()
            body = self._json_body()
            if method == "POST":
                return self._api_post(path, body)
            if method == "PUT" and path == "/api/rules":
                return self._api_put_rules(body)
            if method == "PATCH" and path == "/api/settings":
                return self._api_patch_settings(body)
            if method == "PATCH" and path == "/api/mdcx/config":
                return self._api_patch_mdcx_config(body)
            raise ApiError(404, "not_found", "接口不存在")
        raise ApiError(405, "method_not_allowed", "不支持的请求方法")

    # -- static files -------------------------------------------------------
    def _read_index_template(self) -> str:
        index_path = self.state.static_dir / "index.html"
        return index_path.read_text(encoding="utf-8")

    def _serve_index(self) -> None:
        html = self._read_index_template().replace("__PURIFIER_TOKEN__", self.state.token)
        self._send_bytes(html.encode("utf-8"), 200, "text/html; charset=utf-8", cache="no-store")

    def _serve_static(self, path: str) -> None:
        static_root = self.state.static_dir.resolve()
        relative = path.lstrip("/")
        candidate = (static_root / relative).resolve()
        if static_root not in candidate.parents or not candidate.is_file():
            raise ApiError(404, "not_found", "资源不存在")
        content_type = mimetypes.guess_type(str(candidate))[0] or "application/octet-stream"
        if candidate.suffix.lower() in {".js", ".mjs"}:
            content_type = "text/javascript"
        if content_type.startswith("text/") or content_type in {"application/javascript", "text/javascript"}:
            content_type += "; charset=utf-8"
        if candidate.suffix.lower() == ".svg":
            content_type = "image/svg+xml"
        cache = "no-cache"
        self._send_bytes(candidate.read_bytes(), 200, content_type, cache=cache)

    # -- API: GET -----------------------------------------------------------
    def _api_get(self, path: str, query: Dict[str, List[str]]) -> None:
        store = self.state.store
        if path == "/api/bootstrap":
            return self._send_json(
                {
                    "app": APP_NAME,
                    "version": __version__,
                    "platform": sys.platform,
                    "home": str(Path.home()),
                    "data_dir": str(store.db_path.parent),
                    "db_path": str(store.db_path),
                    "defaults": Options().to_dict(),
                    "settings": store.export_settings(),
                    "mdcx_config": MdcxConfig.from_dict(store.get_setting("mdcx", {})).to_dict(),
                }
            )
        if path == "/api/settings":
            return self._send_json({"settings": store.export_settings(), "defaults": Options().to_dict()})
        if path == "/api/fs/roots":
            return self._send_json(_root_entries())
        if path == "/api/fs/list":
            return self._send_json(_list_directories((query.get("path") or [""])[0]))
        if path == "/api/history":
            return self._send_json({"batches": self._history_payload()})
        if path == "/api/mdcx/status":
            refresh = (query.get("refresh") or ["0"])[0].lower() in {"1", "true", "yes"}
            config = MdcxConfig.from_dict(store.get_setting("mdcx", {})).to_dict()
            return self._send_json({"status": self.state.scrape.status(force=refresh), "config": config})
        if path == "/api/metadata":
            limit_raw = (query.get("limit") or ["200"])[0]
            try:
                limit = int(limit_raw)
            except ValueError:
                limit = 200
            return self._send_json({"items": store.list_metadata(limit), "count": store.metadata_count()})
        if path == "/api/scrape/jobs":
            return self._send_json({"jobs": self.state.scrape.list_jobs()})
        match = re.fullmatch(r"/api/scrape/jobs/([A-Za-z0-9_-]+)", path)
        if match:
            job = self.state.scrape.get(match.group(1))
            if job is None:
                raise ApiError(404, "not_found", "刮削任务不存在")
            return self._send_json({"job": job})
        match = re.fullmatch(r"/api/history/(\d+)", path)
        if match:
            batch = store.get_batch(int(match.group(1)))
            if batch is None:
                raise ApiError(404, "not_found", "历史批次不存在")
            payload = batch.to_dict()
            payload["can_undo"] = self._latest_pending_id() == batch.id
            return self._send_json({"batch": payload})
        raise ApiError(404, "not_found", "接口不存在")

    def _latest_pending_id(self) -> Optional[int]:
        latest = self.state.store.latest_pending_batch()
        return latest.id if latest else None

    def _history_payload(self) -> List[Dict[str, Any]]:
        latest_id = self._latest_pending_id()
        batches = []
        for batch in self.state.store.list_batches(limit=100):
            payload = batch.to_dict()
            payload["can_undo"] = batch.id == latest_id
            batches.append(payload)
        return batches

    # -- API: POST ----------------------------------------------------------
    def _api_post(self, path: str, body: Dict[str, Any]) -> None:
        if path == "/api/preview":
            return self._send_json(self._preview(body))
        if path == "/api/apply":
            return self._send_json(self._apply(body))
        match = re.fullmatch(r"/api/history/(\d+)/undo", path)
        if match:
            return self._send_json(self._undo(int(match.group(1))))
        if path == "/api/mdcx/launch":
            try:
                launched = self.state.scrape.launch_gui()
            except MdcxError as error:
                raise ApiError(409, "mdcx_unavailable", str(error))
            return self._send_json({"result": launched})
        if path == "/api/scrape":
            codes = body.get("codes")
            if not isinstance(codes, list) or not codes or any(not isinstance(item, str) for item in codes):
                raise ApiError(400, "bad_request", "请输入要刮削的番号列表")
            sites = body.get("sites")
            if sites is not None:
                if isinstance(sites, str):
                    sites = [part for part in re.split(r"[\s,，、;；]+", sites) if part]
                if not isinstance(sites, list):
                    raise ApiError(400, "bad_request", "sites 必须是数组或逗号分隔的字符串")
            try:
                job = self.state.scrape.start(codes, sites)
            except MdcxUnavailable as error:
                status = self.state.scrape.status()
                raise ApiError(409, "mdcx_unavailable", str(error), {"status": status})
            except MdcxError as error:
                status = self.state.scrape.status()
                raise ApiError(409, "mdcx_error", str(error), {"status": status})
            except ValueError as error:
                raise ApiError(400, "bad_request", str(error))
            return self._send_json({"job": job})
        match = re.fullmatch(r"/api/scrape/jobs/([A-Za-z0-9_-]+)/cancel", path)
        if match:
            job = self.state.scrape.cancel(match.group(1))
            if job is None:
                raise ApiError(404, "not_found", "刮削任务不存在")
            return self._send_json({"job": job})
        if path == "/api/open-folder":
            target = body.get("path")
            if not isinstance(target, str) or not target.strip():
                raise ApiError(400, "bad_request", "缺少路径参数")
            _open_in_file_manager(target)
            return self._send_json({"ok": True})
        if path == "/api/test-name":
            name = body.get("name")
            if not isinstance(name, str) or not name.strip():
                raise ApiError(400, "bad_request", "请输入要测试的文件名")
            if len(name) > 512 or "\x00" in name:
                raise ApiError(400, "bad_request", "文件名过长或包含非法字符")
            outcome = rename_entry(
                name,
                self.state.store.get_options(),
                self.state.store.get_rules(),
                is_dir=bool(body.get("is_dir", False)),
            )
            return self._send_json({"result": outcome.to_dict()})
        if path == "/api/migrate":
            source = body.get("path")
            if not isinstance(source, str) or not source.strip():
                raise ApiError(400, "bad_request", "缺少旧项目目录")
            try:
                summary = migrate_module.import_legacy(
                    self.state.store, source, overwrite_settings=bool(body.get("overwrite_settings", False))
                )
            except migrate_module.MigrationError as exc:
                raise ApiError(400, "migration_failed", str(exc))
            return self._send_json(
                {
                    "summary": summary,
                    "settings": self.state.store.export_settings(),
                    "history": self._history_payload(),
                }
            )
        raise ApiError(404, "not_found", "接口不存在")

    def _parse_folder(self, value: Any) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ApiError(400, "bad_request", "请先选择文件夹")
        value = value.strip()
        if len(value) > 4096 or "\x00" in value:
            raise ApiError(400, "bad_path", "路径不合法")
        return value

    def _parse_scope(self, value: Any) -> Scope:
        try:
            return Scope.parse(value)
        except ValueError:
            raise ApiError(400, "bad_request", "scope 只能是 files 或 folders")

    def _parse_overrides(self, value: Any) -> Dict[str, str]:
        if value is None:
            return {}
        if not isinstance(value, dict):
            raise ApiError(400, "bad_request", "overrides 必须是对象")
        if len(value) > 20000:
            raise ApiError(400, "bad_request", "overrides 数量过多")
        result: Dict[str, str] = {}
        for key, item in value.items():
            if not isinstance(key, str) or not isinstance(item, str):
                raise ApiError(400, "bad_request", "overrides 的键和值必须是字符串")
            result[key] = item
        return result

    def _preview(self, body: Dict[str, Any]) -> Dict[str, Any]:
        store = self.state.store
        folder = self._parse_folder(body.get("folder"))
        scope = self._parse_scope(body.get("scope", store.get_setting("scope", "files")))
        recursive = bool(body.get("recursive", False))
        overrides = self._parse_overrides(body.get("overrides"))
        plan = build_plan(folder, scope, recursive, store.get_options(), store.get_rules(), overrides)
        store.set_setting("last_folder", plan.folder)
        store.set_setting("scope", plan.scope)
        store.set_setting("recursive", plan.recursive)
        return plan.to_dict()

    def _apply(self, body: Dict[str, Any]) -> Dict[str, Any]:
        store = self.state.store
        folder = self._parse_folder(body.get("folder"))
        scope = self._parse_scope(body.get("scope", "files"))
        recursive = bool(body.get("recursive", False))
        overrides = self._parse_overrides(body.get("overrides"))
        included = body.get("included")
        if not isinstance(included, list) or not included:
            raise ApiError(400, "bad_request", "没有选中的项目")
        if len(included) > 20000 or any(not isinstance(item, str) for item in included):
            raise ApiError(400, "bad_request", "included 参数不合法")
        result = apply_plan(
            folder,
            scope.value,
            recursive,
            store.get_options(),
            store.get_rules(),
            included,
            overrides,
            store,
        )
        fresh = build_plan(folder, scope, recursive, store.get_options(), store.get_rules())
        store.set_setting("last_folder", fresh.folder)
        return {"result": result, "plan": fresh.to_dict()}

    def _undo(self, batch_id: int) -> Dict[str, Any]:
        store = self.state.store
        batch = store.get_batch(batch_id)
        if batch is None:
            raise ApiError(404, "not_found", "历史批次不存在")
        result = undo_batch(store, batch_id)
        batch_after = store.get_batch(batch_id)
        fresh = None
        try:
            fresh = build_plan(batch.folder, batch.scope, batch.recursive, store.get_options(), store.get_rules()).to_dict()
        except Exception:  # noqa: BLE001 - the folder may have been moved/deleted
            fresh = None
        return {
            "result": result,
            "batch": batch_after.to_dict() if batch_after else None,
            "plan": fresh,
            "history": self._history_payload(),
        }

    # -- API: PUT / PATCH ---------------------------------------------------
    def _api_put_rules(self, body: Dict[str, Any]) -> None:
        raw = body.get("rules")
        if not isinstance(raw, list):
            raise ApiError(400, "bad_request", "rules 必须是数组")
        if len(raw) > 500:
            raise ApiError(400, "bad_request", "规则数量不能超过 500 条")
        cleaned = self.state.store.set_rules(normalize_custom_rules(raw))
        return self._send_json({"rules": [rule.to_dict() for rule in cleaned]})

    def _api_patch_settings(self, body: Dict[str, Any]) -> None:
        store = self.state.store
        if "options" in body:
            patch = body["options"]
            if not isinstance(patch, dict):
                raise ApiError(400, "bad_request", "options 必须是对象")
            merged = store.get_options().to_dict()
            for key in list(merged):
                if key in patch:
                    merged[key] = bool(patch[key])
            store.set_options(Options.from_dict(merged))
        if "scope" in body:
            store.set_setting("scope", self._parse_scope(body["scope"]).value)
        if "recursive" in body:
            store.set_setting("recursive", bool(body["recursive"]))
        if "last_folder" in body:
            if not isinstance(body["last_folder"], str):
                raise ApiError(400, "bad_request", "last_folder 必须是字符串")
            store.set_setting("last_folder", body["last_folder"][:4096])
        return self._send_json({"settings": store.export_settings(), "defaults": Options().to_dict()})

    def _api_patch_mdcx_config(self, body: Dict[str, Any]) -> None:
        store = self.state.store
        current = MdcxConfig.from_dict(store.get_setting("mdcx", {})).to_dict()
        for key in ("home", "python", "sites", "proxy", "timeout", "retries"):
            if key in body:
                current[key] = body[key]
        config = MdcxConfig.from_dict(current)
        store.set_setting("mdcx", config.to_dict())
        self.state.scrape.reset_bridge()
        status = self.state.scrape.status(force=True)
        return self._send_json({"config": config.to_dict(), "status": status})


def run_server(store: Store, host: str = "127.0.0.1", port: int = 0, open_browser: bool = True) -> int:
    """Run the local server until interrupted. Returns a process exit code."""

    httpd = create_server(store, host, port)
    actual_host, actual_port = httpd.server_address[0], httpd.server_address[1]
    url = f"http://{actual_host}:{actual_port}/"
    print("")
    print("  JAV Code Purifier 已启动")
    print(f"  在浏览器中打开: {url}")
    print("  数据全部保存在本机；按 Ctrl+C 停止服务。")
    print("")
    if open_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        print("\n正在停止…")
    finally:
        httpd.shutdown()
        httpd.server_close()
    return 0
