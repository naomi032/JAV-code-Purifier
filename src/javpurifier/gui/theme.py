"""Crossbow-inspired colour tokens and Qt stylesheet for the desktop GUI.

Colours mirror the web UI tokens (themselves modelled on the Crossbow client's
DESIGN-SYSTEM contract). Keeping one palette in one place means switching
themes is a single stylesheet swap.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Dict

from PyQt5.QtGui import QColor, QFont, QFontDatabase, QPalette
from PyQt5.QtWidgets import QApplication

DARK: Dict[str, str] = {
    "chrome": "#121317",
    "bg": "#1a1c21",
    "surface": "#23262d",
    "surface2": "#30343d",
    "input": "#1a1c21",
    "line": "#343840",
    "lineStrong": "#4b5260",
    "text": "#e9ebf1",
    "textDim": "#adb2be",
    "faint": "#989fac",
    "accent": "#b7b4ed",
    "accentSoft": "#2d2d40",
    "accentLine": "#8e88bb",
    "ok": "#8acdaf",
    "okSoft": "#25342f",
    "warn": "#dfbe83",
    "warnSoft": "#373127",
    "bad": "#f4a5ad",
    "badSoft": "#3a2b2e",
    "info": "#b7b4ed",
    "infoSoft": "#2d2d40",
    "primary": "#e7eaf2",
    "onPrimary": "#20232b",
    "floating": "#2a2e36",
    "selection": "#3a3b56",
}

LIGHT: Dict[str, str] = {
    "chrome": "#eef0f5",
    "bg": "#ffffff",
    "surface": "#f7f8fb",
    "surface2": "#f0f2f7",
    "input": "#ffffff",
    "line": "#e4e7ee",
    "lineStrong": "#cdd2df",
    "text": "#242b37",
    "textDim": "#596777",
    "faint": "#626e7d",
    "accent": "#455ab5",
    "accentSoft": "#eff2fc",
    "accentLine": "#8592c9",
    "ok": "#267659",
    "okSoft": "#e8f3ee",
    "warn": "#93651a",
    "warnSoft": "#f8efe0",
    "bad": "#a94850",
    "badSoft": "#f8e9ea",
    "info": "#455ab5",
    "infoSoft": "#eff2fc",
    "primary": "#293345",
    "onPrimary": "#ffffff",
    "floating": "#ffffff",
    "selection": "#dfe5f7",
}

PALETTES = {"dark": DARK, "light": LIGHT}


def build_qss(p: Dict[str, str]) -> str:
    return f"""
* {{
    color: {p['text']};
    font-family: "Segoe UI", "Microsoft YaHei UI", "PingFang SC", sans-serif;
    font-size: 13px;
}}
QMainWindow, QWidget#root, QWidget#content, QWidget#page, QScrollArea, QStackedWidget {{
    background: {p['bg']};
}}
QWidget#topbar, QWidget#statusbar {{
    background: {p['chrome']};
}}
QFrame[card="true"] {{
    background: {p['surface']};
    border: 1px solid {p['line']};
    border-radius: 12px;
}}
QLabel {{ background: transparent; }}
QLabel[role="h1"] {{ font-size: 20px; font-weight: 600; }}
QLabel[role="h2"] {{ font-size: 14px; font-weight: 600; }}
QLabel[role="sub"] {{ color: {p['textDim']}; font-size: 12px; }}
QLabel[role="dim"] {{ color: {p['textDim']}; font-size: 12px; }}
QLabel[role="caption"] {{ color: {p['faint']}; font-size: 11px; }}
QLabel[role="metric"] {{ font-size: 23px; font-weight: 600; }}
QLabel[role="metric"][tone="accent"] {{ color: {p['accent']}; }}
QLabel[role="metric"][tone="warn"] {{ color: {p['warn']}; }}
QLabel[role="flowIcon"] {{ font-family: "Consolas", "Cascadia Code", monospace; font-size: 19px; font-weight: 600; color: {p['accent']}; }}
QLabel[role="brand"] {{ font-size: 15px; font-weight: 600; }}
QLabel[role="brandsub"] {{ font-size: 13px; color: {p['textDim']}; }}
QLabel[mono="true"] {{ font-family: "Consolas", "Cascadia Code", monospace; font-size: 12px; }}
QLabel[chip="ok"] {{ color: {p['ok']}; background: {p['okSoft']}; border-radius: 5px; padding: 2px 7px; font-size: 11px; }}
QLabel[chip="warn"] {{ color: {p['warn']}; background: {p['warnSoft']}; border-radius: 5px; padding: 2px 7px; font-size: 11px; }}
QLabel[chip="bad"] {{ color: {p['bad']}; background: {p['badSoft']}; border-radius: 5px; padding: 2px 7px; font-size: 11px; }}
QLabel[chip="info"] {{ color: {p['accent']}; background: {p['accentSoft']}; border-radius: 5px; padding: 2px 7px; font-size: 11px; }}
QLabel[chip="muted"] {{ color: {p['textDim']}; background: {p['surface2']}; border-radius: 5px; padding: 2px 7px; font-size: 11px; }}
QLabel[dot="ok"] {{ color: {p['ok']}; }}
QLabel[dot="warn"] {{ color: {p['warn']}; }}
QLabel[dot="bad"] {{ color: {p['bad']}; }}
QLabel[dot="accent"] {{ color: {p['accent']}; }}
QLabel[dot="muted"] {{ color: {p['faint']}; }}
QLabel[alert="warn"] {{ color: {p['warn']}; background: {p['warnSoft']}; border-radius: 8px; padding: 8px 10px; font-size: 12px; }}
QLabel[alert="ok"] {{ color: {p['ok']}; background: {p['okSoft']}; border-radius: 8px; padding: 8px 10px; font-size: 12px; }}
QLabel[alert="bad"] {{ color: {p['bad']}; background: {p['badSoft']}; border-radius: 8px; padding: 8px 10px; font-size: 12px; }}

QPushButton {{
    background: transparent;
    color: {p['textDim']};
    border: 1px solid {p['line']};
    border-radius: 7px;
    padding: 0 12px;
    min-height: 30px;
    max-height: 30px;
    font-size: 12px;
    font-weight: 500;
}}
QPushButton:hover {{ background: {p['surface2']}; color: {p['text']}; border-color: {p['lineStrong']}; }}
QPushButton:disabled {{ color: {p['faint']}; }}
QPushButton[variant="primary"] {{ background: {p['primary']}; color: {p['onPrimary']}; border-color: {p['primary']}; font-weight: 600; }}
QPushButton[variant="primary"]:hover {{ background: {p['primary']}; color: {p['onPrimary']}; }}
QPushButton[variant="primary"]:disabled {{ background: {p['primary']}; color: {p['onPrimary']}; }}
QPushButton[variant="soft"] {{ background: {p['accentSoft']}; color: {p['accent']}; border-color: transparent; }}
QPushButton[variant="soft"]:hover {{ background: {p['accentSoft']}; color: {p['accent']}; border-color: {p['accentLine']}; }}
QPushButton[variant="flat"] {{ border-color: transparent; }}
QPushButton[nav="true"] {{
    border: none;
    border-bottom: 2px solid transparent;
    border-radius: 0;
    background: transparent;
    color: {p['textDim']};
    padding: 0 12px;
    min-height: 52px;
    max-height: 54px;
    font-size: 13px;
    font-weight: 500;
}}
QPushButton[nav="true"]:hover {{ color: {p['text']}; background: transparent; }}
QPushButton[nav="true"]:checked {{ color: {p['text']}; border-bottom: 2px solid {p['accent']}; font-weight: 600; }}
QPushButton[small="true"] {{ min-height: 26px; max-height: 26px; padding: 0 9px; font-size: 11px; }}
QPushButton[themepick="true"] {{ background: {p['input']}; color: {p['textDim']}; }}
QPushButton[themepick="true"]:checked {{ background: {p['accentSoft']}; color: {p['accent']}; border-color: {p['accent']}; }}

QLineEdit, QPlainTextEdit, QSpinBox, QComboBox {{
    background: {p['input']};
    color: {p['text']};
    border: 1px solid {p['line']};
    border-radius: 7px;
    padding: 5px 8px;
    font-size: 12px;
    selection-background-color: {p['accent']};
    selection-color: {p['onPrimary']};
}}
QLineEdit {{ min-height: 22px; max-height: 32px; }}
QPlainTextEdit {{ padding: 6px; }}
QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QComboBox:focus {{ border-color: {p['accent']}; }}
QLineEdit:disabled, QPlainTextEdit:disabled {{ color: {p['faint']}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{
    background: {p['floating']};
    color: {p['text']};
    border: 1px solid {p['line']};
    selection-background-color: {p['accentSoft']};
    selection-color: {p['text']};
    outline: 0;
}}
QSpinBox::up-button, QSpinBox::down-button {{ width: 16px; }}

QTableWidget {{
    background: {p['surface']};
    alternate-background-color: {p['surface']};
    color: {p['text']};
    border: 1px solid {p['line']};
    border-radius: 10px;
    gridline-color: {p['line']};
    selection-background-color: {p['selection']};
    selection-color: {p['text']};
    outline: 0;
}}
QTableWidget::item {{ padding: 4px 6px; border-bottom: 1px solid {p['line']}; }}
QHeaderView::section {{
    background: {p['surface2']};
    color: {p['textDim']};
    border: none;
    border-bottom: 1px solid {p['line']};
    padding: 6px 8px;
    font-size: 11px;
    font-weight: 600;
}}
QTableCornerButton::section {{ background: {p['surface2']}; border: none; }}
QListWidget {{
    background: {p['input']};
    color: {p['text']};
    border: 1px solid {p['line']};
    border-radius: 8px;
    padding: 4px;
    outline: 0;
}}
QListWidget::item {{ padding: 6px 8px; border-radius: 6px; }}
QListWidget::item:selected {{ background: {p['accentSoft']}; color: {p['text']}; }}
QProgressBar {{
    background: {p['surface2']};
    border: none;
    border-radius: 3px;
    max-height: 6px;
    min-height: 6px;
    text-align: center;
    color: transparent;
}}
QProgressBar::chunk {{ background: {p['accent']}; border-radius: 3px; }}
QCheckBox {{ color: {p['textDim']}; spacing: 6px; font-size: 12px; }}
QCheckBox:hover {{ color: {p['text']}; }}
QCheckBox::indicator {{ width: 15px; height: 15px; }}
QFrame[role="connector"] {{ background: {p['lineStrong']}; max-height: 1px; min-height: 1px; }}
QFrame[role="hline"] {{ background: {p['line']}; max-height: 1px; min-height: 1px; }}
QScrollArea {{ border: none; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {p['lineStrong']}; border-radius: 4px; min-height: 24px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {p['lineStrong']}; border-radius: 4px; min-width: 24px; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
QToolTip {{ background: {p['floating']}; color: {p['text']}; border: 1px solid {p['line']}; padding: 4px; }}
QMessageBox, QDialog {{ background: {p['bg']}; }}
"""


def load_fonts(app: QApplication) -> None:
    """Load Windows system fonts explicitly (helps Qt offscreen / minimal installs)."""

    font_dir = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    for filename in (
        "segoeui.ttf",
        "segoeuib.ttf",
        "segoeuisl.ttf",
        "seguisb.ttf",
        "seguisym.ttf",
        "msyh.ttc",
        "msyhbd.ttc",
        "consola.ttf",
        "consolab.ttf",
    ):
        candidate = font_dir / filename
        if candidate.is_file():
            QFontDatabase.addApplicationFont(str(candidate))
    app.setFont(QFont("Segoe UI", 9))


def apply_theme(app: QApplication, mode: str) -> None:
    p = PALETTES["light" if mode == "light" else "dark"]
    app.setStyle("Fusion")
    palette = QPalette()
    palette.setColor(QPalette.Window, QColor(p["bg"]))
    palette.setColor(QPalette.WindowText, QColor(p["text"]))
    palette.setColor(QPalette.Base, QColor(p["input"]))
    palette.setColor(QPalette.AlternateBase, QColor(p["surface"]))
    palette.setColor(QPalette.Text, QColor(p["text"]))
    palette.setColor(QPalette.Button, QColor(p["surface"]))
    palette.setColor(QPalette.ButtonText, QColor(p["text"]))
    palette.setColor(QPalette.Highlight, QColor(p["accent"]))
    palette.setColor(QPalette.HighlightedText, QColor(p["onPrimary"]))
    palette.setColor(QPalette.ToolTipBase, QColor(p["floating"]))
    palette.setColor(QPalette.ToolTipText, QColor(p["text"]))
    palette.setColor(QPalette.PlaceholderText, QColor(p["faint"]))
    app.setPalette(palette)
    app.setStyleSheet(build_qss(p))
