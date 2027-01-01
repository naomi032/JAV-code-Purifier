import configparser
import json
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from javpurifier.core.models import CustomRule, Options  # noqa: E402
from javpurifier.migrate import MigrationError, import_legacy  # noqa: E402
from javpurifier.storage.store import Store  # noqa: E402
from support import make_workspace  # noqa: E402


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.ws = make_workspace("migrate")
        self.legacy = self.ws.path / "legacy"
        self.legacy.mkdir()
        self.store = Store(self.ws.path / "test.db")

    def tearDown(self):
        self.ws.cleanup()

    def write_main_files(self):
        config = configparser.ConfigParser()
        config["Settings"] = {"last_path": "D:\\Media\\Library"}
        with open(self.legacy / "config.ini", "w", encoding="utf-8") as handle:
            config.write(handle)
        state = {
            "replace_00": 1,
            "remove_prefix": 0,
            "remove_hhb": 1,
            "retain_digits": 0,
            "retain_format": 1,
        }
        (self.legacy / "state.json").write_text(json.dumps(state), encoding="utf-8")
        (self.legacy / "history.json").write_text(
            json.dumps([["SSIS00123.mp4", "SSIS-123.mp4"], ["ABP001.mp4", "ABP-001.mp4"]]),
            encoding="utf-8",
        )

    def test_missing_directory(self):
        with self.assertRaises(MigrationError):
            import_legacy(self.store, str(self.ws.path / "nope"))

    def test_empty_directory(self):
        with self.assertRaises(MigrationError):
            import_legacy(self.store, str(self.legacy))

    def test_import_main_format(self):
        self.write_main_files()
        summary = import_legacy(self.store, str(self.legacy))
        self.assertFalse(summary["already_imported"])
        self.assertTrue(summary["options_imported"])
        self.assertEqual(summary["history_entries"], 2)
        self.assertEqual(summary["batches_created"], 1)
        self.assertEqual(summary["last_folder_imported"], "D:\\Media\\Library")

        settings = self.store.export_settings()
        self.assertFalse(settings["options"]["clean_prefix"])
        self.assertTrue(settings["options"]["remove_hhb"])
        self.assertFalse(settings["options"]["pad_digits"])
        self.assertEqual(settings["last_folder"], "D:\\Media\\Library")
        self.assertEqual(settings["scope"], "files")
        self.assertFalse(settings["recursive"])

        batches = self.store.list_batches()
        self.assertEqual(len(batches), 1)
        self.assertEqual(batches[0].status, "archived")
        self.assertFalse(batches[0].undoable)
        self.assertEqual(batches[0].folder, "D:\\Media\\Library")
        self.assertEqual([entry["source_rel"] for entry in batches[0].entries], ["SSIS00123.mp4", "ABP001.mp4"])

    def test_import_is_idempotent(self):
        self.write_main_files()
        import_legacy(self.store, str(self.legacy))
        second = import_legacy(self.store, str(self.legacy))
        self.assertTrue(second["already_imported"])
        self.assertEqual(len(self.store.list_batches()), 1)
        self.assertEqual(len(import_legacy(self.store, str(self.legacy))["warnings"]), 1)

    def test_import_beta_state_and_dict_history(self):
        state = {
            "replace_00": True,
            "remove_prefix": True,
            "remove_hhb": False,
            "retain_digits": True,
            "retain_format": True,
            "rename_mode": "folders",
            "custom_prefix": "FAV-",
            "custom_suffix": "-HD",
        }
        (self.legacy / "state.json").write_text(json.dumps(state), encoding="utf-8")
        (self.legacy / "custom_rules.json").write_text(
            json.dumps([["PREFIX", "OLD-"], ["foo", "bar"], ["SUFFIX", "-HD"]]), encoding="utf-8"
        )
        history = {
            "C:\\Media\\SSIS00123.mp4": [["2024-08-01 10:00:00", "C:\\Media\\SSIS-123.mp4"]],
            "D:\\Other\\ABP001.mp4": [["2024-08-02 10:00:00", "D:\\Other\\ABP-001.mp4"]],
        }
        (self.legacy / "history.json").write_text(json.dumps(history), encoding="utf-8")

        summary = import_legacy(self.store, str(self.legacy))
        self.assertEqual(summary["history_entries"], 2)
        self.assertEqual(summary["batches_created"], 2)
        settings = self.store.export_settings()
        self.assertEqual(settings["scope"], "folders")
        self.assertTrue(settings["recursive"])

        rules = self.store.get_rules()
        self.assertIn(CustomRule("prefix", "FAV-"), rules)
        self.assertIn(CustomRule("suffix", "-HD"), rules)
        self.assertIn(CustomRule("prefix", "OLD-"), rules)
        self.assertIn(CustomRule("replace", "foo", "bar"), rules)
        # Duplicate suffix entries are merged.
        self.assertEqual([rule.kind for rule in rules], ["prefix", "suffix", "prefix", "replace"])

        batches = {batch.folder: batch for batch in self.store.list_batches()}
        self.assertIn("C:/Media", batches)
        self.assertIn("D:/Other", batches)
        self.assertTrue(all(batch.status == "archived" for batch in batches.values()))
        self.assertEqual(batches["C:/Media"].entries[0]["target_rel"], "SSIS-123.mp4")

    def test_existing_rules_are_preserved_and_merged(self):
        self.store.set_rules([CustomRule("replace", "keep", "me")])
        (self.legacy / "state.json").write_text(json.dumps({"custom_prefix": "NEW-"}), encoding="utf-8")
        import_legacy(self.store, str(self.legacy))
        rules = self.store.get_rules()
        self.assertEqual(rules[0], CustomRule("replace", "keep", "me"))
        self.assertIn(CustomRule("prefix", "NEW-"), rules)

    def test_overwrite_settings_flag(self):
        self.store.set_options(Options(clean_prefix=True, remove_hhb=True, pad_digits=True, clean_decorations=True))
        self.store.set_setting("last_folder", "C:/old")
        self.write_main_files()
        import_legacy(self.store, str(self.legacy), overwrite_settings=True)
        settings = self.store.export_settings()
        self.assertFalse(settings["options"]["clean_prefix"])
        self.assertEqual(settings["last_folder"], "D:\\Media\\Library")


if __name__ == "__main__":
    unittest.main()
