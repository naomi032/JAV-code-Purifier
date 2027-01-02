"""HTTP server for the SPA and JSON API.

Security model
--------------
* Bind to loopback by default. Docker / NAS deployments must explicitly pass
  a non-loopback --host (0.0.0.0). In that mode IP-literal ``Host`` headers
  are accepted, and additional DNS names must be allow-listed explicitly;
  arbitrary hostnames are still rejected to limit DNS rebinding.
* A random per-process token is embedded in the served HTML (as a meta tag)
  and must be sent in ``X-Purifier-Token`` for every ``/api/*`` request. It is
  never served from a standalone script URL that another page could include.
  This token is not user authentication: anyone who can load the page receives
  it. Remote deployments should stay on a trusted LAN / behind an authenticated
  reverse proxy or VPN.
* Static files are served from the package's ``static`` directory only.
* A restrictive Content-Security-Policy is sent with every response; the SPA
  makes no external network requests at all.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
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
from typing import Any, Dict, Iterable, List, Optional
from urllib.parse import parse_qs, unquote, urlsplit

from .. import APP_NAME, __version__
from .. import migrate as migrate_module
from ..core.models import Options, Scope, normalize_custom_rules
from ..core.planner import build_plan
from ..core.rules import rename_entry
from ..core.scanner import natural_key
from ..operations import OperationError, apply_plan, undo_batch
from ..paths import call_with_volume_retry, friendly_path_error, normalize_path
from ..scratch import service as scratch_service
from ..scratch.service import IMAGE_EXTENSIONS, VIDEO_EXTENSIONS
from ..storage.store import Store
from ..sync.engine import SyncError
from ..sync.service import SyncService, SyncWatcher

MAX_BODY_BYTES = 4 * 1024 * 1024
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def _normalize_host(value: str) -> str:
    """Return a lowercase hostname without brackets, port, or trailing dot."""

    host = str(value or "").strip().lower()
    if not host:
        return ""
    if host.startswith("["):
        host = host[1:].split("]", 1)[0]
    elif host.count(":") == 1:
        name, port = host.rsplit(":", 1)
        if port.isdigit():
            host = name
    return host.rstrip(".")


def _ip_address(host: str):
    try:
        return ipaddress.ip_address(host)
    except ValueError:
        return None


def is_loopback_host(host: str) -> bool:
    hostname = _normalize_host(host)
    if hostname in LOOPBACK_HOSTS:
        return True
    address = _ip_address(hostname)
    return bool(address is not None and address.is_loopback)


def normalize_allowed_hosts(values: Iterable[str]) -> set:
    allowed = set()
    for value in values or ():
        for part in str(value).split(","):
            hostname = _normalize_host(part)
            if hostname:
                allowed.add(hostname)
    return allowed

CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; media-src 'self'; font-src 'self'; connect-src 'self'; "
    "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
)

MEDIA_TICKET_TTL_SECONDS = 6 * 60 * 60
MEDIA_TYPES = {
    ".mp4": "video/mp4",
    ".m4v": "video/mp4",
    ".webm": "video/webm",
    ".mkv": "video/x-matroska",
    ".mov": "video/quicktime",
    ".ts": "video/mp2t",
    ".m2ts": "video/mp2t",
    ".wmv": "video/x-ms-wmv",
    ".avi": "video/x-msvideo",
    ".flv": "video/x-flv",
    ".ogv": "video/ogg",
    ".mpg": "video/mpeg",
    ".mpeg": "video/mpeg",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".bmp": "image/bmp",
}


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, extra: Optional[Dict[str, Any]] = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.extra = extra or {}


class ServerState:
    def __init__(
        self,
        store: Store,
        token: str,
        watch_sync: bool = True,
        allowed_hosts: Iterable[str] = (),
        allow_remote_ip_hosts: bool = False,
    ):
        self.store = store
        self.token = token
        self.allowed_hosts = normalize_allowed_hosts(allowed_hosts)
        self.allow_remote_ip_hosts = allow_remote_ip_hosts
        self.media_secret = secrets.token_bytes(32)
        self.static_dir = Path(__file__).resolve().parent / "static"
        self.sync_service = SyncService(store)
        self.sync_watcher: Optional[SyncWatcher] = None
        if watch_sync:
            try:
                poll_seconds = float(os.environ.get("JAVPURIFIER_SYNC_POLL_SECONDS", "5"))
            except ValueError:
                poll_seconds = 5.0
            self.sync_watcher = SyncWatcher(self.sync_service, poll_seconds=poll_seconds)
            self.sync_watcher.start()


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

    def server_close(self) -> None:
        watcher = getattr(self.state, "sync_watcher", None)
        if watcher is not None:
            watcher.stop()
        super().server_close()


def create_server(
    store: Store,
    host: str = "127.0.0.1",
    port: int = 0,
    *,
    watch_sync: bool = True,
    allowed_hosts: Iterable[str] = (),
) -> PurifierHTTPServer:
    bind_host = str(host or "").strip()
    if bind_host.startswith("[") and bind_host.endswith("]"):
        bind_host = bind_host[1:-1]
    bind_host = bind_host.lower()
    if bind_host not in LOOPBACK_HOSTS and _ip_address(bind_host) is None:
        raise ValueError("监听地址必须是 IP 地址或 localhost（例如 127.0.0.1 或 0.0.0.0）")
    state = ServerState(
        store,
        secrets.token_urlsafe(32),
        watch_sync=watch_sync,
        allowed_hosts=allowed_hosts,
        allow_remote_ip_hosts=not is_loopback_host(bind_host),
    )
    return PurifierHTTPServer((bind_host, int(port)), PurifierRequestHandler, state)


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
        hostname = _normalize_host(host_header)
        if not hostname:
            return False
        if is_loopback_host(hostname):
            return True
        if hostname in self.state.allowed_hosts:
            return True
        return bool(self.state.allow_remote_ip_hosts and _ip_address(hostname) is not None)

    def _require_token(self) -> None:
        provided = self.headers.get("X-Purifier-Token") or ""
        if not hmac.compare_digest(provided, self.state.token):
            raise ApiError(403, "forbidden", "会话令牌无效或已过期，请刷新页面后重试")

    def _make_media_ticket(self, path_value: str) -> str:
        """Create a short-lived signed URL usable by <img>/<video> elements.

        Media elements cannot attach the API's custom header, so previews get
        a signed URL instead.  The URL only authorizes the exact file path
        that the scanner chose, never an arbitrary directory endpoint.
        """

        payload = {
            "p": str(path_value),
            "e": int(time.time()) + MEDIA_TICKET_TTL_SECONDS,
        }
        body = _b64url(
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        )
        signature = _b64url(
            hmac.new(self.state.media_secret, body.encode("ascii"), hashlib.sha256).digest()
        )
        return f"/media/{body}.{signature}"

    def _attach_scratch_media(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        for item in payload.get("items", []) or []:
            for field in ("poster", "video"):
                media = item.get(field)
                if isinstance(media, dict) and isinstance(media.get("path"), str):
                    media["url"] = self._make_media_ticket(media["path"])
        return payload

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
                raise ApiError(403, "bad_host", "Host 不在允许列表中（仅允许回环地址、IP 字面量或显式白名单域名）")
            self._dispatch(method)
        except ApiError as error:
            self._send_api_error(error)
        except SyncError as error:
            self._send_api_error(ApiError(error.status, error.code, error.message, error.extra))
        except OperationError as error:
            if error.code in {
                "not_latest",
                "exists",
                "actor_category_conflict",
                "alias_conflict",
                "already_undone",
            }:
                status = 409
            elif error.code == "not_found":
                status = 404
            else:
                status = 400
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
            if path.startswith("/media/"):
                return self._serve_media(path[len("/media/"):])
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
            match = re.fullmatch(r"/api/sync/mappings/(\d+)", path)
            if method == "PATCH" and match:
                return self._api_patch_sync_mapping(int(match.group(1)), body)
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

    # -- signed media files --------------------------------------------------
    def _media_payload(self, token: str) -> Dict[str, Any]:
        if "." not in token:
            raise ApiError(403, "media_ticket", "预览链接无效")
        body, signature = token.rsplit(".", 1)
        expected = _b64url(
            hmac.new(self.state.media_secret, body.encode("ascii", "ignore"), hashlib.sha256).digest()
        )
        if not hmac.compare_digest(signature, expected):
            raise ApiError(403, "media_ticket", "预览链接无效或已过期")
        try:
            payload = json.loads(_b64url_decode(body).decode("utf-8"))
        except Exception:
            raise ApiError(403, "media_ticket", "预览链接无效")
        if not isinstance(payload, dict) or not isinstance(payload.get("p"), str):
            raise ApiError(403, "media_ticket", "预览链接无效")
        if int(payload.get("e") or 0) < int(time.time()):
            raise ApiError(403, "media_ticket", "预览链接已过期，请重新扫描")
        return payload

    def _serve_media(self, token: str) -> None:
        payload = self._media_payload(token)
        candidate = normalize_path(payload["p"])
        extension = candidate.suffix.lower()
        if extension not in VIDEO_EXTENSIONS and extension not in IMAGE_EXTENSIONS:
            raise ApiError(403, "media_ticket", "该文件类型不支持预览")
        if not candidate.is_file():
            raise ApiError(404, "not_found", "预览文件不存在")

        content_type = MEDIA_TYPES.get(extension) or mimetypes.guess_type(str(candidate))[0] or "application/octet-stream"
        try:
            handle = candidate.open("rb")
        except FileNotFoundError:
            raise ApiError(404, "not_found", "预览文件不存在")
        with handle:
            size = os.fstat(handle.fileno()).st_size
            range_header = (self.headers.get("Range") or "").strip()
            start, end = 0, size - 1
            status = 200
            if range_header:
                match = re.fullmatch(r"bytes=(\d*)-(\d*)", range_header)
                if not match or (not match.group(1) and not match.group(2)) or size <= 0:
                    self._send_range_not_satisfiable(size, content_type)
                    return
                if match.group(1):
                    start = int(match.group(1))
                    end = int(match.group(2)) if match.group(2) else size - 1
                else:
                    suffix_length = int(match.group(2))
                    if suffix_length <= 0:
                        self._send_range_not_satisfiable(size, content_type)
                        return
                    start = max(0, size - suffix_length)
                    end = size - 1
                if start > end or start >= size:
                    self._send_range_not_satisfiable(size, content_type)
                    return
                end = min(end, size - 1)
                status = 206
            length = max(0, end - start + 1)
            self.send_response(status)
            self._send_common_headers()
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(length))
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Cache-Control", "private, max-age=3600, no-transform")
            if status == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            if self.command == "HEAD" or length <= 0:
                return
            handle.seek(start)
            remaining = length
            try:
                while remaining > 0:
                    chunk = handle.read(min(64 * 1024, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                # Browsers routinely abort range requests when seeking; this is
                # not an application failure.
                return

    def _send_range_not_satisfiable(self, size: int, content_type: str) -> None:
        self.send_response(416)
        self._send_common_headers()
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", "0")
        self.send_header("Content-Range", f"bytes */{size}")
        self.send_header("Accept-Ranges", "bytes")
        self.end_headers()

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
        match = re.fullmatch(r"/api/history/(\d+)", path)
        if match:
            batch = store.get_batch(int(match.group(1)))
            if batch is None:
                raise ApiError(404, "not_found", "历史批次不存在")
            payload = batch.to_dict()
            payload["can_undo"] = self._latest_pending_id() == batch.id
            return self._send_json({"batch": payload})
        if path == "/api/scratch/state":
            return self._send_json(scratch_service.get_state(store))
        if path == "/api/sync/state":
            return self._send_json(
                self.state.sync_service.get_state(self.state.sync_watcher)
            )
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
            entry_ids = body.get("entry_ids") if isinstance(body, dict) else None
            if entry_ids is not None:
                if (
                    not isinstance(entry_ids, list)
                    or not entry_ids
                    or len(entry_ids) > 10000
                    or any(not isinstance(item, int) or isinstance(item, bool) for item in entry_ids)
                ):
                    raise ApiError(400, "bad_request", "entry_ids 必须是条目编号数组")
            return self._send_json(self._undo(int(match.group(1)), entry_ids))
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
        if path == "/api/scratch/config":
            return self._send_json(scratch_service.configure(self.state.store, body))
        if path == "/api/scratch/scan":
            payload = scratch_service.scan(self.state.store)
            return self._send_json(self._attach_scratch_media(payload))
        if path == "/api/scratch/organize":
            payload = scratch_service.organize(
                self.state.store, body.get("source"), body.get("actor"), body.get("category")
            )
            return self._send_json(payload)
        match = re.fullmatch(r"/api/scratch/moves/(\d+)/undo", path)
        if match:
            return self._send_json(scratch_service.undo_move(self.state.store, int(match.group(1))))
        if path == "/api/scratch/aliases":
            payload = scratch_service.add_alias(
                self.state.store, body.get("actor"), body.get("alias"), body.get("category")
            )
            return self._send_json(payload)
        if path == "/api/scratch/aliases/remove":
            payload = scratch_service.remove_alias(
                self.state.store, body.get("actor"), body.get("alias")
            )
            return self._send_json(payload)
        if path == "/api/scratch/categories":
            return self._send_json(scratch_service.add_category(self.state.store, body.get("name")))
        if path == "/api/scratch/settings":
            return self._send_json(scratch_service.update_settings(self.state.store, body))
        if path == "/api/sync/mappings":
            mapping = self.state.sync_service.add_mapping(body)
            self._wake_sync_watcher()
            return self._send_json(
                {"mapping": mapping, "state": self.state.sync_service.get_state(self.state.sync_watcher)}
            )
        match = re.fullmatch(r"/api/sync/mappings/(\d+)/delete", path)
        if match:
            self.state.sync_service.delete_mapping(int(match.group(1)))
            self._wake_sync_watcher()
            return self._send_json(
                {"deleted": True, "state": self.state.sync_service.get_state(self.state.sync_watcher)}
            )
        match = re.fullmatch(r"/api/sync/mappings/(\d+)/plan", path)
        if match:
            plan = self.state.sync_service.plan(int(match.group(1)))
            return self._send_json({"plan": plan, "state": self.state.sync_service.get_state(self.state.sync_watcher)})
        match = re.fullmatch(r"/api/sync/mappings/(\d+)/run", path)
        if match:
            outcome = self.state.sync_service.run(
                int(match.group(1)),
                trigger="manual",
                confirm_empty_source=bool(body.get("confirm_empty_source", False)),
            )
            self._wake_sync_watcher()
            outcome["state"] = self.state.sync_service.get_state(self.state.sync_watcher)
            return self._send_json(outcome)
        if path == "/api/sync/notify":
            mapping_id = body.get("mapping_id")
            if mapping_id is None:
                raise ApiError(400, "bad_request", "缺少 mapping_id")
            outcome = self.state.sync_service.notify(mapping_id)
            self._wake_sync_watcher()
            outcome["state"] = self.state.sync_service.get_state(self.state.sync_watcher)
            return self._send_json(outcome)
        raise ApiError(404, "not_found", "接口不存在")

    def _wake_sync_watcher(self) -> None:
        watcher = self.state.sync_watcher
        if watcher is not None:
            watcher.wake()

    def _api_patch_sync_mapping(self, mapping_id: int, body: Dict[str, Any]) -> None:
        mapping = self.state.sync_service.update_mapping(mapping_id, body)
        self._wake_sync_watcher()
        return self._send_json(
            {"mapping": mapping, "state": self.state.sync_service.get_state(self.state.sync_watcher)}
        )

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

    def _undo(self, batch_id: int, entry_ids: Optional[List[int]] = None) -> Dict[str, Any]:
        store = self.state.store
        batch = store.get_batch(batch_id)
        if batch is None:
            raise ApiError(404, "not_found", "历史批次不存在")
        result = undo_batch(store, batch_id, entry_ids)
        batch_after = store.get_batch(batch_id)
        batch_payload = batch_after.to_dict() if batch_after else None
        if batch_payload is not None:
            batch_payload["can_undo"] = batch_after.id == self._latest_pending_id()
        fresh = None
        try:
            fresh = build_plan(batch.folder, batch.scope, batch.recursive, store.get_options(), store.get_rules()).to_dict()
        except Exception:  # noqa: BLE001 - the folder may have been moved/deleted
            fresh = None
        return {
            "result": result,
            "batch": batch_payload,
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

def run_server(
    store: Store,
    host: str = "127.0.0.1",
    port: int = 0,
    open_browser: bool = True,
    allowed_hosts: Iterable[str] = (),
) -> int:
    """Run the server until interrupted. Returns a process exit code."""

    httpd = create_server(store, host, port, allowed_hosts=allowed_hosts)
    actual_host, actual_port = httpd.server_address[0], httpd.server_address[1]
    display_host = "127.0.0.1" if actual_host in {"0.0.0.0", "::"} else actual_host
    if ":" in display_host and not display_host.startswith("["):
        display_host = f"[{display_host}]"
    url = f"http://{display_host}:{actual_port}/"
    print("")
    print("  JAV Code Purifier 已启动")
    print(f"  在浏览器中打开: {url}")
    print("  数据全部保存在本机；按 Ctrl+C 停止服务。")
    if not is_loopback_host(host):
        print("  提示: 服务正在监听网络地址；请仅在可信局域网使用，或放在带认证的反向代理 / VPN 后面。")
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
