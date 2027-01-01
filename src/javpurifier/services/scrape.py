"""Background metadata scraping jobs backed by the optional MDCx bridge.

Jobs are intentionally kept in memory (the web process is a single-user local
application).  Scraped metadata itself is cached in SQLite by code so it
survives restarts and can be browsed offline.
"""

from __future__ import annotations

import copy
import json
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional

from ..integrations.mdcx import MdcxBridge, MdcxConfig, MdcxError, normalize_code
from ..storage.store import Store

MAX_CODES_PER_JOB = 30


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class ScrapeService:
    def __init__(self, store: Store, bridge_factory: Optional[Callable[[MdcxConfig], Any]] = None):
        self.store = store
        self._bridge_factory = bridge_factory or self._default_bridge
        self._lock = threading.RLock()
        self._jobs: Dict[str, Dict[str, Any]] = {}
        self._job_order: List[str] = []
        self._bridge: Any = None
        self._bridge_key: Optional[str] = None
        self.shared_bridge = bridge_factory is not None

    # ------------------------------------------------------------------ bridge
    def _default_bridge(self, config: MdcxConfig) -> MdcxBridge:
        return MdcxBridge(config, data_dir=self.store.db_path.parent)

    def _get_bridge(self, refresh_bridge: bool = False):
        config = MdcxConfig.from_dict(self.store.get_setting("mdcx", {}))
        if self.shared_bridge:
            if self._bridge is None or refresh_bridge:
                self._bridge = self._bridge_factory(config)
            return self._bridge
        key = json.dumps(config.to_dict(), sort_keys=True, ensure_ascii=False)
        if self._bridge is None or refresh_bridge or key != self._bridge_key:
            self._bridge = self._bridge_factory(config)
            self._bridge_key = key
        return self._bridge

    def reset_bridge(self) -> None:
        self._bridge = None
        self._bridge_key = None

    def launch_gui(self) -> Dict[str, Any]:
        """Open MDCx's own full desktop workbench (if configured)."""

        return self._get_bridge().launch_gui()

    def status(self, force: bool = False) -> Dict[str, Any]:
        bridge = self._get_bridge()
        try:
            return bridge.status(force=force)
        except Exception as error:  # noqa: BLE001 - external tool must never crash the API
            return {
                "available": False,
                "home": "",
                "python": "",
                "python_version": "",
                "sites": MdcxConfig.from_dict(self.store.get_setting("mdcx", {})).sites,
                "config": MdcxConfig.from_dict(self.store.get_setting("mdcx", {})).to_dict(),
                "error": f"检测 MDCx 时出错：{error}",
                "exe_only": False,
                "issues": [],
                "hints": [],
                "known_sites": [],
                "checked_at": _utc_now(),
            }

    # ------------------------------------------------------------------ jobs
    def start(self, codes: Iterable[Any], sites: Optional[Iterable[str]] = None) -> Dict[str, Any]:
        normalized: List[str] = []
        for value in codes:
            code = normalize_code(value)
            if code not in normalized:
                normalized.append(code)
        if not normalized:
            raise ValueError("请至少输入一个番号")
        if len(normalized) > MAX_CODES_PER_JOB:
            raise ValueError(f"一次最多刮削 {MAX_CODES_PER_JOB} 个番号，请分批进行")

        status = self.status()
        if not status.get("available"):
            raise MdcxError(status.get("error") or "MDCx 引擎不可用")

        job_id = uuid.uuid4().hex[:10]
        sites_list = list(sites) if sites else list(MdcxConfig.from_dict(self.store.get_setting("mdcx", {})).sites)
        job: Dict[str, Any] = {
            "id": job_id,
            "status": "queued",
            "codes": normalized,
            "sites": sites_list,
            "total": len(normalized),
            "completed": 0,
            "succeeded": 0,
            "failed": 0,
            "created_at": _utc_now(),
            "finished_at": None,
            "error": "",
            "cancel_requested": False,
            "items": [
                {"code": code, "status": "pending", "metadata": None, "error": "", "sites": []}
                for code in normalized
            ],
        }
        with self._lock:
            self._jobs[job_id] = job
            self._job_order.append(job_id)
            self._job_order = self._job_order[-50:]
        thread = threading.Thread(target=self._run_job, args=(job_id,), name=f"scrape-{job_id}", daemon=True)
        thread.start()
        return self.get(job_id) or {}

    def _update(self, job_id: str, **fields: Any) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is not None:
                job.update(fields)

    def _run_job(self, job_id: str) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return
            job["status"] = "running"
            codes = list(job["codes"])
            sites = list(job["sites"])

        bridge = self._get_bridge()
        for index, code in enumerate(codes):
            with self._lock:
                current = self._jobs.get(job_id)
                if current is None:
                    return
                if current.get("cancel_requested"):
                    current["status"] = "cancelled"
                    current["error"] = "任务已取消"
                    current["finished_at"] = _utc_now()
                    for item in current["items"]:
                        if item["status"] == "pending":
                            item["status"] = "cancelled"
                    return
                current["items"][index]["status"] = "running"

            item_update: Dict[str, Any] = {"status": "failed", "error": "", "sites": []}
            try:
                outcome = bridge.search(code, sites)
                item_update["sites"] = outcome.get("sites", [])
                metadata = outcome.get("metadata")
                if outcome.get("ok") and isinstance(metadata, dict):
                    self.store.save_metadata(code, metadata)
                    item_update = {
                        "status": "done",
                        "metadata": metadata,
                        "error": "",
                        "sites": outcome.get("sites", []),
                    }
                else:
                    item_update["error"] = outcome.get("error") or "未获取到元数据"
            except MdcxError as error:
                item_update["error"] = str(error)
            except Exception as error:  # noqa: BLE001 - report per-code failures in the job
                item_update["error"] = f"刮削出错：{error}"

            with self._lock:
                current = self._jobs.get(job_id)
                if current is None:
                    return
                current["items"][index].update(item_update)
                current["completed"] = index + 1
                if item_update["status"] == "done":
                    current["succeeded"] += 1
                else:
                    current["failed"] += 1
            # Be nice to the remote sites when several codes are queued.
            if index < len(codes) - 1:
                time.sleep(0.4)

        with self._lock:
            current = self._jobs.get(job_id)
            if current is None:
                return
            if current.get("cancel_requested"):
                current["status"] = "cancelled"
                current["error"] = "任务已取消"
            elif current["failed"] == 0:
                current["status"] = "done"
            elif current["succeeded"] > 0:
                current["status"] = "partial"
            else:
                current["status"] = "failed"
            current["finished_at"] = _utc_now()

    def get(self, job_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            job = self._jobs.get(job_id)
            return copy.deepcopy(job) if job is not None else None

    def list_jobs(self) -> List[Dict[str, Any]]:
        with self._lock:
            result = []
            for job_id in reversed(self._job_order[-20:]):
                job = self._jobs.get(job_id)
                if job is None:
                    continue
                result.append(
                    {
                        "id": job["id"],
                        "status": job["status"],
                        "codes": list(job["codes"]),
                        "sites": list(job["sites"]),
                        "total": job["total"],
                        "completed": job["completed"],
                        "succeeded": job["succeeded"],
                        "failed": job["failed"],
                        "created_at": job["created_at"],
                        "finished_at": job["finished_at"],
                        "error": job["error"],
                        "cancel_requested": job["cancel_requested"],
                    }
                )
            return result

    def cancel(self, job_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return None
            if job["status"] in ("queued", "running"):
                job["cancel_requested"] = True
                job["error"] = "正在取消…"
            return copy.deepcopy(job)

    # ------------------------------------------------------------------ cache
    def cached(self, limit: int = 200) -> List[Dict[str, Any]]:
        return self.store.list_metadata(limit=limit)

    def cache_count(self) -> int:
        return self.store.metadata_count()
