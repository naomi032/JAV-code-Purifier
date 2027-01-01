import os
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from javpurifier.core.models import Options, Scope  # noqa: E402
from javpurifier.core.planner import build_plan  # noqa: E402
from support import make_workspace  # noqa: E402


class PlannerTests(unittest.TestCase):
    def setUp(self):
        self.ws = make_workspace("planner")
        self.root = self.ws.path

    def tearDown(self):
        self.ws.cleanup()

    def touch(self, name):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x", encoding="utf-8")
        return path

    def by_name(self, plan):
        return {row.name: row for row in plan.rows}

    def test_basic_plan_ok_rows(self):
        self.touch("SSIS00123.mp4")
        self.touch("ABP001.mp4")
        self.touch("already-clean.txt")
        plan = build_plan(self.root, Scope.FILES)
        rows = self.by_name(plan)
        self.assertEqual(rows["SSIS00123.mp4"].target, "SSIS-123.mp4")
        self.assertEqual(rows["SSIS00123.mp4"].status, "ok")
        self.assertEqual(rows["ABP001.mp4"].status, "ok")
        self.assertEqual(rows["already-clean.txt"].status, "unchanged")
        counts = plan.counts()
        self.assertEqual(counts["ok"], 2)
        self.assertEqual(counts["unchanged"], 1)

    def test_existing_target_is_conflict(self):
        self.touch("ABP001.mp4")
        self.touch("ABP-001.mp4")
        rows = self.by_name(build_plan(self.root))
        self.assertEqual(rows["ABP001.mp4"].status, "conflict")
        self.assertEqual(rows["ABP001.mp4"].reason, "exists")
        self.assertEqual(rows["ABP-001.mp4"].status, "unchanged")

    def test_duplicate_targets_are_both_conflicts(self):
        self.touch("ABP001.mp4")
        self.touch("ABP0001.mp4")
        rows = self.by_name(build_plan(self.root))
        self.assertEqual(rows["ABP001.mp4"].status, "conflict")
        self.assertEqual(rows["ABP0001.mp4"].status, "conflict")
        self.assertEqual(rows["ABP001.mp4"].reason, "duplicate")

    def test_manual_override(self):
        self.touch("ABP001.mp4")
        rows = self.by_name(build_plan(self.root, overrides={"ABP001.mp4": "自定义名称.mp4"}))
        row = rows["ABP001.mp4"]
        self.assertEqual(row.status, "ok")
        self.assertEqual(row.target, "自定义名称.mp4")
        self.assertTrue(row.overridden)
        self.assertEqual(row.suggested, "ABP-001.mp4")

        bad = self.by_name(build_plan(self.root, overrides={"ABP001.mp4": "a/b.mp4"}))
        self.assertEqual(bad["ABP001.mp4"].status, "invalid")
        self.assertEqual(bad["ABP001.mp4"].reason, "invalid_chars")

        same = self.by_name(build_plan(self.root, overrides={"ABP001.mp4": "ABP001.mp4"}))
        self.assertEqual(same["ABP001.mp4"].status, "unchanged")
        self.assertTrue(same["ABP001.mp4"].overridden)

    def test_override_conflicting_with_existing_file(self):
        self.touch("ABP001.mp4")
        self.touch("other.mp4")
        rows = self.by_name(build_plan(self.root, overrides={"ABP001.mp4": "other.mp4"}))
        self.assertEqual(rows["ABP001.mp4"].status, "conflict")
        self.assertEqual(rows["ABP001.mp4"].reason, "exists")

    def test_case_only_rename_is_ok(self):
        self.touch("abc-123.mp4")
        rows = self.by_name(build_plan(self.root))
        row = rows["abc-123.mp4"]
        self.assertEqual(row.target, "ABC-123.mp4")
        self.assertEqual(row.status, "ok")
        self.assertTrue(row.case_only)

    def test_recursive_scan(self):
        self.touch("ABP001.mp4")
        self.touch("sub/SSIS00123.mp4")
        self.touch("sub/.hidden/ABP002.mp4")
        plan = build_plan(self.root, recursive=True)
        ids = {row.id: row for row in plan.rows}
        self.assertIn("sub/SSIS00123.mp4", ids)
        self.assertEqual(ids["sub/SSIS00123.mp4"].parent, "sub")
        self.assertEqual(ids["sub/SSIS00123.mp4"].target, "SSIS-123.mp4")
        self.assertNotIn("sub/.hidden/ABP002.mp4", ids)

    def test_same_target_in_different_directories_is_allowed(self):
        self.touch("a/ABP001.mp4")
        self.touch("b/ABP001.mp4")
        plan = build_plan(self.root, recursive=True)
        self.assertTrue(all(row.status == "ok" for row in plan.rows))

    def test_folder_scope(self):
        (self.root / "SSIS00123 女优名").mkdir()
        self.touch("ABP001.mp4")
        plan = build_plan(self.root, Scope.FOLDERS, recursive=True)
        self.assertEqual(len(plan.rows), 1)
        row = plan.rows[0]
        self.assertEqual(row.kind, "folder")
        self.assertEqual(row.target, "SSIS-123")
        self.assertFalse(plan.recursive)

    def test_hidden_and_temp_files_are_skipped(self):
        self.touch(".hidden.mp4")
        self.touch("Thumbs.db")
        self.touch("download.crdownload")
        self.touch("ABP001.mp4")
        plan = build_plan(self.root)
        self.assertEqual([row.name for row in plan.rows], ["ABP001.mp4"])

    def test_recursive_scan_also_skips_system_file_names(self):
        # The root scan has always ignored Thumbs.db / desktop.ini; recursive
        # scans must apply the same filter in nested directories, including on
        # platforms where those files do not carry Windows attributes.
        self.touch("Thumbs.db")
        self.touch("ABP001.mp4")
        self.touch("sub/desktop.ini")
        self.touch("sub/deeper/Thumbs.db")
        self.touch("sub/deeper/SSIS00123.mp4")

        plan = build_plan(self.root, recursive=True)
        self.assertEqual(
            {row.id for row in plan.rows},
            {"ABP001.mp4", "sub/deeper/SSIS00123.mp4"},
        )

        folders = build_plan(self.root, Scope.FOLDERS)
        self.assertEqual([row.name for row in folders.rows], ["sub"])

    @unittest.skipUnless(os.name == "nt", "Windows file attributes")
    def test_windows_hidden_and_system_entries_are_skipped(self):
        import ctypes

        hidden_file = self.touch("HIDDEN00001.mp4")
        system_file = self.touch("SYSTEM00002.mp4")
        visible_file = self.touch("VISIBLE00003.mp4")
        ctypes.windll.kernel32.SetFileAttributesW(str(hidden_file), 0x2)
        ctypes.windll.kernel32.SetFileAttributesW(str(system_file), 0x4)
        self.touch("HIDDEN FOLDER/SSIS00001.mp4")
        self.touch("VISIBLE FOLDER/SSIS00002.mp4")
        ctypes.windll.kernel32.SetFileAttributesW(str(self.root / "HIDDEN FOLDER"), 0x2)

        plan = build_plan(self.root)
        self.assertEqual([row.name for row in plan.rows], ["VISIBLE00003.mp4"])

        recursive = build_plan(self.root, recursive=True)
        self.assertEqual(
            {row.id for row in recursive.rows},
            {"VISIBLE00003.mp4", "VISIBLE FOLDER/SSIS00002.mp4"},
        )
        folders = build_plan(self.root, Scope.FOLDERS)
        self.assertEqual([row.name for row in folders.rows], ["VISIBLE FOLDER"])

    def test_missing_folder_raises(self):
        with self.assertRaises(FileNotFoundError):
            build_plan(self.root / "does-not-exist")

    def test_changed_entry_never_targets_other_changed_sources(self):
        # Even when the occupying file is itself about to be renamed away via a
        # manual override, the plan refuses chained renames so sequential
        # execution can never clobber another included row.
        self.touch("ABP-002.mp4")
        self.touch("ABP002.mp4")
        overrides = {"ABP-002.mp4": "ABP-777.mp4"}
        rows = self.by_name(build_plan(self.root, options=Options(), overrides=overrides))
        self.assertEqual(rows["ABP-002.mp4"].status, "ok")
        self.assertEqual(rows["ABP-002.mp4"].target, "ABP-777.mp4")
        self.assertEqual(rows["ABP002.mp4"].target, "ABP-002.mp4")
        self.assertEqual(rows["ABP002.mp4"].status, "conflict")
        self.assertEqual(rows["ABP002.mp4"].reason, "exists")


if __name__ == "__main__":
    unittest.main()
