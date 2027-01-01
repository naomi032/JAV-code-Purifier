import pathlib
import sqlite3
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from javpurifier.core.models import CustomRule, Options  # noqa: E402
from javpurifier.core.planner import build_plan  # noqa: E402
from javpurifier.operations import OperationError, apply_plan, undo_batch  # noqa: E402
from javpurifier.storage.store import Store  # noqa: E402
from support import make_workspace  # noqa: E402


class ApplyUndoTests(unittest.TestCase):
    def setUp(self):
        self.ws = make_workspace("history")
        self.base = self.ws.path
        self.root = self.base / "library"
        self.root.mkdir()
        self.store = Store(self.base / "test.db")

    def tearDown(self):
        self.ws.cleanup()

    def touch(self, name, content="x"):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def plan(self, **kwargs):
        return build_plan(self.root, **kwargs)

    def apply(self, plan=None, ids=None, overrides=None, scope="files", recursive=False, options=None, rules=()):
        plan = plan or self.plan(scope=scope, recursive=recursive, options=options or Options(), rules=rules, overrides=overrides or {})
        if ids is None:
            ids = [row.id for row in plan.rows if row.status == "ok"]
        return apply_plan(str(self.root), scope, recursive, options or Options(), rules, ids, overrides or {}, self.store)

    def test_apply_and_undo_restores_everything(self):
        self.touch("SSIS00123.mp4", "a")
        self.touch("ABP001.mp4", "b")
        self.touch("untouched.txt", "c")
        result = self.apply()
        self.assertEqual(result["renamed"], 2)
        self.assertIsNotNone(result["batch_id"])
        self.assertTrue((self.root / "SSIS-123.mp4").exists())
        self.assertTrue((self.root / "ABP-001.mp4").exists())
        self.assertTrue((self.root / "untouched.txt").exists())
        self.assertFalse((self.root / "SSIS00123.mp4").exists())

        batch = self.store.get_batch(result["batch_id"])
        self.assertEqual(batch.status, "applied")
        self.assertEqual(batch.total, 2)
        self.assertEqual((batch.folder), str(self.root.resolve()))

        undo = undo_batch(self.store)
        self.assertEqual(undo["status"], "undone")
        self.assertEqual(undo["undone_count"], 2)
        self.assertTrue((self.root / "SSIS00123.mp4").exists())
        self.assertTrue((self.root / "ABP001.mp4").exists())
        self.assertEqual(self.store.get_batch(result["batch_id"]).status, "undone")
        # Undoing again reports that there is nothing left.
        with self.assertRaises(OperationError) as ctx:
            undo_batch(self.store)
        self.assertEqual(ctx.exception.code, "no_batch")

    def test_conflicts_are_skipped_and_not_renamed(self):
        self.touch("ABP001.mp4", "src")
        self.touch("ABP-001.mp4", "dst")
        plan = self.plan()
        target_row = next(row for row in plan.rows if row.name == "ABP-001.mp4")
        self.assertEqual(target_row.status, "unchanged")
        result = self.apply(plan, ids=["ABP001.mp4", "ABP-001.mp4"])
        self.assertEqual(result["renamed"], 0)
        self.assertIsNone(result["batch_id"])
        # One conflict row plus one unchanged row were skipped.
        self.assertEqual(len(result["skipped"]), 2)
        self.assertEqual(self.store.list_batches(), [])
        self.assertEqual((self.root / "ABP-001.mp4").read_text(encoding="utf-8"), "dst")

    def test_manual_override_is_honoured(self):
        self.touch("SSIS00123.mp4")
        overrides = {"SSIS00123.mp4": "My Favourite.mp4"}
        plan = self.plan(overrides=overrides)
        result = self.apply(plan, overrides=overrides)
        self.assertEqual(result["renamed"], 1)
        self.assertTrue((self.root / "My Favourite.mp4").exists())

    def test_case_only_rename_and_undo(self):
        self.touch("abc-123.mp4", "case")
        result = self.apply()
        self.assertEqual(result["renamed"], 1)
        self.assertTrue((self.root / "ABC-123.mp4").exists())
        undo_batch(self.store)
        self.assertTrue((self.root / "abc-123.mp4").exists())

    def test_undo_blocked_by_newer_batch(self):
        self.touch("ABP001.mp4")
        first = self.apply()
        self.touch("SSIS00123.mp4")
        second = self.apply()
        with self.assertRaises(OperationError) as ctx:
            undo_batch(self.store, first["batch_id"])
        self.assertEqual(ctx.exception.code, "not_latest")
        self.assertEqual(ctx.exception.extra["blocking_batch_id"], second["batch_id"])
        # Undo runs in strict LIFO order.
        self.assertEqual(undo_batch(self.store)["batch_id"], second["batch_id"])
        self.assertEqual(undo_batch(self.store)["batch_id"], first["batch_id"])

    def test_undo_reports_conflict_when_original_name_is_taken(self):
        self.touch("ABP001.mp4", "original")
        result = self.apply()
        self.assertTrue((self.root / "ABP-001.mp4").exists())
        # Someone creates a new file with the original name before undo.
        self.touch("ABP001.mp4", "new")
        undo = undo_batch(self.store)
        self.assertEqual(undo["status"], "applied")
        self.assertEqual(undo["undone_count"], 0)
        self.assertEqual(len(undo["failed"]), 1)
        self.assertEqual(undo["failed"][0]["code"], "exists")
        self.assertTrue((self.root / "ABP-001.mp4").exists())
        self.assertEqual((self.root / "ABP001.mp4").read_text(encoding="utf-8"), "new")

    def test_undo_reports_missing_target(self):
        self.touch("ABP001.mp4")
        self.apply()
        (self.root / "ABP-001.mp4").unlink()
        undo = undo_batch(self.store)
        self.assertEqual(undo["undone_count"], 0)
        self.assertEqual(undo["failed"][0]["code"], "missing")

    def test_single_entry_undo_leaves_other_entries_and_can_continue(self):
        self.touch("SSIS00123.mp4", "first")
        self.touch("ABP001.mp4", "second")
        result = self.apply()
        batch = self.store.get_batch(result["batch_id"])
        first_entry = next(entry for entry in batch.entries if entry["source_rel"] == "SSIS00123.mp4")
        second_entry = next(entry for entry in batch.entries if entry["source_rel"] == "ABP001.mp4")

        undo = undo_batch(self.store, batch.id, [first_entry["id"]])
        self.assertEqual(undo["undone_count"], 1)
        self.assertEqual(undo["failed_count"], 0)
        self.assertEqual(undo["status"], "partially_undone")
        self.assertTrue((self.root / "SSIS00123.mp4").exists())
        self.assertFalse((self.root / "SSIS-123.mp4").exists())
        self.assertTrue((self.root / "ABP-001.mp4").exists())
        self.assertEqual(
            next(entry for entry in self.store.get_batch(batch.id).entries if entry["id"] == first_entry["id"])["state"],
            "reverted",
        )
        self.assertEqual(
            next(entry for entry in self.store.get_batch(batch.id).entries if entry["id"] == second_entry["id"])["state"],
            "applied",
        )

        undo = undo_batch(self.store, batch.id, [second_entry["id"]])
        self.assertEqual(undo["undone_count"], 1)
        self.assertEqual(undo["status"], "undone")
        self.assertTrue((self.root / "ABP001.mp4").exists())
        self.assertFalse((self.root / "ABP-001.mp4").exists())
        self.assertEqual(self.store.get_batch(batch.id).status, "undone")

    def test_single_entry_undo_conflict_keeps_that_entry_applied(self):
        self.touch("SSIS00123.mp4", "first")
        self.touch("ABP001.mp4", "second")
        result = self.apply()
        batch = self.store.get_batch(result["batch_id"])
        first_entry = next(entry for entry in batch.entries if entry["source_rel"] == "SSIS00123.mp4")
        second_entry = next(entry for entry in batch.entries if entry["source_rel"] == "ABP001.mp4")
        self.touch("SSIS00123.mp4", "occupied")

        undo = undo_batch(self.store, batch.id, [first_entry["id"]])
        self.assertEqual(undo["undone_count"], 0)
        self.assertEqual(undo["failed_count"], 1)
        self.assertEqual(undo["failed"][0]["code"], "exists")
        self.assertEqual(undo["status"], "applied")
        self.assertTrue((self.root / "SSIS-123.mp4").exists())

        undo = undo_batch(self.store, batch.id, [second_entry["id"]])
        self.assertEqual(undo["undone_count"], 1)
        self.assertEqual(undo["status"], "partially_undone")
        self.assertTrue((self.root / "ABP001.mp4").exists())

        (self.root / "SSIS00123.mp4").unlink()
        undo = undo_batch(self.store, batch.id, [first_entry["id"]])
        self.assertEqual(undo["undone_count"], 1)
        self.assertEqual(undo["status"], "undone")
        self.assertTrue((self.root / "SSIS00123.mp4").exists())

    def test_single_entry_undo_requires_latest_batch(self):
        self.touch("ABP001.mp4")
        first = self.apply()
        first_batch = self.store.get_batch(first["batch_id"])
        self.touch("SSIS00123.mp4")
        second = self.apply()
        with self.assertRaises(OperationError) as ctx:
            undo_batch(self.store, first_batch.id, [first_batch.entries[0]["id"]])
        self.assertEqual(ctx.exception.code, "not_latest")
        self.assertEqual(ctx.exception.extra["blocking_batch_id"], second["batch_id"])
        self.assertTrue((self.root / "ABP-001.mp4").exists())

    def test_archived_batch_cannot_be_undone(self):
        batch_id = self.store.create_batch(
            self.root, "files", False, [{"source_rel": "ABP001.mp4", "target_rel": "ABP-001.mp4"}],
            undoable=False, status="archived", note="legacy import",
        )
        with self.assertRaises(OperationError) as ctx:
            undo_batch(self.store, batch_id)
        self.assertEqual(ctx.exception.code, "not_undoable")

    def test_custom_rules_are_applied_during_apply(self):
        self.touch("ABP001.mp4")
        rules = [CustomRule("prefix", "FAV-")]
        plan = self.plan(rules=rules)
        result = self.apply(plan, rules=rules)
        self.assertEqual(result["renamed"], 1)
        self.assertTrue((self.root / "FAV-ABP-001.mp4").exists())

    def test_recursive_apply_and_undo(self):
        self.touch("sub/SSIS00123.mp4")
        result = self.apply(scope="files", recursive=True)
        self.assertEqual(result["renamed"], 1)
        self.assertTrue((self.root / "sub" / "SSIS-123.mp4").exists())
        undo_batch(self.store)
        self.assertTrue((self.root / "sub" / "SSIS00123.mp4").exists())


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.ws = make_workspace("store")
        self.store = Store(self.ws.path / "test.db")

    def tearDown(self):
        self.ws.cleanup()

    def test_settings_and_options_roundtrip(self):
        self.assertEqual(self.store.export_settings()["options"], Options().to_dict())
        self.store.set_options(Options(clean_prefix=False, pad_digits=False))
        state = self.store.export_settings()
        self.assertFalse(state["options"]["clean_prefix"])
        self.assertFalse(state["options"]["pad_digits"])
        self.assertTrue(state["options"]["remove_hhb"])
        self.store.set_setting("last_folder", "C:/media")
        self.store.set_setting("scope", "folders")
        self.store.set_setting("recursive", True)
        state = self.store.export_settings()
        self.assertEqual(state["last_folder"], "C:/media")
        self.assertEqual(state["scope"], "folders")
        self.assertTrue(state["recursive"])

    def test_rules_roundtrip_and_dedupe(self):
        rules = [CustomRule("prefix", "A-"), CustomRule("suffix", "-B"), CustomRule("replace", "foo", "bar")]
        self.store.set_rules(rules)
        self.assertEqual(self.store.get_rules(), rules)
        cleaned = self.store.set_rules([CustomRule("prefix", "A-"), CustomRule("prefix", "A-")])
        self.assertEqual(len(cleaned), 1)
        self.assertEqual(len(self.store.get_rules()), 1)

    def test_history_ordering(self):
        first = self.store.create_batch("C:/a", "files", False, [{"source_rel": "a.mp4", "target_rel": "b.mp4"}])
        second = self.store.create_batch("C:/a", "files", False, [{"source_rel": "c.mp4", "target_rel": "d.mp4"}])
        batches = self.store.list_batches()
        self.assertEqual([batch.id for batch in batches], [second, first])
        self.assertEqual(self.store.latest_pending_batch().id, second)
        self.assertEqual(len(self.store.get_batch(first).entries), 1)

    def test_legacy_mdcx_cache_is_removed_on_open(self):
        db = self.ws.path / "legacy.db"
        # Simulate a database written by the discarded v3.0 MDCx experiment.
        connection = sqlite3.connect(str(db))
        connection.executescript(
            """
            CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            INSERT INTO settings(key, value) VALUES('mdcx', '{"home":"D:/tools/mdcx"}');
            INSERT INTO settings(key, value) VALUES('last_folder', '"C:/media"');
            CREATE TABLE metadata_cache (code TEXT PRIMARY KEY, payload TEXT NOT NULL, updated_at TEXT NOT NULL);
            INSERT INTO metadata_cache(code, payload, updated_at) VALUES('SSIS-123', '{}', '2027-01-01T00:00:00+00:00');
            """
        )
        connection.commit()
        connection.close()

        store = Store(db)
        self.assertIsNone(store.get_setting("mdcx"))
        self.assertEqual(store.get_setting("last_folder"), "C:/media")
        connection = sqlite3.connect(str(db))
        try:
            tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            self.assertNotIn("metadata_cache", tables)
            self.assertIn("batches", tables)
        finally:
            connection.close()


if __name__ == "__main__":
    unittest.main()
