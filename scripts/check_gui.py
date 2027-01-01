#!/usr/bin/env python3
"""Offscreen smoke test and screenshot generator for the PyQt5 desktop GUI.

This script is intentionally separate from the standard-library test-suite:
the normal test-suite must keep running without PyQt5.  Run it with a Python
that has PyQt5 installed, for example::

    python scripts/check_gui.py
    python scripts/check_gui.py --shots .tmp/gui_shots

It uses a throw-away data directory and a deterministic fake MDCx package, so
no real files or network requests are touched.  Exits non-zero on any failed
assertion.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import time
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PyQt5.QtWidgets import QApplication, QMessageBox
    from PyQt5.QtTest import QTest
except ImportError:  # pragma: no cover - depends on the host
    print("SKIP: PyQt5 is not installed for this Python. Install it with: pip install PyQt5", file=sys.stderr)
    raise SystemExit(0)

from javpurifier import __version__  # noqa: E402
from javpurifier.core.models import CustomRule  # noqa: E402
from javpurifier.core.planner import build_plan  # noqa: E402
from javpurifier.gui import theme  # noqa: E402
from javpurifier.gui.app import MainWindow  # noqa: E402
from javpurifier.integrations.mdcx import MdcxConfig  # noqa: E402
from javpurifier.operations import apply_plan  # noqa: E402
from javpurifier.storage.store import Store  # noqa: E402

FAKE_MDCX = ROOT / "tests" / "fixtures" / "fake_mdcx"
DEMO_NAMES = [
    "hhd800.com@SSIS00123 中文字幕.mp4",
    "SSIS00123.chs.srt",
    "ABP-00001 女优名 1080p.mp4",
    "ABP-001.mp4",
    "MIDE00099.mp4",
    "SSIS00123.part2.mp4",
    "SSIS00123_001_002.mp4",
    "T28-123 标题.mp4",
    "Already Clean.mp4",
    "FHD1080p.mp4",
    "random (1).txt",
    "XYZ0001.mp4",
    "XYZ00001.mp4",
    "SSIS00123hhb.mp4",
]


def reset_dir(path: Path) -> None:
    if path.exists():
        shutil.rmtree(path, ignore_errors=True)
    path.mkdir(parents=True, exist_ok=True)


def prepare(work: Path, reset: bool = True) -> tuple[Path, Path, Path, Store]:
    data_dir = work / "data"
    shots = work / "shots"
    if reset:
        reset_dir(data_dir)
        reset_dir(shots)
    else:
        data_dir.mkdir(parents=True, exist_ok=True)
        shots.mkdir(parents=True, exist_ok=True)
    demo = work / "demo"
    reset_dir(demo)
    for name in DEMO_NAMES:
        (demo / name).write_text("demo", encoding="utf-8")
    (demo / "系列合集").mkdir()
    (demo / "系列合集" / "SSIS00999 合集.mp4").write_text("demo", encoding="utf-8")

    store = Store(data_dir / "purifier.db")
    store.set_setting("last_folder", str(demo))
    store.set_setting(
        "mdcx",
        {
            "home": str(FAKE_MDCX),
            "python": sys.executable,
            "sites": ["airav_cc", "javbus"],
            "timeout": 5,
            "retries": 0,
        },
    )
    store.set_setting("gui_theme", "dark")
    store.set_rules(
        [
            CustomRule(kind="replace", find="中文字幕", replace="CHS"),
            CustomRule(kind="replace", find="女优名", replace=""),
        ]
    )

    # Seed one real history batch, so the History page has content.  This also
    # exercises the shared operations layer the GUI calls.
    seed = work / "seed"
    reset_dir(seed)
    for name in ("MIDE00099.mp4", "ABP00001.mp4", "SSIS00045.mp4"):
        (seed / name).write_text("demo", encoding="utf-8")
    plan = build_plan(str(seed), "files", False, store.get_options(), store.get_rules(), {})
    ids = [row.id for row in plan.rows if row.status == "ok"]
    assert ids, "seed plan should contain renamable files"
    result = apply_plan(
        str(seed),
        "files",
        False,
        store.get_options(),
        store.get_rules(),
        ids,
        {},
        store,
    )
    assert result["renamed"] == len(ids), result
    return data_dir, demo, shots, store


def wait_until(app: QApplication, predicate, timeout: float, label: str) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return
        QTest.qWait(100)
    raise AssertionError(f"timeout waiting for {label}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", default=str(ROOT / ".tmp" / "gui-smoke"), help="scratch working directory")
    parser.add_argument("--width", type=int, default=1440)
    parser.add_argument("--height", type=int, default=920)
    parser.add_argument("--no-scrape", action="store_true", help="skip the real fake-MDCx scrape step")
    args = parser.parse_args(argv)

    work = Path(args.work).resolve()
    scratch_root = (ROOT / ".tmp").resolve()
    if not work.is_relative_to(scratch_root):
        # Only scratch directories inside the repo are ever wiped.
        print(f"refusing to reset custom work directory: {work}", file=sys.stderr)
        return 2
    data_dir, demo, shots, store = prepare(work)
    assert store.metadata_count() == 0, "cache should start empty"
    os.environ["JAVPURIFIER_HOME"] = str(data_dir)

    app = QApplication.instance() or QApplication([sys.argv[0]])
    theme.load_fonts(app)
    window = MainWindow(store=store)
    window.resize(args.width, args.height)
    window.show()
    app.processEvents()

    try:
        wait_until(app, lambda: window.mdcx_status is not None, 30, "MDCx status probe")
        status = window.mdcx_status or {}
        assert status.get("available") is True, f"fake MDCx not detected: {status}"
        print(f"MDCx status: available · python {status.get('python_version')} · sites {status.get('sites')}")

        window.show_page("overview")
        wait_until(app, lambda: window.overview.isVisible(), 5, "overview page")
        QTest.qWait(250)
        window.grab().save(str(shots / "gui-overview-dark.png"))

        window.show_page("workbench")
        rename = window.rename_page
        wait_until(app, lambda: window.plan is not None and len(window.plan.rows) > 0, 15, "rename preview")
        plan = window.plan
        counts = plan.counts()
        assert counts["ok"] > 0, counts
        assert rename.table.rowCount() == len(rename._visible_rows()), "table should show visible rows"
        window.grab().save(str(shots / "gui-workbench-dark.png"))
        print(f"rename preview: total {counts['total']} · renamable {counts['ok']} · issues {counts['conflict'] + counts['invalid']}")

        scrape = window.scrape_page
        window.show_page("scrape")
        QTest.qWait(200)
        scrape.fill_from_plan()
        codes = [part for part in scrape.codes_edit.toPlainText().split() if part]
        assert codes, "codes should be filled from the rename preview"
        window.grab().save(str(shots / "gui-scrape-ready.png"))

        if not args.no_scrape:
            scrape.start_scrape()
            wait_until(app, lambda: scrape.job_id is not None, 20, "scrape job to start")
            job_id = scrape.job_id
            assert job_id
            wait_until(
                app,
                lambda: (window.scrape.get(job_id) or {}).get("status") not in ("queued", "running"),
                45,
                "scrape job to finish",
            )
            job = window.scrape.get(job_id)
            assert job is not None and job["status"] in ("done", "partial"), job
            wait_until(app, lambda: window.store.metadata_count() > 0, 15, "metadata cache to be written")
            # Let the page timer poll the final job state once.
            QTest.qWait(1100)
            assert scrape.meta_table.rowCount() > 0, "metadata table should be populated"
            if scrape.meta_table.rowCount():
                scrape.meta_table.selectRow(0)
                QTest.qWait(150)
            window.grab().save(str(shots / "gui-scrape-done.png"))
            print(f"scrape job {job_id[:8]}: cached {window.store.metadata_count()} codes")
        else:
            print("scrape step skipped")

        window.show_page("history")
        history = window.history_page
        wait_until(app, lambda: history.table.rowCount() > 0, 10, "history rows")
        history.table.selectRow(0)
        QTest.qWait(180)
        window.grab().save(str(shots / "gui-history-dark.png"))
        print(f"history batches: {history.table.rowCount()}")

        window.show_page("rules")
        rules = window.rules_page
        rules.run_tester()
        assert rules.rules_list.count() >= 1, "seeded custom rules should be listed"
        assert "→" in rules.tester_result.text(), "tester should report a transformation"
        QTest.qWait(120)
        window.grab().save(str(shots / "gui-rules-dark.png"))

        window.show_page("settings")
        QTest.qWait(250)
        window.grab().save(str(shots / "gui-settings-dark.png"))

        # Theme switch must not crash and should repaint the current page.
        window.set_theme("light")
        wait_until(app, lambda: window.theme_mode == "light", 4, "light theme")
        window.show_page("workbench")
        QTest.qWait(250)
        window.grab().save(str(shots / "gui-workbench-light.png"))
        window.show_page("overview")
        QTest.qWait(250)
        window.grab().save(str(shots / "gui-overview-light.png"))
        window.set_theme("dark")
        window.show_page("overview")
        QTest.qWait(250)
        assert window.theme_mode == "dark"
        assert window.nav_buttons["overview"].isChecked(), "navigation should mark active page"
        print(f"theme switch: dark → light → dark ok · version {__version__}")

        # ---- real actions through the GUI controller -----------------------
        apply_dir = work / "apply"
        reset_dir(apply_dir)
        for name in ("SEED00011.mp4", "SEED00022.mp4"):
            (apply_dir / name).write_text("demo", encoding="utf-8")
        window.show_page("workbench")
        rename.set_folder(str(apply_dir))
        wait_until(app, lambda: window.plan is not None and window.plan.folder == str(apply_dir), 10, "apply folder preview")
        assert sorted(path.name for path in apply_dir.iterdir()) == ["SEED00011.mp4", "SEED00022.mp4"]
        batches_before = len(window.store.list_batches(limit=100))
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.Yes), mock.patch.object(
            QMessageBox, "information", return_value=QMessageBox.Ok
        ), mock.patch.object(QMessageBox, "warning", return_value=QMessageBox.Ok):
            rename.apply_rename()
        renamed = sorted(path.name for path in apply_dir.iterdir())
        assert renamed == ["SEED-011.mp4", "SEED-022.mp4"], renamed
        batches_after = len(window.store.list_batches(limit=100))
        assert batches_after == batches_before + 1, (batches_before, batches_after)
        print(f"GUI apply rename: SEED00011/22.mp4 → {renamed}")

        window.show_page("history")
        wait_until(app, lambda: history.table.rowCount() >= 1, 10, "history reload after apply")
        history.table.selectRow(0)
        QTest.qWait(150)
        assert history.undo_button.isEnabled(), "latest pending batch should be undoable"
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.Yes), mock.patch.object(
            QMessageBox, "information", return_value=QMessageBox.Ok
        ), mock.patch.object(QMessageBox, "warning", return_value=QMessageBox.Ok):
            history.undo_selected()
        restored = sorted(path.name for path in apply_dir.iterdir())
        assert restored == ["SEED00011.mp4", "SEED00022.mp4"], restored
        print(f"GUI undo latest batch: restored {restored}")

        # ---- saving MDCx config from the settings page ---------------------
        window.show_page("settings")
        settings = window.settings_page
        settings.mdcx_sites.setText("airav_cc, javbus, jav321")
        settings.save_mdcx()
        wait_until(
            app,
            lambda: window.store.get_setting("mdcx", {}).get("sites") == ["airav_cc", "javbus", "jav321"],
            10,
            "MDCx settings to save",
        )
        wait_until(app, lambda: not window._mdcx_refreshing, 30, "MDCx re-detection")
        assert window.mdcx_status and window.mdcx_status.get("available"), window.mdcx_status
        print("GUI settings save: MDCx sites persisted and re-detected")
    finally:
        # Stop timers and let background probes finish before destroying QThread
        # wrappers, otherwise Qt aborts with "QThread: Destroyed while running".
        try:
            window.scrape_page.timer.stop()
        except Exception:
            pass
        deadline = time.monotonic() + 10
        while window._workers and time.monotonic() < deadline:
            app.processEvents()
            QTest.qWait(100)
        for worker in list(window._workers):
            worker.wait(3000)
        window.close()
        app.processEvents()

    store.close()
    print(f"screenshots saved to {shots}")
    print("GUI SMOKE PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
