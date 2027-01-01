"""Native PyQt5 desktop GUI for JAV Code Purifier.

The desktop client is a first-class front end: it calls the same domain
engine, SQLite store and safe rename operations as the web UI. It is optional
(``pip install .[gui]`` / PyQt5) and follows the
Crossbow-inspired visual language: chrome top bar, rounded content canvas,
flat bordered panels, compact typography and a restrained periwinkle accent.
"""

from __future__ import annotations

import os
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from PyQt5.QtCore import QSize, Qt, QTimer, QUrl
from PyQt5.QtGui import QColor, QDesktopServices, QFont, QIcon
from PyQt5.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .. import APP_NAME, __version__
from ..core.models import Scope
from ..core.planner import build_plan
from ..migrate import MigrationError, import_legacy
from ..operations import OperationError, apply_plan, undo_batch
from ..paths import default_db_path, normalize_path
from ..storage.store import Store
from . import theme

ASSETS_DIR = Path(__file__).resolve().parents[1] / "web" / "static" / "assets"
ICON_PATH = ASSETS_DIR / "icon.ico"
ICON_PNG = ASSETS_DIR / "icon.png"

OPTION_DEFS = [
    ("clean_prefix", "清理下载前缀", "移除文件名开头的下载站标签，例如 hhd800.com@"),
    ("remove_hhb", "移除 hhb 后缀", "从 hhb 开始的后缀视为冗余信息并移除"),
    ("pad_digits", "番号数字补零", "把 ABP001 统一补足为 ABP-001，不截断数字"),
    ("clean_decorations", "清理括号与装饰", "清理无番号名称里的括号与画质标签"),
]
NAV_ITEMS = [
    ("overview", "概览"),
    ("workbench", "整理"),
    ("history", "历史"),
    ("rules", "规则"),
    ("settings", "设置"),
]


# ---------------------------------------------------------------------------
# Qt helpers
# ---------------------------------------------------------------------------


def label(text: str = "", role: Optional[str] = None, **props: Any) -> QLabel:
    widget = QLabel(text)
    if role:
        widget.setProperty("role", role)
    for key, value in props.items():
        if value is not None:
            widget.setProperty(key, value)
    return widget


def repolish(widget: QWidget) -> None:
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()


def set_prop(widget: QWidget, **props: Any) -> None:
    for key, value in props.items():
        widget.setProperty(key, value)
    repolish(widget)


def button(text: str, variant: Optional[str] = None, on_click: Optional[Callable] = None, *, small: bool = False, tooltip: str = "") -> QPushButton:
    widget = QPushButton(text)
    if variant:
        widget.setProperty("variant", variant)
    if small:
        widget.setProperty("small", True)
    if tooltip:
        widget.setToolTip(tooltip)
    widget.setCursor(Qt.PointingHandCursor)
    widget.setFocusPolicy(Qt.TabFocus)
    if on_click is not None:
        widget.clicked.connect(on_click)
    return widget


def mono_label(text: str = "", role: Optional[str] = None) -> QLabel:
    widget = label(text, role)
    widget.setProperty("mono", True)
    return widget


def hline() -> QFrame:
    line = QFrame()
    line.setProperty("role", "hline")
    line.setFixedHeight(1)
    return line


def connector() -> QFrame:
    line = QFrame()
    line.setProperty("role", "connector")
    line.setFixedHeight(1)
    line.setMinimumWidth(26)
    line.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
    return line


class ElidedLabel(QLabel):
    """Single-line label that elides its middle and keeps the full text as tooltip."""

    def __init__(self, text: str = "", parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._full_text = ""
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setText(text)

    def setText(self, text: str) -> None:  # type: ignore[override]
        self._full_text = str(text or "")
        self.setToolTip(self._full_text)
        self._refresh()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._refresh()

    def _refresh(self) -> None:
        width = max(20, self.width() - 2)
        super().setText(self.fontMetrics().elidedText(self._full_text, Qt.ElideMiddle, width))


class Card(QFrame):
    def __init__(self, title: str = "", subtitle: str = "", right: Optional[QWidget] = None):
        super().__init__()
        self.setProperty("card", True)
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(16, 14, 16, 14)
        self.body.setSpacing(8)
        if title:
            row = QHBoxLayout()
            row.setSpacing(8)
            row.addWidget(label(title, "h2"))
            row.addStretch(1)
            if right is not None:
                row.addWidget(right)
            self.body.addLayout(row)
        if subtitle:
            self.body.addWidget(_wrap_label(subtitle, "sub"))


def _wrap_label(text: str, role: Optional[str] = None, **props: Any) -> QLabel:
    widget = label(text, role, **props)
    widget.setWordWrap(True)
    return widget


class FlowNode(QWidget):
    def __init__(self, icon_text: str, title: str):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)
        layout.setAlignment(Qt.AlignHCenter)
        self.icon_label = label(icon_text, "flowIcon")
        self.icon_label.setAlignment(Qt.AlignCenter)
        self.title_label = label(title, "h2")
        self.title_label.setAlignment(Qt.AlignCenter)
        self.small_label = label("", "sub")
        self.small_label.setAlignment(Qt.AlignCenter)
        self.status_label = label("", "caption")
        self.status_label.setAlignment(Qt.AlignCenter)
        for widget in (self.icon_label, self.title_label, self.small_label, self.status_label):
            layout.addWidget(widget)

    def set_content(self, small: str, status: str) -> None:
        self.small_label.setText(small)
        self.status_label.setText(status)


class StatBox(QWidget):
    def __init__(self, caption: str, tone: str = "default"):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(1)
        self.caption = label(caption, "sub")
        self.value = label("—", "metric", tone=tone)
        layout.addWidget(self.caption)
        layout.addWidget(self.value)

    def set_value(self, value: Any) -> None:
        self.value.setText(str(value))


def _fmt_time(value: Any) -> str:
    if not value:
        return "—"
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed.astimezone().strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return str(value)


# ---------------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------------


class PageBase(QWidget):
    def __init__(self, main: "MainWindow"):
        super().__init__()
        self.main = main
        self.setObjectName("page")
        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(24, 20, 24, 26)
        self.root.setSpacing(12)

    def heading(self, title: str, subtitle: str, actions: Optional[List[QWidget]] = None) -> None:
        row = QHBoxLayout()
        row.setSpacing(12)
        left = QVBoxLayout()
        left.setSpacing(2)
        left.addWidget(label(title, "h1"))
        left.addWidget(_wrap_label(subtitle, "sub"))
        row.addLayout(left, 1)
        if actions:
            for action in actions:
                row.addWidget(action, 0, Qt.AlignTop)
        self.root.addLayout(row)

    def on_show(self) -> None:
        pass


class OverviewPage(PageBase):
    def __init__(self, main: "MainWindow"):
        super().__init__(main)
        self.heading("概览", "从一个文件夹开始：扫描、净化番号、检查冲突，再安全地应用并随时撤销。")

        top = QHBoxLayout()
        top.setSpacing(14)

        flow_card = Card("工作流", right=label("本地优先 · 不上传任何文件", "caption"))
        flow_row = QHBoxLayout()
        flow_row.setSpacing(0)
        flow_row.setContentsMargins(0, 14, 0, 10)
        self.nodes = [
            FlowNode("01", "原文件"),
            FlowNode("02", "番号净化"),
            FlowNode("03", "冲突检查"),
            FlowNode("04", "安全重命名"),
        ]
        for index, node in enumerate(self.nodes):
            flow_row.addWidget(node, 1)
            if index < len(self.nodes) - 1:
                holder = QVBoxLayout()
                holder.setContentsMargins(0, 24, 0, 0)
                holder.addWidget(connector())
                flow_row.addLayout(holder)
        flow_card.body.addLayout(flow_row)
        flow_card.body.addStretch(1)
        flow_card.body.addWidget(hline())
        actions = QHBoxLayout()
        actions.setSpacing(8)
        actions.addWidget(button("选择文件夹", "primary", self.main.select_folder_dialog))
        actions.addWidget(button("打开整理", None, lambda: self.main.show_page("workbench")))
        actions.addWidget(button("管理规则", None, lambda: self.main.show_page("rules")))
        actions.addStretch(1)
        flow_card.body.addLayout(actions)
        top.addWidget(flow_card, 1)

        side = QVBoxLayout()
        side.setSpacing(14)
        self.folder_card = Card("当前文件夹", right=button("打开整理 →", "flat", lambda: self.main.show_page("workbench"), small=True))
        self.folder_path = ElidedLabel("")
        self.folder_path.setProperty("mono", True)
        self.folder_path.setProperty("role", "dim")
        self.folder_card.body.addWidget(self.folder_path)
        self._stat_labels: Dict[str, QLabel] = {}
        for key, text in (("total", "扫描项目"), ("ok", "可重命名"), ("issues", "需处理")):
            row = QHBoxLayout()
            row.addWidget(label(text, "sub"))
            row.addStretch(1)
            value = label("—", "h2")
            row.addWidget(value)
            self._stat_labels[key] = value
            self.folder_card.body.addLayout(row)
        self.folder_button = button("选择文件夹", "primary", self.main.select_folder_dialog)
        self.folder_card.body.addWidget(self.folder_button)
        side.addWidget(self.folder_card)

        self.rules_card = Card("规则概览", right=button("配置 →", "flat", lambda: self.main.show_page("rules"), small=True))
        self.rules_summary = label("正在读取规则…", "h2")
        self.rules_detail = _wrap_label("", "sub")
        self.rules_card.body.addWidget(self.rules_summary)
        self.rules_card.body.addWidget(self.rules_detail)
        side.addWidget(self.rules_card)
        side.addStretch(1)
        top.addLayout(side)
        self.root.addLayout(top)

        bottom = QHBoxLayout()
        bottom.setSpacing(14)
        history_card = Card("最近整理", right=button("全部历史 →", "flat", lambda: self.main.show_page("history"), small=True))
        self.recent_history = QVBoxLayout()
        self.recent_history.setSpacing(2)
        history_card.body.addLayout(self.recent_history)
        bottom.addWidget(history_card, 1)

        safety_card = Card("安全保护", "应用前按磁盘现状重新计算，只做同目录改名。")
        safety_card.body.addWidget(
            _wrap_label(
                "• 只读扫描，不读取文件内容，不删除、不移动文件。\n"
                "• 重复目标、已存在目标、非法名称与系统保留名会提前拦截。\n"
                "• 每批写入本地历史，可按后进先出整批撤销。",
                "sub",
            )
        )
        bottom.addWidget(safety_card, 1)
        self.root.addLayout(bottom)
        self.root.addStretch(1)

    def _clear_layout(self, layout: QVBoxLayout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
            elif item.layout() is not None:
                self._clear_layout(item.layout())  # type: ignore[arg-type]

    def _mini_row(self, code: str, title: str, meta: str, chip: Optional[tuple] = None) -> QWidget:
        row_widget = QWidget()
        row = QHBoxLayout(row_widget)
        row.setContentsMargins(4, 4, 4, 4)
        row.setSpacing(10)
        code_label = mono_label(code)
        code_label.setFixedWidth(72)
        code_label.setStyleSheet("color: %s;" % theme.PALETTES[self.main.theme_mode]["accent"])
        row.addWidget(code_label)
        text_col = QVBoxLayout()
        text_col.setSpacing(0)
        text_col.addWidget(label(title, "dim"))
        text_col.addWidget(label(meta, "caption"))
        row.addLayout(text_col, 1)
        if chip:
            row.addWidget(label(chip[0], chip=chip[1]))
        return row_widget

    def refresh(self) -> None:
        plan = self.main.plan
        folder = self.main.folder
        counts = plan.counts() if plan else None
        if folder:
            self.folder_path.setText(folder)
            self.folder_button.setVisible(False)
            self._stat_labels["total"].setText(str(counts["total"]) if counts else "—")
            self._stat_labels["ok"].setText(str(counts["ok"]) if counts else "—")
            set_prop(self._stat_labels["ok"], tone="accent")
            self._stat_labels["issues"].setText(str(counts["conflict"] + counts["invalid"]) if counts else "—")
            set_prop(
                self._stat_labels["issues"],
                tone="warn" if counts and (counts["conflict"] + counts["invalid"]) else "",
            )
        else:
            self.folder_path.setText("尚未选择文件夹")
            self.folder_button.setVisible(True)
            for key in ("total", "ok", "issues"):
                self._stat_labels[key].setText("—")

        history = self.main.store.list_batches(limit=4)
        self._clear_layout(self.recent_history)
        if not history:
            self.recent_history.addWidget(_wrap_label("还没有重命名记录。应用一次整理后，这里会出现可撤销的批次。", "sub"))
        else:
            latest = self.main.store.latest_pending_batch()
            for batch in history[:4]:
                status = "已应用" if batch.status == "applied" else "已撤销" if batch.status == "undone" else "部分撤销" if batch.status == "partially_undone" else "旧版存档"
                chip = ("已应用", "ok") if batch.id == (latest.id if latest else -1) else (status, "muted")
                self.recent_history.addWidget(self._mini_row(f"#{batch.id}", f"{batch.total} 项重命名", f"{_fmt_time(batch.created_at)} · {batch.folder}", chip))

        options = self.main.store.get_options()
        rules = self.main.store.get_rules()
        enabled = sum(1 for key, *_rest in OPTION_DEFS if getattr(options, key, False))
        self.rules_summary.setText(f"{enabled} / {len(OPTION_DEFS)} 个内置规则开启")
        if rules:
            kinds = {"prefix": 0, "suffix": 0, "replace": 0}
            for rule in rules:
                kinds[rule.kind] = kinds.get(rule.kind, 0) + 1
            bits = [
                f"前缀 {kinds.get('prefix', 0)}",
                f"后缀 {kinds.get('suffix', 0)}",
                f"替换 {kinds.get('replace', 0)}",
            ]
            self.rules_detail.setText(f"{len(rules)} 条自定义规则 · " + " / ".join(bits))
        else:
            self.rules_detail.setText("还没有自定义规则；可在规则页添加前缀、后缀或替换规则。")

        # Workflow nodes
        self.nodes[0].set_content(
            "尚未选择" if not folder else (os.path.basename(folder.rstrip("\\/")) or folder),
            "尚未选择" if not folder else (f"{counts['total']} 项已扫描" if counts else "等待预览"),
        )
        self.nodes[1].set_content(
            "统一格式 · 保留附属信息",
            "选择文件夹后生成预览" if not counts else f"可重命名 {counts['ok']} 项 · 需处理 {counts['conflict'] + counts['invalid']} 项",
        )
        if counts:
            issue_count = counts["conflict"] + counts["invalid"]
            self.nodes[2].set_content("重复 · 已存在 · 非法字符", f"{issue_count} 项需处理" if issue_count else "冲突检查通过")
        else:
            self.nodes[2].set_content("重复 · 已存在 · 非法字符", "应用前自动检查")
        latest_batch = history[0] if history else None
        self.nodes[3].set_content(
            "只改名称 · 整批可撤销",
            f"最近批次 #{latest_batch.id} · {_fmt_time(latest_batch.created_at)}" if latest_batch else "暂无整理记录",
        )
        self.folder_path._refresh()


class RenamePage(PageBase):
    def __init__(self, main: "MainWindow"):
        super().__init__(main)
        self.plan = None
        self.overrides: Dict[str, str] = {}
        self.excluded: set = set()
        self._updating = False
        self.heading("整理", "把杂乱的文件名规范成统一的番号格式。先预览，再决定是否应用。", [button("选择文件夹", "primary", main.select_folder_dialog)])

        self.folder_bar = QFrame()
        self.folder_bar.setProperty("card", True)
        fb = QHBoxLayout(self.folder_bar)
        fb.setContentsMargins(14, 10, 14, 10)
        fb.setSpacing(10)
        self.folder_icon = label("●", "h2", dot="accent")
        fb.addWidget(self.folder_icon)
        meta = QVBoxLayout()
        meta.setSpacing(0)
        meta.addWidget(label("当前文件夹", "caption"))
        self.folder_path = ElidedLabel("尚未选择文件夹")
        self.folder_path.setProperty("mono", True)
        self.folder_path.setProperty("role", "dim")
        meta.addWidget(self.folder_path)
        fb.addLayout(meta, 1)
        self.btn_open = button("打开", None, self.open_folder, small=True)
        self.btn_rescan = button("重新扫描", None, self.refresh_preview, small=True)
        self.btn_change = button("更换", "soft", main.select_folder_dialog, small=True)
        fb.addWidget(self.btn_open)
        fb.addWidget(self.btn_rescan)
        fb.addWidget(self.btn_change)
        self.root.addWidget(self.folder_bar)

        controls = QHBoxLayout()
        controls.setSpacing(10)
        self.scope_combo = QComboBox()
        self.scope_combo.addItems(["文件", "文件夹"])
        self.scope_combo.setFixedWidth(92)
        controls.addWidget(self.scope_combo)
        self.recursive_check = QCheckBox("包含子文件夹")
        controls.addWidget(self.recursive_check)
        controls.addSpacing(10)
        self.filter_combo = QComboBox()
        self.filter_combo.addItems(["全部", "有变更", "需处理", "未变化"])
        self.filter_combo.setFixedWidth(92)
        controls.addWidget(self.filter_combo)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("搜索名称…")
        self.search_edit.setFixedWidth(220)
        controls.addWidget(self.search_edit)
        controls.addStretch(1)
        self.btn_select_all = button("全选可重命名", None, self.select_all_visible, small=True)
        self.btn_clear_selection = button("取消选择", None, self.clear_selection, small=True)
        self.btn_reset_overrides = button("重置手动修改", None, self.reset_overrides, small=True)
        controls.addWidget(self.btn_select_all)
        controls.addWidget(self.btn_clear_selection)
        controls.addWidget(self.btn_reset_overrides)
        self.btn_rules = button("规则与试算", None, lambda: main.show_page("rules"), small=True)
        controls.addWidget(self.btn_rules)
        self.root.addLayout(controls)

        rules_row = QHBoxLayout()
        rules_row.setSpacing(12)
        rules_row.addWidget(label("内置规则", "caption"))
        self.option_checks: Dict[str, QCheckBox] = {}
        for key, text, tip in OPTION_DEFS:
            check = QCheckBox(text)
            check.setToolTip(tip)
            check.toggled.connect(self._on_option_toggled)
            self.option_checks[key] = check
            rules_row.addWidget(check)
        rules_row.addStretch(1)
        self.root.addLayout(rules_row)

        stats_row = QHBoxLayout()
        stats_row.setSpacing(10)
        self.stat_total = StatBox("扫描项目")
        self.stat_ok = StatBox("将重命名", "accent")
        self.stat_issues = StatBox("需处理", "warn")
        self.stat_same = StatBox("保持不变")
        self.stats_frame = QFrame()
        self.stats_frame.setProperty("card", True)
        stats_layout = QHBoxLayout(self.stats_frame)
        stats_layout.setContentsMargins(16, 10, 16, 10)
        stats_layout.setSpacing(20)
        for box in (self.stat_total, self.stat_ok, self.stat_issues, self.stat_same):
            stats_layout.addWidget(box, 1)
        self.root.addWidget(self.stats_frame)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["", "原文件名", "新文件名（双击修改）", "状态"])
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        self.table.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed)
        self.table.setAlternatingRowColors(False)
        header = self.table.horizontalHeader()
        header.setHighlightSections(False)
        header.setSectionResizeMode(0, QHeaderView.Fixed)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(2, QHeaderView.Stretch)
        header.setSectionResizeMode(3, QHeaderView.Fixed)
        self.table.setColumnWidth(0, 36)
        self.table.setColumnWidth(3, 148)
        self.table.verticalHeader().setDefaultSectionSize(34)
        self.table.itemChanged.connect(self._on_item_changed)
        self.root.addWidget(self.table, 1)

        footer = QHBoxLayout()
        footer.setSpacing(10)
        self.footer_info = label("尚未选择文件夹", "sub")
        footer.addWidget(self.footer_info, 1)
        self.btn_undo = button("撤销最近一批", None, self.undo_latest, small=True)
        self.btn_apply = button("应用重命名", "primary", self.apply_rename)
        footer.addWidget(self.btn_undo)
        footer.addWidget(self.btn_apply)
        self.root.addLayout(footer)

        self.scope_combo.currentIndexChanged.connect(self._on_scope_changed)
        self.recursive_check.toggled.connect(self._on_recursive_toggled)
        self.filter_combo.currentIndexChanged.connect(self.render_table)
        self.search_edit.textChanged.connect(self.render_table)
        self.sync_options_from_store()
        self.btn_apply.setEnabled(False)
        self.btn_select_all.setEnabled(False)
        self.btn_clear_selection.setEnabled(False)
        self.btn_reset_overrides.setEnabled(False)

    # -- store/options helpers ------------------------------------------------
    def sync_options_from_store(self) -> None:
        options = self.main.store.get_options()
        self._updating = True
        for key, check in self.option_checks.items():
            check.setChecked(bool(getattr(options, key)))
        self._updating = False

    def _on_option_toggled(self, *_args) -> None:
        if self._updating:
            return
        from ..core.models import Options

        values = {key: check.isChecked() for key, check in self.option_checks.items()}
        self.main.store.set_options(Options.from_dict(values))
        self.refresh_preview()

    def _on_scope_changed(self, *_args) -> None:
        if self._updating:
            return
        self.overrides = {}
        self.excluded = set()
        self.main.store.set_setting("scope", "folders" if self.scope_combo.currentIndex() == 1 else "files")
        self._sync_recursive_enabled()
        self.refresh_preview()

    def _sync_recursive_enabled(self) -> None:
        is_files = self.scope_combo.currentIndex() == 0
        self.recursive_check.setEnabled(is_files)
        if not is_files:
            self._updating = True
            self.recursive_check.setChecked(False)
            self._updating = False

    def _on_recursive_toggled(self, checked: bool) -> None:
        if self._updating:
            return
        self.main.store.set_setting("recursive", bool(checked))
        self.refresh_preview()

    # -- folder & preview -----------------------------------------------------
    def set_folder(self, folder: str, preview: bool = True) -> None:
        self.main.folder = str(normalize_path(folder))
        self.main.store.set_setting("last_folder", self.main.folder)
        self.overrides = {}
        self.excluded = set()
        self.folder_path.setText(self.main.folder)
        self.btn_apply.setEnabled(True)
        if preview:
            self.refresh_preview()
        self.main.overview.refresh()

    def refresh_preview(self) -> None:
        if not self.main.folder:
            self.plan = None
            self.table.setRowCount(0)
            return
        try:
            plan = build_plan(
                self.main.folder,
                self.main.scope,
                self.main.recursive,
                self.main.store.get_options(),
                self.main.store.get_rules(),
                self.overrides,
            )
        except Exception as error:  # noqa: BLE001
            self.plan = None
            self.main.plan = None
            self.table.setRowCount(0)
            self.footer_info.setText("无法读取文件夹")
            QMessageBox.warning(self, "无法读取文件夹", str(error))
            return
        self.plan = plan
        self.main.plan = plan
        self.main.folder = plan.folder
        self.main.scope = plan.scope
        self.main.recursive = bool(plan.recursive)
        ids = {row.id for row in plan.rows}
        for key in list(self.overrides):
            if key not in ids:
                self.overrides.pop(key, None)
        self.folder_path.setText(plan.folder)
        self.render_table()
        self.main.overview.refresh()

    def _visible_rows(self):
        if not self.plan:
            return []
        query = self.search_edit.text().strip().lower()
        filter_index = self.filter_combo.currentIndex()
        rows = []
        for row in self.plan.rows:
            if filter_index == 1 and row.status == "unchanged":
                continue
            if filter_index == 2 and row.status not in ("conflict", "invalid"):
                continue
            if filter_index == 3 and row.status != "unchanged":
                continue
            if query and query not in f"{row.name} {row.target} {row.parent}".lower():
                continue
            rows.append(row)
        return rows

    def render_table(self, *_args) -> None:
        if not isinstance(self.table, QTableWidget):
            return
        self._updating = True
        try:
            rows = self._visible_rows()
            self.table.blockSignals(True)
            self.table.clearContents()
            self.table.setRowCount(len(rows))
            font_mono = QFont("Consolas")
            font_mono.setPointSize(9)
            palette = theme.PALETTES[self.main.theme_mode]
            for index, row in enumerate(rows):
                check_item = QTableWidgetItem("")
                if row.status == "ok":
                    check_item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
                    check_item.setCheckState(Qt.Unchecked if row.id in self.excluded else Qt.Checked)
                else:
                    check_item.setFlags(Qt.ItemIsEnabled)
                    check_item.setText("—")
                    check_item.setForeground(QColor(palette["faint"]))
                check_item.setData(Qt.UserRole, row.id)
                self.table.setItem(index, 0, check_item)

                name_text = row.id if row.parent else row.name
                name_item = QTableWidgetItem(name_text)
                name_item.setFlags(Qt.ItemIsEnabled)
                name_item.setFont(font_mono)
                name_item.setToolTip(name_text)
                self.table.setItem(index, 1, name_item)

                target_item = QTableWidgetItem(row.target)
                target_item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsEditable)
                target_item.setFont(font_mono)
                target_item.setToolTip("双击修改目标名称；留空无效")
                color = palette["text"]
                if row.status == "ok" and row.target != row.name:
                    color = palette["accent"]
                if row.status == "invalid":
                    color = palette["bad"]
                target_item.setForeground(QColor(color))
                target_item.setData(Qt.UserRole, row.id)
                self.table.setItem(index, 2, target_item)

                status_item = QTableWidgetItem()
                status_item.setFlags(Qt.ItemIsEnabled)
                if row.status == "ok":
                    status_text, color_key = "可重命名", "ok"
                elif row.status == "conflict":
                    status_text, color_key = "名称冲突 · " + (row.reason or ""), "warn"
                elif row.status == "invalid":
                    status_text, color_key = "名称无效 · " + (row.reason or ""), "bad"
                else:
                    status_text, color_key = "无需修改", "faint"
                if row.overridden:
                    status_text += " · 手动"
                status_item.setText(status_text)
                status_item.setForeground(QColor(palette[color_key]))
                status_item.setToolTip(row.reason or status_text)
                self.table.setItem(index, 3, status_item)
        finally:
            self.table.blockSignals(False)
            self._updating = False
        self._update_stats()

    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        if self._updating or self.plan is None:
            return
        column = item.column()
        if column == 0:
            row_id = item.data(Qt.UserRole)
            if row_id:
                if item.checkState() == Qt.Checked:
                    self.excluded.discard(row_id)
                else:
                    self.excluded.add(row_id)
                self._update_stats()
        elif column == 2:
            row_id = item.data(Qt.UserRole)
            row = next((r for r in self.plan.rows if r.id == row_id), None)
            if row is not None:
                new_name = item.text().strip()
                if new_name and new_name != row.target:
                    if new_name == row.suggested:
                        self.overrides.pop(row.id, None)
                    else:
                        self.overrides[row.id] = new_name
                    QTimer.singleShot(0, self.refresh_preview)

    def _included_ids(self) -> List[str]:
        if not self.plan:
            return []
        return [row.id for row in self.plan.rows if row.status == "ok" and row.id not in self.excluded]

    def select_all_visible(self) -> None:
        for row in self._visible_rows():
            if row.status == "ok":
                self.excluded.discard(row.id)
        self.render_table()

    def clear_selection(self) -> None:
        for row in self._visible_rows():
            if row.status == "ok":
                self.excluded.add(row.id)
        self.render_table()

    def reset_overrides(self) -> None:
        if not self.overrides:
            return
        self.overrides = {}
        self.refresh_preview()
        self.main.toast("已清除手动修改，恢复推荐名称")

    def _update_stats(self) -> None:
        if not self.plan:
            self.footer_info.setText("尚未选择文件夹" if not self.main.folder else "没有可整理的项目")
            self.btn_apply.setEnabled(False)
            self.btn_apply.setText("应用重命名")
            for btn in (self.btn_select_all, self.btn_clear_selection, self.btn_reset_overrides):
                btn.setEnabled(False)
            for box in (self.stat_total, self.stat_ok, self.stat_issues, self.stat_same):
                box.set_value("—")
            return
        counts = self.plan.counts()
        self.stat_total.set_value(counts["total"])
        self.stat_ok.set_value(counts["ok"])
        self.stat_issues.set_value(counts["conflict"] + counts["invalid"])
        self.stat_same.set_value(counts["unchanged"])
        included = len(self._included_ids())
        issues = counts["conflict"] + counts["invalid"]
        self.footer_info.setText(f"{included} 项已选择" + (f" · {issues} 项需处理后才能重命名" if issues else " · 冲突已全部排除"))
        self.btn_apply.setEnabled(included > 0)
        self.btn_apply.setText(f"应用重命名（{included}）" if included else "应用重命名")
        visible_ok = [row.id for row in self._visible_rows() if row.status == "ok"]
        self.btn_select_all.setEnabled(any(row_id in self.excluded for row_id in visible_ok))
        self.btn_clear_selection.setEnabled(any(row_id not in self.excluded for row_id in visible_ok))
        self.btn_reset_overrides.setEnabled(bool(self.overrides))
        self.btn_reset_overrides.setText(f"重置手动修改（{len(self.overrides)}）" if self.overrides else "重置手动修改")

    # -- actions --------------------------------------------------------------
    def open_folder(self) -> None:
        if self.main.folder:
            QDesktopServices.openUrl(QUrl.fromLocalFile(self.main.folder))

    def apply_rename(self) -> None:
        ids = self._included_ids()
        if not ids or not self.plan:
            return
        answer = QMessageBox.question(
            self,
            "确认应用重命名",
            f"即将重命名 {len(ids)} 个项目。\n\n只修改名称，不改动文件内容，也不会删除任何文件。\n操作会写入本地历史，可以整批撤销。\n\n确认执行？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        try:
            result = apply_plan(
                self.main.folder,
                self.main.scope,
                self.main.recursive,
                self.main.store.get_options(),
                self.main.store.get_rules(),
                ids,
                self.overrides,
                self.main.store,
            )
        except Exception as error:  # noqa: BLE001
            QMessageBox.critical(self, "重命名失败", str(error))
            return
        self.excluded = set()
        self.overrides = {}
        self.main.plan = None
        self.refresh_preview()
        self.main.on_data_changed()
        failed = result["failed"]
        skipped = result["skipped"]
        message = f"重命名完成：成功 {result['renamed']} 项，失败 {len(failed)} 项，跳过 {len(skipped)} 项。"
        if result.get("batch_id"):
            message += f"\n\n历史批次 #{result['batch_id']} 已记录，可在「历史」页撤销。"
        if failed:
            details = "\n".join(f"· {item.get('name') or item.get('source')}: {item.get('error', '')}" for item in failed[:8])
            QMessageBox.warning(self, "重命名部分完成", message + "\n\n" + details)
        else:
            QMessageBox.information(self, "重命名完成", message)

    def undo_latest(self) -> None:
        latest = self.main.store.latest_pending_batch()
        if latest is None:
            QMessageBox.information(self, "提示", "没有可以撤销的重命名批次。")
            return
        answer = QMessageBox.question(
            self,
            "撤销最近一批",
            f"将把批次 #{latest.id} 的 {latest.total} 个项目恢复为原名。\n若原名称已被占用，对应项目会被跳过并报告，不会覆盖。\n\n确认撤销？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        try:
            result = undo_batch(self.main.store, latest.id)
        except OperationError as error:
            QMessageBox.warning(self, "无法撤销", error.message)
            return
        except Exception as error:  # noqa: BLE001
            QMessageBox.critical(self, "撤销失败", str(error))
            return
        self.overrides = {}
        self.excluded = set()
        self.refresh_preview()
        self.main.on_data_changed()
        QMessageBox.information(
            self,
            "撤销完成",
            f"成功撤销 {result['undone_count']} 项，失败 {result['failed_count']} 项。",
        )

    def on_show(self) -> None:
        self.sync_options_from_store()
        self._updating = True
        self.scope_combo.setCurrentIndex(1 if self.main.store.get_setting("scope", "files") == "folders" else 0)
        self.recursive_check.setChecked(bool(self.main.store.get_setting("recursive", False)))
        self._updating = False
        self._sync_recursive_enabled()
        if self.main.folder and self.plan is None:
            self.refresh_preview()
        elif self.plan is not None:
            self.render_table()


class HistoryPage(PageBase):
    def __init__(self, main: "MainWindow"):
        super().__init__(main)
        self.batches = []
        self.heading("历史", "每一次重命名都有据可查；最近一批随时可以整批撤销。", [button("刷新", None, self.reload, small=True)])
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["批次", "时间", "状态", "数量", "目录"])
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        header = self.table.horizontalHeader()
        header.setHighlightSections(False)
        for col, width in ((0, 70), (1, 140), (2, 96), (3, 72)):
            header.setSectionResizeMode(col, QHeaderView.Fixed)
            self.table.setColumnWidth(col, width)
        header.setSectionResizeMode(4, QHeaderView.Stretch)
        self.table.verticalHeader().setDefaultSectionSize(32)
        self.table.itemSelectionChanged.connect(self._show_entries)
        self.root.addWidget(self.table, 1)
        detail_card = Card("批次明细")
        self.entries = QListWidget()
        detail_card.body.addWidget(self.entries)
        self.undo_button = button("撤销此批次", "soft", self.undo_selected, small=True)
        detail_card.body.addWidget(self.undo_button, 0, Qt.AlignLeft)
        self.root.addWidget(detail_card)

    def on_show(self) -> None:
        self.reload()

    def reload(self) -> None:
        self.batches = self.main.store.list_batches(limit=100)
        latest = self.main.store.latest_pending_batch()
        palette = theme.PALETTES[self.main.theme_mode]
        self.table.setRowCount(len(self.batches))
        for index, batch in enumerate(self.batches):
            status_text = {"applied": "已应用", "undone": "已撤销", "partially_undone": "部分撤销", "archived": "旧版存档"}.get(batch.status, batch.status)
            values = [f"#{batch.id}", _fmt_time(batch.created_at), status_text, str(batch.total), batch.folder or "（未记录目录）"]
            for column, value in enumerate(values):
                cell = QTableWidgetItem(value)
                cell.setToolTip(value)
                if column == 2:
                    color = palette["ok"] if batch.status == "applied" else palette["warn"] if batch.status == "partially_undone" else palette["faint"]
                    cell.setForeground(QColor(color))
                self.table.setItem(index, column, cell)
        self._latest_pending_id = latest.id if latest else None
        if self.batches:
            self.table.selectRow(0)
        else:
            self.entries.clear()
            self.undo_button.setEnabled(False)

    def _selected_batch(self):
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return None
        index = rows[0].row()
        if index < 0 or index >= len(self.batches):
            return None
        return self.batches[index]

    def _show_entries(self) -> None:
        batch = self._selected_batch()
        self.entries.clear()
        if batch is None:
            self.undo_button.setEnabled(False)
            return
        for entry in batch.entries:
            arrow = "←" if entry.get("state") == "reverted" else "→"
            self.entries.addItem(f"{entry['source_rel']}  {arrow}  {entry['target_rel']}")
        if batch.note:
            self.entries.addItem("备注：" + batch.note)
        self.undo_button.setEnabled(batch.id == getattr(self, "_latest_pending_id", None))

    def undo_selected(self) -> None:
        batch = self._selected_batch()
        if batch is None:
            return
        answer = QMessageBox.question(
            self,
            "撤销此批次",
            f"将把批次 #{batch.id} 的 {batch.total} 个项目恢复为原名。\n若原名称已被占用，对应项目会被跳过并报告，不会覆盖。\n\n确认撤销？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        try:
            result = undo_batch(self.main.store, batch.id)
        except OperationError as error:
            QMessageBox.warning(self, "无法撤销", error.message)
            return
        except Exception as error:  # noqa: BLE001
            QMessageBox.critical(self, "撤销失败", str(error))
            return
        self.main.plan = None
        self.reload()
        self.main.rename_page.refresh_preview()
        self.main.on_data_changed()
        QMessageBox.information(self, "撤销完成", f"成功撤销 {result['undone_count']} 项，失败 {result['failed_count']} 项。")


class RulesPage(PageBase):
    def __init__(self, main: "MainWindow"):
        super().__init__(main)
        self.heading("规则", "内置规则负责番号规范化；自定义规则按顺序追加在前缀、后缀与替换中。")
        columns = QHBoxLayout()
        columns.setSpacing(14)
        left = QVBoxLayout()
        left.setSpacing(14)
        right = QVBoxLayout()
        right.setSpacing(14)

        builtin_card = Card("内置规则", "四个可调开关，随时在整理页也能切换。")
        self.option_checks: Dict[str, QCheckBox] = {}
        for key, text, tip in OPTION_DEFS:
            check = QCheckBox(text)
            check.setToolTip(tip)
            check.toggled.connect(self._save_options)
            self.option_checks[key] = check
            row = QHBoxLayout()
            row.addWidget(check)
            row.addStretch(1)
            builtin_card.body.addLayout(row)
        builtin_card.body.addWidget(hline())
        builtin_card.body.addWidget(_wrap_label("始终启用：番号标准化、分集与 CD 标记保留、附属文件保护、非法字符清理。", "sub"))
        left.addWidget(builtin_card)

        tester_card = Card("规则试算", "输入一个文件名，看看当前规则会把它变成什么。")
        tester_row = QHBoxLayout()
        self.tester_edit = QLineEdit("hhd800.com@SSIS00123.chs.srt")
        self.tester_edit.returnPressed.connect(self.run_tester)
        tester_row.addWidget(self.tester_edit, 1)
        tester_row.addWidget(button("试算", "primary", self.run_tester, small=True))
        tester_card.body.addLayout(tester_row)
        self.tester_result = label("", "dim")
        self.tester_result.setProperty("mono", True)
        tester_card.body.addWidget(self.tester_result)
        left.addWidget(tester_card)
        left.addStretch(1)

        self.custom_card = Card("自定义规则", "从上到下依次执行；前缀与后缀只添加一次，重复应用结果不变。", right=button("恢复默认", None, self.reset_rules, small=True))
        self.rules_list = QListWidget()
        self.rules_list.setMaximumHeight(170)
        self.custom_card.body.addWidget(self.rules_list)
        form_row = QHBoxLayout()
        self.kind_combo = QComboBox()
        self.kind_combo.addItems(["替换", "前缀", "后缀"])
        self.kind_combo.currentIndexChanged.connect(self._sync_rule_form)
        form_row.addWidget(self.kind_combo)
        self.find_edit = QLineEdit()
        self.find_edit.setPlaceholderText("查找内容 / 前缀 / 后缀")
        form_row.addWidget(self.find_edit, 1)
        self.replace_edit = QLineEdit()
        self.replace_edit.setPlaceholderText("替换为（留空表示删除）")
        form_row.addWidget(self.replace_edit, 1)
        form_row.addWidget(button("添加规则", "primary", self.add_rule, small=True))
        self.custom_card.body.addLayout(form_row)
        self.rules_actions = QHBoxLayout()
        self.rules_actions.addWidget(button("上移", None, lambda: self.move_rule(-1), small=True))
        self.rules_actions.addWidget(button("下移", None, lambda: self.move_rule(1), small=True))
        self.rules_actions.addWidget(button("删除选中", None, self.delete_rule, small=True))
        self.rules_actions.addStretch(1)
        self.custom_card.body.addLayout(self.rules_actions)
        self.custom_card.body.addWidget(_wrap_label("如果替换规则的「替换为」包含「查找内容」，重复应用可能继续变化，请留意规则试算结果。", "sub"))
        right.addWidget(self.custom_card)
        right.addStretch(1)
        columns.addLayout(left, 1)
        columns.addLayout(right, 1)
        self.root.addLayout(columns, 1)
        self._sync_rule_form()

    def on_show(self) -> None:
        self.sync_options_from_store()
        self.refresh_rules()

    def sync_options_from_store(self) -> None:
        options = self.main.store.get_options()
        for key, check in self.option_checks.items():
            check.blockSignals(True)
            check.setChecked(bool(getattr(options, key)))
            check.blockSignals(False)

    def _save_options(self, *_args) -> None:
        from ..core.models import Options

        self.main.store.set_options(Options.from_dict({key: check.isChecked() for key, check in self.option_checks.items()}))
        self.main.rename_page.sync_options_from_store()
        self.main.rename_page.refresh_preview()

    def refresh_rules(self) -> None:
        rules = self.main.store.get_rules()
        self.rules_list.clear()
        for index, rule in enumerate(rules):
            if rule.kind == "prefix":
                text = f"{index + 1:02d}  前缀  「{rule.find}」"
            elif rule.kind == "suffix":
                text = f"{index + 1:02d}  后缀  「{rule.find}」"
            else:
                text = f"{index + 1:02d}  替换  「{rule.find}」 → 「{rule.replace or '（删除）'}」"
            self.rules_list.addItem(text)

    def _kind(self) -> str:
        return ["replace", "prefix", "suffix"][self.kind_combo.currentIndex()]

    def _sync_rule_form(self, *_args) -> None:
        self.replace_edit.setEnabled(self._kind() == "replace")
        self.find_edit.setPlaceholderText({"replace": "查找内容", "prefix": "前缀内容", "suffix": "后缀内容"}[self._kind()])

    def _after_rules_changed(self) -> None:
        self.refresh_rules()
        self.tester_result.setText("")
        self.main.rename_page.refresh_preview()

    def add_rule(self) -> None:
        from ..core.models import CustomRule

        kind = self._kind()
        find = self.find_edit.text()
        replace = self.replace_edit.text() if kind == "replace" else ""
        if not find:
            QMessageBox.information(self, "提示", "请填写要查找或添加的文本。")
            return
        rules = list(self.main.store.get_rules()) + [CustomRule(kind=kind, find=find, replace=replace)]
        self.main.store.set_rules(rules)
        self.find_edit.clear()
        self.replace_edit.clear()
        self._after_rules_changed()
        self.main.toast("规则已添加")

    def delete_rule(self) -> None:
        row = self.rules_list.currentRow()
        if row < 0:
            QMessageBox.information(self, "提示", "请先选择一条规则。")
            return
        rules = list(self.main.store.get_rules())
        if 0 <= row < len(rules):
            rules.pop(row)
            self.main.store.set_rules(rules)
            self._after_rules_changed()
            self.main.toast("规则已删除")

    def move_rule(self, delta: int) -> None:
        row = self.rules_list.currentRow()
        rules = list(self.main.store.get_rules())
        target = row + delta
        if row < 0 or target < 0 or target >= len(rules):
            return
        rules[row], rules[target] = rules[target], rules[row]
        self.main.store.set_rules(rules)
        self._after_rules_changed()
        self.rules_list.setCurrentRow(target)

    def run_tester(self) -> None:
        from ..core.rules import rename_entry

        name = self.tester_edit.text()
        if not name.strip():
            return
        outcome = rename_entry(name, self.main.store.get_options(), self.main.store.get_rules())
        self.tester_result.setText(f"{outcome.original}  →  {outcome.target}" + ("" if outcome.changed else "  （无需修改）"))

    def reset_rules(self) -> None:
        answer = QMessageBox.question(
            self,
            "恢复默认规则",
            "内置开关将恢复默认开启，所有自定义规则会被清空。文件与历史不受影响。\n\n确认继续？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        from ..core.models import Options

        self.main.store.set_options(Options())
        self.main.store.set_rules([])
        self.sync_options_from_store()
        self._after_rules_changed()
        self.main.rename_page.sync_options_from_store()
        self.main.toast("已恢复默认规则")


class SettingsPage(PageBase):
    def __init__(self, main: "MainWindow"):
        super().__init__(main)
        self.heading("设置", "外观、本地数据与旧版本迁移。")

        lower = QHBoxLayout()
        lower.setSpacing(14)
        left_col = QVBoxLayout()
        left_col.setSpacing(14)
        right_col = QVBoxLayout()
        right_col.setSpacing(14)

        theme_card = Card("外观", "选择界面主题，变化会立即生效并保存。")
        theme_row = QHBoxLayout()
        theme_row.setSpacing(6)
        self.theme_buttons: Dict[str, QPushButton] = {}
        for mode, text in (("dark", "深色"), ("light", "浅色")):
            btn = QPushButton(text)
            btn.setProperty("themepick", True)
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _checked=False, m=mode: self.set_theme(m))
            self.theme_buttons[mode] = btn
            theme_row.addWidget(btn)
        theme_row.addStretch(1)
        theme_card.body.addLayout(theme_row)
        left_col.addWidget(theme_card)

        data_card = Card("数据与存储", "设置、自定义规则与历史全部保存在本机 SQLite 数据库中。")
        self.data_dir_label = ElidedLabel(str(self.main.store.db_path.parent))
        self.data_dir_label.setProperty("mono", True)
        self.data_dir_label.setProperty("role", "dim")
        self.db_path_label = ElidedLabel(str(self.main.store.db_path))
        self.db_path_label.setProperty("mono", True)
        self.db_path_label.setProperty("role", "dim")
        for name, value in (("数据目录", self.data_dir_label), ("数据库", self.db_path_label)):
            row = QHBoxLayout()
            row.addWidget(label(name, "sub"))
            row.addWidget(value, 1)
            data_card.body.addLayout(row)
        data_actions = QHBoxLayout()
        data_actions.addWidget(button("打开数据目录", None, self.open_data_dir, small=True))
        data_actions.addWidget(label("不联网、不上传、不收集遥测", "caption"))
        data_actions.addStretch(1)
        data_card.body.addLayout(data_actions)
        left_col.addWidget(data_card)

        migrate_card = Card("从旧版迁移", "导入 v1 的 config.ini、state.json、custom_rules.json 与 history.json。")
        migrate_row = QHBoxLayout()
        self.migrate_edit = QLineEdit()
        self.migrate_edit.setPlaceholderText("旧版数据目录，例如 D:\\tools\\JAV-code-Purifier")
        migrate_row.addWidget(self.migrate_edit, 1)
        migrate_row.addWidget(button("开始导入", None, self.migrate, small=True))
        migrate_card.body.addLayout(migrate_row)
        migrate_card.body.addWidget(_wrap_label("旧版历史会作为存档保存，不会被一键撤销；规则与开关会合并到当前设置。", "sub"))
        left_col.addWidget(migrate_card)
        left_col.addStretch(1)

        about_card = Card("关于", "")
        about_row = QHBoxLayout()
        icon_label = QLabel()
        icon_label.setFixedSize(44, 44)
        if ICON_PNG.is_file():
            icon_label.setPixmap(QIcon(str(ICON_PNG)).pixmap(QSize(44, 44)))
        about_row.addWidget(icon_label)
        about_text = QVBoxLayout()
        about_text.setSpacing(1)
        about_text.addWidget(label("JAV Code Purifier", "h2"))
        about_text.addWidget(label(f"v{__version__} · 本项目 MIT", "caption"))
        about_row.addLayout(about_text, 1)
        about_card.body.addLayout(about_row)
        about_card.body.addWidget(_wrap_label("整理、历史与规则全部在本机完成；只读扫描，不支持删除文件，也不会联网。原版图标取自旧版 FileRenamer.exe 的嵌入资源。", "sub"))
        links_row = QHBoxLayout()
        links_row.addWidget(button("本项目仓库", None, lambda: QDesktopServices.openUrl(QUrl("https://github.com/naomi032/JAV-code-Purifier")), small=True))
        links_row.addStretch(1)
        about_card.body.addLayout(links_row)
        right_col.addWidget(about_card)
        right_col.addStretch(1)
        lower.addLayout(left_col, 1)
        lower.addLayout(right_col, 1)
        self.root.addLayout(lower, 1)

    def on_show(self) -> None:
        self.populate()

    def populate(self) -> None:
        for mode, btn in self.theme_buttons.items():
            btn.setChecked(mode == self.main.theme_mode)

    def set_theme(self, mode: str) -> None:
        self.main.set_theme(mode)
        for key, btn in self.theme_buttons.items():
            btn.setChecked(key == self.main.theme_mode)

    def open_data_dir(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.main.store.db_path.parent)))

    def migrate(self) -> None:
        path = self.migrate_edit.text().strip()
        if not path:
            QMessageBox.information(self, "提示", "请输入旧版数据目录。")
            return
        try:
            summary = import_legacy(self.main.store, path)
        except MigrationError as error:
            QMessageBox.warning(self, "迁移失败", str(error))
            return
        except Exception as error:  # noqa: BLE001
            QMessageBox.critical(self, "迁移失败", str(error))
            return
        if summary.get("already_imported"):
            QMessageBox.information(self, "旧版迁移", "该目录已经导入过，本次跳过以避免重复。")
            return
        lines = [
            f"导入选项设置：{'是' if summary.get('options_imported') else '否'}",
            f"新增自定义规则：{summary.get('rules_imported', 0)} 条",
            f"导入历史记录：{summary.get('history_entries', 0)} 条（{summary.get('batches_created', 0)} 个存档批次，不可撤销）",
        ]
        if summary.get("warnings"):
            lines.append("提示：" + "；".join(summary["warnings"]))
        QMessageBox.information(self, "旧版迁移", "\n".join(lines))
        self.main.rename_page.sync_options_from_store()
        self.main.rename_page.refresh_preview()
        self.main.rules_page.sync_options_from_store()
        self.main.rules_page.refresh_rules()
        self.main.on_data_changed()


def _wrap_scroll(widget: QWidget) -> QScrollArea:
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.NoFrame)
    scroll.setWidget(widget)
    return scroll


# ---------------------------------------------------------------------------
# Main window
# ---------------------------------------------------------------------------


class MainWindow(QMainWindow):
    def __init__(self, store: Optional[Store] = None):
        super().__init__()
        self.store = store or Store(default_db_path())
        self.folder = self.store.get_setting("last_folder", "") or ""
        self.scope = self.store.get_setting("scope", "files") or "files"
        self.recursive = bool(self.store.get_setting("recursive", False))
        self.plan = None
        self.theme_mode = "light" if self.store.get_setting("gui_theme", "dark") == "light" else "dark"

        self.setWindowTitle("JAV Code Purifier")
        self.setMinimumSize(1024, 680)
        self.resize(1280, 840)
        if ICON_PATH.is_file():
            self.setWindowIcon(QIcon(str(ICON_PATH)))

        theme.apply_theme(QApplication.instance(), self.theme_mode)
        self._build_ui()
        self._restore_startup()

    # -- UI skeleton ----------------------------------------------------------
    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        topbar = QWidget()
        topbar.setObjectName("topbar")
        topbar.setFixedHeight(54)
        top = QHBoxLayout(topbar)
        top.setContentsMargins(18, 0, 14, 0)
        top.setSpacing(8)
        brand_icon = QLabel()
        if ICON_PNG.is_file():
            brand_icon.setPixmap(QIcon(str(ICON_PNG)).pixmap(QSize(27, 27)))
        top.addWidget(brand_icon)
        top.addWidget(label("JAV Code Purifier", "brand"))
        top.addSpacing(22)
        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        self.nav_buttons: Dict[str, QPushButton] = {}
        for key, text in NAV_ITEMS:
            nav_btn = QPushButton(text)
            nav_btn.setProperty("nav", True)
            nav_btn.setCheckable(True)
            nav_btn.setCursor(Qt.PointingHandCursor)
            nav_btn.clicked.connect(lambda _checked=False, k=key: self.show_page(k))
            self.nav_buttons[key] = nav_btn
            self.nav_group.addButton(nav_btn)
            top.addWidget(nav_btn)
        top.addStretch(1)
        self.local_pill = label("● 本地模式", chip="ok")
        self.local_pill.setAlignment(Qt.AlignCenter)
        self.local_pill.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        top.addWidget(self.local_pill, 0, Qt.AlignVCenter)
        top.addSpacing(4)
        theme_btn = button("主题", None, self.cycle_theme)
        theme_btn.setFixedWidth(46)
        theme_btn.setToolTip("切换深色 / 浅色主题")
        top.addWidget(theme_btn)
        outer.addWidget(topbar)

        self.stack = QStackedWidget()
        outer.addWidget(self.stack, 1)

        content_wrapper = QWidget()
        content_wrapper.setObjectName("content")
        wrapper_layout = QVBoxLayout(content_wrapper)
        wrapper_layout.setContentsMargins(8, 0, 8, 0)
        wrapper_layout.setSpacing(0)

        self.overview = OverviewPage(self)
        self.rename_page = RenamePage(self)
        self.history_page = HistoryPage(self)
        self.rules_page = RulesPage(self)
        self.settings_page = SettingsPage(self)
        self.page_instances = {
            "overview": self.overview,
            "workbench": self.rename_page,
            "history": self.history_page,
            "rules": self.rules_page,
            "settings": self.settings_page,
        }
        self.scroll_pages: Dict[str, QScrollArea] = {}
        for key, page in self.page_instances.items():
            scroll = _wrap_scroll(page)
            if key == "workbench":
                scroll.setStyleSheet("QScrollArea { background: transparent; }")
            self.scroll_pages[key] = scroll
            self.stack.addWidget(scroll)
        wrapper_layout.addWidget(self.stack)

        outer.addWidget(content_wrapper, 1)

        statusbar = QWidget()
        statusbar.setObjectName("statusbar")
        statusbar.setFixedHeight(28)
        status_layout = QHBoxLayout(statusbar)
        status_layout.setContentsMargins(16, 0, 16, 0)
        status_layout.setSpacing(8)
        self.status_left = label("● 本地模式运行中 · 仅监听本机 · 数据仅存本机", "caption")
        self.status_right = label(f"JAV Code Purifier · v{__version__}", "caption")
        status_layout.addWidget(self.status_left)
        status_layout.addStretch(1)
        status_layout.addWidget(self.status_right)
        outer.addWidget(statusbar)

    def toast(self, message: str, kind: str = "info") -> None:
        # NOTE: this window uses an in-window footer instead of QMainWindow.statusBar().
        if hasattr(self, "status_left"):
            self.status_left.setText(message)
            QTimer.singleShot(4200, lambda: self.status_left.setText("● 本地模式运行中 · 仅监听本机 · 数据仅存本机"))

    # -- navigation / actions -------------------------------------------------
    def show_page(self, key: str) -> None:
        page = self.page_instances.get(key)
        if page is None:
            return
        self.stack.setCurrentWidget(self.scroll_pages[key])
        for nav_key, nav_btn in self.nav_buttons.items():
            nav_btn.setChecked(nav_key == key)
        page.on_show()

    def select_folder_dialog(self) -> None:
        start = self.folder if self.folder and os.path.isdir(self.folder) else str(Path.home())
        chosen = QFileDialog.getExistingDirectory(self, "选择要整理的文件夹", start)
        if chosen:
            self.show_page("workbench")
            self.rename_page.set_folder(chosen)

    def on_data_changed(self) -> None:
        self.overview.refresh()
        if self.history_page.isVisible():
            self.history_page.reload()

    def sync_title(self) -> None:
        pass

    def set_theme(self, mode: str) -> None:
        self.theme_mode = "light" if mode == "light" else "dark"
        self.store.set_setting("gui_theme", self.theme_mode)
        theme.apply_theme(QApplication.instance(), self.theme_mode)
        for btn in self.settings_page.theme_buttons.values():
            btn.setChecked(btn.text() == ("浅色" if self.theme_mode == "light" else "深色"))
        if self.plan is not None:
            self.rename_page.render_table()
        self.overview.refresh()
        self.history_page.reload()

    def cycle_theme(self) -> None:
        self.set_theme("light" if self.theme_mode == "dark" else "dark")
        self.settings_page.populate()

    def _restore_startup(self) -> None:
        self.show_page("overview")
        self.rename_page._updating = True
        self.rename_page.scope_combo.setCurrentIndex(1 if self.scope == "folders" else 0)
        self.rename_page.recursive_check.setChecked(bool(self.recursive))
        self.rename_page._updating = False
        self.rename_page._sync_recursive_enabled()
        if self.folder:
            self.rename_page.set_folder(self.folder, preview=True)
        else:
            self.rename_page._update_stats()
        self.overview.refresh()

def main(argv: Optional[List[str]] = None) -> int:
    if argv is None:
        argv = sys.argv
    app = QApplication.instance() or QApplication(argv or [sys.argv[0]])
    try:
        theme.load_fonts(app)
    except Exception:
        pass
    window = MainWindow()
    window.show()
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())
