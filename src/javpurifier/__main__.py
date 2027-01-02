"""Command line interface.

Run without arguments to start the local web app. Subcommands cover headless
workflows (``plan`` / ``apply`` / ``undo`` / ``history``), the native PyQt5 GUI
(``gui``) and one-shot migration of v1 data files (``migrate``).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from typing import List, Optional

from . import __version__
from . import migrate as migrate_module
from .core.models import Options, Scope
from .core.planner import build_plan
from .operations import OperationError, apply_plan, undo_batch
from .paths import call_with_volume_retry, default_db_path, friendly_path_error, normalize_path
from .scratch import service as scratch_service
from .storage.store import Store
from .sync.engine import SyncError
from .sync.service import SyncService
from .web.server import run_server

STATUS_LABELS = {
    "ok": "重命名",
    "conflict": "冲突",
    "invalid": "无效",
    "unchanged": "未变",
}


def _store() -> Store:
    return Store(default_db_path())


def _local_time(value: str) -> str:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed.astimezone().strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return value


def _print_plan(plan) -> None:
    counts = plan.counts()
    scope_text = "文件" if plan.scope == "files" else "文件夹"
    recursive_text = "，包含子文件夹" if plan.recursive else ""
    print(f"文件夹: {plan.folder}")
    print(f"范围: {scope_text}{recursive_text}")
    print(
        f"共 {counts['total']} 项：可重命名 {counts['ok']}，"
        f"冲突 {counts['conflict']}，无效 {counts['invalid']}，未变化 {counts['unchanged']}"
    )
    if plan.truncated:
        print("提示: 项目超过 5000 项，仅显示前 5000 项，请选择更具体的文件夹。")
    for row in plan.rows:
        if row.status == "ok":
            extra = "（仅大小写变化）" if row.case_only else ""
            print(f"  [重命名] {row.id}  ->  {row.target}{extra}")
        elif row.status == "conflict":
            print(f"  [冲突]   {row.id}  ->  {row.target}  ({row.reason})")
        elif row.status == "invalid":
            print(f"  [无效]   {row.id}  ->  {row.target}  ({row.reason})")
    print("")


def _print_apply_result(result) -> int:
    print(f"完成：成功 {result['renamed']} 项，失败 {len(result['failed'])} 项，跳过 {len(result['skipped'])} 项。")
    if result["batch_id"]:
        print(f"历史批次 #{result['batch_id']} 已记录，可使用 `javpurifier undo` 撤销。")
    for item in result["failed"]:
        print(f"  失败: {item.get('name') or item.get('source')} -> {item.get('target', '')}  {item.get('error', '')}")
    return 1 if result["failed"] else 0


def _print_history(batches) -> None:
    if not batches:
        print("还没有重命名历史。")
        return
    status_labels = {
        "applied": "已应用",
        "undone": "已撤销",
        "partially_undone": "部分撤销",
        "archived": "旧版存档",
    }
    for batch in batches:
        status = status_labels.get(batch.status, batch.status)
        print(
            f"#{batch.id}  {_local_time(batch.created_at)}  [{status}]  "
            f"{batch.folder}  ({batch.total} 项" + (f"，失败 {batch.failed}" if batch.failed else "") + ")"
        )
        if batch.note:
            print(f"    备注: {batch.note}")
        for entry in batch.entries[:10]:
            state = "↩" if entry["state"] == "reverted" else "→"
            print(f"    [{entry['id']}] {entry['source_rel']}  {state}  {entry['target_rel']}")
        if len(batch.entries) > 10:
            print(f"    … 其余 {len(batch.entries) - 10} 项")
    print("")


def _print_scratch_scan(result) -> None:
    counts = result.get("counts", {})
    labels = {
        "ready": "已识别",
        "needs_category": "首次归类",
        "review": "需确认",
        "unresolved": "难以归类",
    }
    print(
        f"待归类作品 {result.get('total', 0)} 部：已识别 {counts.get('ready', 0)}，"
        f"首次归类 {counts.get('needs_category', 0)}，需确认 {counts.get('review', 0)}，"
        f"难以归类 {counts.get('unresolved', 0)}"
    )
    if result.get("truncated"):
        print("提示: 作品超过 500 部，仅显示前 500 部。")
    for item in result.get("items", []):
        status = labels.get(item.get("status"), item.get("status", ""))
        actor = item.get("actor") or "（未识别）"
        category = item.get("category") or "（待选择大类）"
        print(f"  [{status}] {item.get('folder')}")
        print(f"           演员: {actor}  ·  大类: {category}  ·  番号: {item.get('code') or '—'}")
        for candidate in (item.get("candidates") or [])[:3]:
            extra = "精确" if candidate.get("score", 0) >= 0.95 else "相近"
            print(f"           候选: {candidate.get('name')}（{extra}，匹配 {candidate.get('matched', '')}）")
    if not result.get("items"):
        print("没有发现包含顶层视频的待归类作品文件夹。")
    print("")


def _run_scratch(store: Store, args) -> int:
    action = getattr(args, "scratch_command", None) or "scan"
    if action == "scan":
        library = getattr(args, "library", None)
        inboxes = getattr(args, "inbox", None)
        if library or inboxes:
            if not library or not inboxes:
                print("错误: --library 与 --inbox 需要同时提供。", file=sys.stderr)
                return 2
            scratch_service.configure(store, {"library_root": library, "inbox_paths": inboxes})
        result = scratch_service.scan(store)
        if getattr(args, "json", False):
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            _print_scratch_scan(result)
        return 0
    if action == "move":
        settings = scratch_service.get_settings(store)
        if not settings["library_root"] or not settings["inbox_paths"]:
            print("错误: 请先运行 `javpurifier scratch scan --library ... --inbox ...` 设置目录。", file=sys.stderr)
            return 2
        if not args.yes:
            if not sys.stdin.isatty():
                print("非交互模式下请追加 --yes 确认移动。", file=sys.stderr)
                return 2
            answer = input(
                f"确认将「{args.source}」归入「{args.category} / {args.actor}」？[y/N] "
            ).strip().lower()
            if answer not in {"y", "yes"}:
                print("已取消。")
                return 1
        result = scratch_service.organize(store, args.source, args.actor, args.category)
        if getattr(args, "json", False):
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            move = result["move"]
            print(f"已移动: {move['source']}  ->  {move['destination']}")
            print(f"归类记录 #{move['id']} 已保存，可使用 `javpurifier scratch undo --move {move['id']}` 撤销。")
        return 0
    if action == "undo":
        result = scratch_service.undo_move(store, args.move)
        if getattr(args, "json", False):
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            move = result["move"]
            print(f"归类记录 #{move['id']} 已撤销，作品已回到: {move['source']}")
        return 0
    if action == "alias":
        result = scratch_service.add_alias(store, args.actor, args.alias, args.category)
        if getattr(args, "json", False):
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            print(f"已为演员「{result['actor']['name']}」保存别名「{args.alias}」。")
        return 0
    print("错误: 未知的 scratch 子命令。", file=sys.stderr)
    return 2


def _print_sync_plan(plan) -> None:
    counts = plan.get("counts", {})
    planned_writes = (
        counts.get("copy_create", 0)
        + counts.get("copy_update", 0)
        + counts.get("strm_create", 0)
        + counts.get("strm_update", 0)
    )
    print(f"源目录: {plan.get('source')}")
    print(f"目标目录: {plan.get('target')}")
    print(f"源快照: {plan.get('source_hash', '')[:16]}…")
    print(
        f"将新建目录 {counts.get('dirs_create', 0)}，写文件 {planned_writes}，"
        f"回收旧路径 {counts.get('conflict_roots', 0) + counts.get('cleanup_roots', 0)}"
    )
    if plan.get("empty_source_blocked"):
        print("警告: 源目录没有文件但目标仍有内容，自动同步会跳过；手动执行需确认空源。")
    for write in plan.get("writes", [])[:20]:
        print(f"  [{'新建' if write['action'] == 'create' else '更新'}] {write['target']}  ({write['kind']})")
    if len(plan.get("writes", [])) > 20:
        print(f"  … 其余写入 {len(plan['writes']) - 20} 项")
    removals = plan.get("removals", [])
    for removal in removals[:20]:
        reason = "冲突" if removal["reason"] == "conflict" else "回收到回收站"
        print(f"  [{reason}] {removal['path']}")
    if len(removals) > 20:
        print(f"  … 其余回收 {len(removals) - 20} 项")
    print("")


def _print_sync_state(state) -> None:
    mappings = state.get("mappings", [])
    if not mappings:
        print("还没有同步映射。使用 `javpurifier sync add --source ... --target ...` 创建。")
        return
    for mapping in mappings:
        flags = []
        flags.append("自动" if mapping["auto_sync"] else "手动")
        flags.append("启用" if mapping["enabled"] else "停用")
        print(
            f"#{mapping['id']} [{mapping['status']}] {mapping['name']}  "
            f"({', '.join(flags)}, 稳定 {mapping['settle_seconds']}s)"
        )
        print(f"    源: {mapping['source_path']}")
        print(f"    目标: {mapping['target_path']}")
        if mapping["last_sync_at"]:
            print(f"    最近同步: {_local_time(mapping['last_sync_at'])}")
        if mapping["last_error"]:
            print(f"    最近错误: {mapping['last_error']}")
    runs = state.get("runs", [])
    if runs:
        print("")
        print("最近运行:")
        for run in runs[:10]:
            print(
                f"  #{run['id']} 映射 #{run['mapping_id']}  [{run['status']}]  "
                f"{run['trigger']}  {_local_time(run['started_at'])}"
                + (f"  错误: {run['error']}" if run["error"] else "")
            )
    print("")


def _run_sync(store: Store, args) -> int:
    service = SyncService(store)
    action = getattr(args, "sync_command", None) or "list"
    if action == "list":
        state = service.get_state()
        if getattr(args, "json", False):
            print(json.dumps(state, ensure_ascii=False, indent=2))
        else:
            _print_sync_state(state)
        return 0
    if action == "add":
        mapping = service.add_mapping(
            {
                "name": getattr(args, "name", "") or "",
                "source_path": args.source,
                "target_path": args.target,
                "settle_seconds": args.settle,
                "auto_sync": args.auto,
                "enabled": args.enabled,
            }
        )
        if getattr(args, "json", False):
            print(json.dumps(mapping, ensure_ascii=False, indent=2))
        else:
            print(f"已添加同步映射 #{mapping['id']}: {mapping['name']}")
            print("首次使用请先运行 `javpurifier sync run <id> --yes` 建立基线，之后自动同步才会生效。")
        return 0
    if action == "set":
        fields = {}
        for key in ("name",):
            if getattr(args, key, None) is not None:
                fields[key] = getattr(args, key)
        if getattr(args, "settle", None) is not None:
            fields["settle_seconds"] = args.settle
        if getattr(args, "auto", None) is not None:
            fields["auto_sync"] = args.auto
        if getattr(args, "enabled", None) is not None:
            fields["enabled"] = args.enabled
        mapping = service.update_mapping(args.mapping_id, fields)
        if getattr(args, "json", False):
            print(json.dumps(mapping, ensure_ascii=False, indent=2))
        else:
            print(f"已更新同步映射 #{mapping['id']}")
        return 0
    if action == "preview":
        plan = service.plan(args.mapping_id)
        if getattr(args, "json", False):
            print(json.dumps(plan, ensure_ascii=False, indent=2))
        else:
            _print_sync_plan(plan)
        return 0
    if action == "remove":
        service.delete_mapping(args.mapping_id)
        print(f"已删除同步映射 #{args.mapping_id}（目标目录内容不会被删除）")
        return 0
    if action in {"run", "notify"}:
        mapping_id = args.mapping_id
        if action == "run" and not getattr(args, "yes", False):
            if not sys.stdin.isatty():
                print("非交互模式下请追加 --yes 确认执行同步。", file=sys.stderr)
                return 2
            answer = input(f"确认同步映射 #{mapping_id} 吗？[y/N] ").strip().lower()
            if answer not in {"y", "yes"}:
                print("已取消。")
                return 1
        if action == "notify":
            outcome = service.notify(mapping_id)
        else:
            outcome = service.run(
                mapping_id,
                trigger="manual",
                confirm_empty_source=bool(getattr(args, "confirm_empty_source", False)),
            )
        if getattr(args, "json", False):
            print(json.dumps(outcome, ensure_ascii=False, indent=2))
        else:
            result = outcome["result"]
            if result["status"] == "blocked":
                print(f"同步被阻止: {result.get('message', '')}")
                print("如确认源目录为空，可使用 `--confirm-empty-source` 手动强制执行。")
            elif result["status"] == "succeeded":
                trashed = len(result.get("trashed_roots", []))
                print(f"同步完成: 写入 {result.get('writes', 0)} 项，回收 {trashed} 个旧路径。")
                if result.get("trash_run"):
                    print(f"回收站批次: {result['trash_run']}")
            else:
                print(f"同步结果: {result}")
        return 0 if outcome["result"]["status"] == "succeeded" else 1 if outcome["result"]["status"] != "blocked" else 2
    print("错误: 未知的 sync 子命令。", file=sys.stderr)
    return 2


def _build_common(subparser: argparse.ArgumentParser) -> None:
    subparser.add_argument("--scope", choices=["files", "folders"], default=None, help="整理文件或文件夹（默认使用上次选择）")
    subparser.add_argument(
        "--recursive", action=argparse.BooleanOptionalAction, default=None, help="是否包含子文件夹中的文件"
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="javpurifier",
        description="JAV Code Purifier — 本地优先的媒体文件名整理器",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command")

    serve = sub.add_parser("serve", help="启动本地 Web 界面（默认命令）")
    serve.add_argument("--port", type=int, default=0, help="端口，0 表示自动选择空闲端口")
    serve.add_argument(
        "--host",
        default=None,
        help="监听地址（默认 127.0.0.1；Docker 内使用 0.0.0.0；也可用 JAVPURIFIER_HOST）",
    )
    serve.add_argument(
        "--allow-host",
        action="append",
        default=[],
        metavar="HOSTNAME",
        help="额外允许访问的 Host 主机名，可重复；也可用 JAVPURIFIER_ALLOWED_HOSTS（逗号分隔）",
    )
    serve.add_argument("--no-browser", action="store_true", help="启动后不自动打开浏览器")
    serve.add_argument(
        "--folder",
        default=None,
        help="设置默认整理的文件夹并记住它（例如 --folder \"L:\\115\\集散\"）；下次启动会自动打开",
    )

    plan = sub.add_parser("plan", help="预览重命名计划（不会修改文件）")
    plan.add_argument("folder")
    _build_common(plan)
    plan.add_argument("--json", action="store_true", help="输出 JSON")

    apply_cmd = sub.add_parser("apply", help="应用重命名（只处理可安全重命名的项目）")
    apply_cmd.add_argument("folder")
    _build_common(apply_cmd)
    apply_cmd.add_argument("--yes", "-y", action="store_true", help="跳过确认")
    apply_cmd.add_argument("--json", action="store_true", help="输出 JSON")

    undo = sub.add_parser("undo", help="撤销最近一次重命名批次")
    undo.add_argument("--batch", type=int, default=None, help="指定批次 id（必须是最近未撤销的批次）")
    undo.add_argument(
        "--entry",
        type=int,
        action="append",
        dest="entries",
        default=None,
        help="只撤销指定条目 id，可重复使用；不指定时撤销整批",
    )
    undo.add_argument("--json", action="store_true", help="输出 JSON")

    history = sub.add_parser("history", help="查看重命名历史")
    history.add_argument("--limit", type=int, default=20)
    history.add_argument("--json", action="store_true", help="输出 JSON")

    migrate = sub.add_parser("migrate", help="导入旧版 v1 的设置、规则与历史（历史仅存档）")
    migrate.add_argument("legacy_dir", help="包含 config.ini / state.json / history.json 等文件的目录")
    migrate.add_argument("--overwrite-settings", action="store_true", help="覆盖当前设置与自定义规则")
    migrate.add_argument("--json", action="store_true", help="输出 JSON")

    scratch = sub.add_parser("scratch", help="演员归类：扫描待归类目录，识别演员并安全移动作品文件夹")
    scratch_sub = scratch.add_subparsers(dest="scratch_command")
    scratch_scan = scratch_sub.add_parser("scan", help="扫描待归类目录并预览演员识别结果")
    scratch_scan.add_argument("--library", default=None, help="素材库根目录，例如 L:\\115\\cloud\\verified")
    scratch_scan.add_argument("--inbox", action="append", default=None, help="待归类目录，可重复指定")
    scratch_scan.add_argument("--json", action="store_true")
    scratch_move = scratch_sub.add_parser("move", help="将一部作品移动到指定演员 / 大类")
    scratch_move.add_argument("source", help="待归类目录中的作品文件夹")
    scratch_move.add_argument("--actor", required=True)
    scratch_move.add_argument("--category", required=True)
    scratch_move.add_argument("--yes", "-y", action="store_true", help="跳过确认")
    scratch_move.add_argument("--json", action="store_true")
    scratch_undo = scratch_sub.add_parser("undo", help="单独撤销一条归类移动")
    scratch_undo.add_argument("--move", type=int, required=True, help="归类记录编号")
    scratch_undo.add_argument("--json", action="store_true")
    scratch_alias = scratch_sub.add_parser("alias", help="为演员添加识别别名")
    scratch_alias.add_argument("actor")
    scratch_alias.add_argument("alias")
    scratch_alias.add_argument("--category", default=None)
    scratch_alias.add_argument("--json", action="store_true")

    sync = sub.add_parser("sync", help="MDCx 源目录 → .strm 目标目录同步；列出映射")
    sync_sub = sync.add_subparsers(dest="sync_command")
    sync_list = sync_sub.add_parser("list", help="列出同步映射与最近运行")
    sync_list.add_argument("--json", action="store_true")
    sync_add = sync_sub.add_parser("add", help="添加源 → .strm 目标映射")
    sync_add.add_argument("--name", default="")
    sync_add.add_argument("--source", required=True, help="MDCx 处理后的源目录")
    sync_add.add_argument("--target", required=True, help=".strm 目标根目录")
    sync_add.add_argument("--settle", type=int, default=20, help="自动同步前的文件稳定等待秒数（默认 20）")
    sync_add.add_argument("--auto", action=argparse.BooleanOptionalAction, default=True)
    sync_add.add_argument("--enabled", action=argparse.BooleanOptionalAction, default=True)
    sync_add.add_argument("--json", action="store_true")
    sync_set = sync_sub.add_parser("set", help="修改已有映射")
    sync_set.add_argument("mapping_id", type=int)
    sync_set.add_argument("--name", default=None)
    sync_set.add_argument("--settle", type=int, default=None)
    sync_set.add_argument("--auto", action=argparse.BooleanOptionalAction, default=None)
    sync_set.add_argument("--enabled", action=argparse.BooleanOptionalAction, default=None)
    sync_set.add_argument("--json", action="store_true")
    sync_preview = sync_sub.add_parser("preview", help="只读预览同步计划（不会修改目标）")
    sync_preview.add_argument("mapping_id", type=int)
    sync_preview.add_argument("--json", action="store_true")
    sync_run = sync_sub.add_parser("run", help="立即执行一次手动同步")
    sync_run.add_argument("mapping_id", type=int)
    sync_run.add_argument("--yes", "-y", action="store_true", help="跳过确认")
    sync_run.add_argument("--confirm-empty-source", action="store_true", help="源目录为空时仍确认清理目标")
    sync_run.add_argument("--json", action="store_true")
    sync_notify = sync_sub.add_parser("notify", help="MDCx 任务结束钩子：立即触发一次同步")
    sync_notify.add_argument("mapping_id", type=int)
    sync_notify.add_argument("--json", action="store_true")
    sync_remove = sync_sub.add_parser("remove", help="删除映射配置（不删除目标内容）")
    sync_remove.add_argument("mapping_id", type=int)

    sub.add_parser("gui", help="启动 PyQt5 原生桌面界面（需要 PyQt5）")

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    command = args.command or "serve"

    if command == "gui":
        try:
            from .gui.app import main as gui_main
        except ImportError as error:
            print(
                "无法启动桌面界面：需要安装 PyQt5（pip install PyQt5），并使用装有它的 Python 运行；"
                f"也可以继续使用 Web 界面。详情：{error}",
                file=sys.stderr,
            )
            return 1
        return gui_main([])

    if command == "serve":
        store = _store()
        folder_arg = getattr(args, "folder", None)
        if folder_arg:
            candidate = normalize_path(folder_arg)
            try:
                # Touch the directory once (with brief retry for CloudDrive /
                # network mounts) so an unusable default is reported clearly.
                with call_with_volume_retry(lambda: os.scandir(candidate)) as iterator:
                    next(iterator, None)
            except OSError as error:
                print(f"无法设置默认文件夹：{friendly_path_error(error, candidate)}", file=sys.stderr)
                return 1
            store.set_setting("last_folder", str(candidate))
            print(f"默认文件夹已设置为：{candidate}")
        host = getattr(args, "host", None) or os.environ.get("JAVPURIFIER_HOST") or "127.0.0.1"
        allowed_hosts = list(getattr(args, "allow_host", []) or [])
        env_allowed_hosts = os.environ.get("JAVPURIFIER_ALLOWED_HOSTS", "")
        allowed_hosts.extend(part.strip() for part in env_allowed_hosts.split(",") if part.strip())
        return run_server(
            store,
            host=host,
            port=getattr(args, "port", 0),
            open_browser=not getattr(args, "no_browser", False),
            allowed_hosts=allowed_hosts,
        )

    store = _store()
    try:
        if command == "sync":
            return _run_sync(store, args)
        if command == "scratch":
            return _run_scratch(store, args)
        if command == "plan":
            scope = Scope.parse(args.scope) if args.scope else Scope.parse(store.get_setting("scope", "files"))
            recursive = args.recursive if args.recursive is not None else bool(store.get_setting("recursive", False))
            plan = build_plan(args.folder, scope, recursive, store.get_options(), store.get_rules())
            if args.json:
                print(json.dumps(plan.to_dict(), ensure_ascii=False, indent=2))
            else:
                _print_plan(plan)
            return 0

        if command == "apply":
            scope = Scope.parse(args.scope) if args.scope else Scope.parse(store.get_setting("scope", "files"))
            recursive = args.recursive if args.recursive is not None else bool(store.get_setting("recursive", False))
            plan = build_plan(args.folder, scope, recursive, store.get_options(), store.get_rules())
            ok_ids = [row.id for row in plan.rows if row.status == "ok"]
            if not args.json:
                _print_plan(plan)
            if not ok_ids:
                print("没有可以安全重命名的项目。冲突项可先重命名冲突文件，或使用 Web 界面手动改名。")
                return 0
            if not args.yes:
                if not sys.stdin.isatty():
                    print("非交互模式下请追加 --yes 确认执行。", file=sys.stderr)
                    return 2
                answer = input(f"确认重命名以上 {len(ok_ids)} 项？[y/N] ").strip().lower()
                if answer not in {"y", "yes"}:
                    print("已取消。")
                    return 1
            result = apply_plan(plan.folder, scope.value, plan.recursive, store.get_options(), store.get_rules(), ok_ids, {}, store)
            if args.json:
                print(json.dumps(result, ensure_ascii=False, indent=2))
            else:
                _print_apply_result(result)
            return 1 if result["failed"] else 0

        if command == "undo":
            result = undo_batch(store, args.batch, args.entries)
            if args.json:
                print(json.dumps(result, ensure_ascii=False, indent=2))
            else:
                print(
                    f"批次 #{result['batch_id']} 撤销完成：成功 {result['undone_count']} 项，"
                    f"失败 {result['failed_count']} 项，状态 {result['status']}。"
                )
                for item in result["failed"]:
                    print(f"  失败: {item['source']} -> {item['target']}  {item['error']}")
            return 1 if result["failed"] else 0

        if command == "history":
            batches = store.list_batches(limit=args.limit)
            if args.json:
                print(json.dumps([batch.to_dict() for batch in batches], ensure_ascii=False, indent=2))
            else:
                _print_history(batches)
            return 0

        if command == "migrate":
            summary = migrate_module.import_legacy(store, args.legacy_dir, overwrite_settings=args.overwrite_settings)
            if args.json:
                print(json.dumps(summary, ensure_ascii=False, indent=2))
            else:
                if summary.get("already_imported"):
                    print("该目录已经导入过，本次跳过。")
                else:
                    print(f"旧版目录: {summary['legacy_dir']}")
                    print(f"导入选项设置: {'是' if summary['options_imported'] else '否'}")
                    print(f"新增自定义规则: {summary['rules_imported']} 条")
                    print(f"导入历史记录: {summary['history_entries']} 条（{summary['batches_created']} 个存档批次，不可撤销）")
                    for warning in summary.get("warnings", []):
                        print(f"提示: {warning}")
                return 0
    except (OperationError, migrate_module.MigrationError, SyncError) as error:
        message = getattr(error, "message", str(error))
        print(f"错误: {message}", file=sys.stderr)
        return 1
    except OSError as error:
        print(f"错误: {friendly_path_error(error)}", file=sys.stderr)
        return 1
    except ValueError as error:
        print(f"错误: {error}", file=sys.stderr)
        return 1

    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
