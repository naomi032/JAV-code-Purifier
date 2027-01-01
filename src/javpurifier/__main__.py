"""Command line interface.

Run without arguments to start the local web app. Subcommands cover headless
workflows (``plan`` / ``apply`` / ``undo`` / ``history``) and one-shot migration
of v1 data files (``migrate``).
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
from .integrations.mdcx import MdcxBridge, MdcxConfig, MdcxError
from .core.models import Options, Scope
from .core.planner import build_plan
from .operations import OperationError, apply_plan, undo_batch
from .paths import call_with_volume_retry, default_db_path, friendly_path_error, normalize_path
from .storage.store import Store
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
            print(f"    {entry['source_rel']}  {state}  {entry['target_rel']}")
        if len(batch.entries) > 10:
            print(f"    … 其余 {len(batch.entries) - 10} 项")
    print("")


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
    undo.add_argument("--json", action="store_true", help="输出 JSON")

    history = sub.add_parser("history", help="查看重命名历史")
    history.add_argument("--limit", type=int, default=20)
    history.add_argument("--json", action="store_true", help="输出 JSON")

    migrate = sub.add_parser("migrate", help="导入旧版 v1 的设置、规则与历史（历史仅存档）")
    migrate.add_argument("legacy_dir", help="包含 config.ini / state.json / history.json 等文件的目录")
    migrate.add_argument("--overwrite-settings", action="store_true", help="覆盖当前设置与自定义规则")
    migrate.add_argument("--json", action="store_true", help="输出 JSON")

    sub.add_parser("gui", help="启动 PyQt5 原生桌面界面（需要 PyQt5）")

    mdcx_status = sub.add_parser("mdcx-status", help="检测可选的 MDCx 元数据引擎是否可用")
    mdcx_status.add_argument("--json", action="store_true", help="输出 JSON")

    scrape = sub.add_parser("scrape", help="用 MDCx 引擎按番号刮削元数据并缓存到本地")
    scrape.add_argument("codes", nargs="+", help="一个或多个番号，例如 SSIS-123")
    scrape.add_argument("--site", action="append", default=None, help="指定 MDCx 站点（可重复，默认读取设置）")
    scrape.add_argument("--json", action="store_true", help="输出 JSON")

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
        return run_server(store, port=getattr(args, "port", 0), open_browser=not getattr(args, "no_browser", False))

    store = _store()
    try:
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
            result = undo_batch(store, args.batch)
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

        if command == "mdcx-status":
            config = MdcxConfig.from_dict(store.get_setting("mdcx", {}))
            bridge = MdcxBridge(config, data_dir=store.db_path.parent)
            status = bridge.status(force=True)
            if args.json:
                print(json.dumps(status, ensure_ascii=False, indent=2))
            else:
                print(f"MDCx 引擎: {'可用' if status['available'] else '不可用'}")
                if status.get("home"):
                    print(f"目录: {status['home']}")
                if status.get("python"):
                    print(f"Python: {status['python']} ({status.get('python_version', '')})")
                if status.get("error"):
                    print(f"原因: {status['error']}")
                for issue in status.get("issues", []):
                    print(f"  诊断: {issue}")
                for hint in status.get("hints", []):
                    print(f"  提示: {hint}")
            return 0 if status["available"] else 1

        if command == "scrape":
            config = MdcxConfig.from_dict(store.get_setting("mdcx", {}))
            bridge = MdcxBridge(config, data_dir=store.db_path.parent)
            status = bridge.status()
            if not status["available"]:
                print(f"MDCx 引擎不可用: {status.get('error', '未知原因')}", file=sys.stderr)
                for hint in status.get("hints", []):
                    print(f"提示: {hint}", file=sys.stderr)
                return 1
            outcomes = []
            for code in args.codes:
                outcome = bridge.search(code, args.site)
                outcomes.append(outcome)
                if outcome.get("ok") and outcome.get("metadata"):
                    store.save_metadata(outcome["code"], outcome["metadata"])
            if args.json:
                print(json.dumps(outcomes, ensure_ascii=False, indent=2))
            else:
                for outcome in outcomes:
                    meta = outcome.get("metadata") or {}
                    if outcome.get("ok"):
                        print(f"[OK] {outcome['code']}  {meta.get('title', '')}")
                        if meta.get("actors"):
                            print("     演员: " + ", ".join(meta["actors"]))
                        print(f"     发行: {meta.get('release', '') or '-'}  制作: {meta.get('studio', '') or '-'}  来源: {meta.get('source', '')}")
                    else:
                        print(f"[失败] {outcome['code']}  {outcome.get('error', '')}")
            return 0 if all(item.get("ok") for item in outcomes) else 1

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
    except (OperationError, migrate_module.MigrationError, MdcxError) as error:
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
