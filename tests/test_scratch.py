import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from javpurifier.operations import OperationError  # noqa: E402
from javpurifier.scratch.recognition import (  # noqa: E402
    extract_code,
    normalize_key,
    suggest_actors,
)
from javpurifier.scratch.service import (  # noqa: E402
    add_alias,
    configure,
    get_state,
    organize,
    scan,
    undo_move,
)
from javpurifier.storage.store import Store  # noqa: E402
from support import make_workspace  # noqa: E402


class RecognitionTests(unittest.TestCase):
    def top(self, name, **kwargs):
        return suggest_actors(name, **kwargs)["best"]

    def test_actor_is_found_in_any_field_order(self):
        names = [
            "BKD-353-4K 大槻响 母子交配 - 奥州-盐原下乡路 - 日木大月。",
            "大槻响 BKD-353-4K 母子交配",
            "母子交配 大槻响 4K BKD-353",
            "BKD-353 母子交配 大槻响",
            "大槻响 母子交配 BKD-353-4K",
        ]
        for name in names:
            with self.subTest(name=name):
                best = self.top(name)
                self.assertIsNotNone(best)
                self.assertEqual(best["name"], "大槻ひびき")
                self.assertEqual(best["score"], 1.0)

    def test_katakana_hiragana_and_width_variants(self):
        for name in (
            "BKD-353 大槻ヒビキ 母子交配",
            "BKD-353 大槻ひびき 母子交配",
            "ＢＫＤ－３５３　大槻ヒビキ　母子交配",
            "BKD-353 大 槻 ひ び き 母子交配",
        ):
            with self.subTest(name=name):
                result = suggest_actors(name)
                self.assertEqual(result["best"]["name"], "大槻ひびき")
                self.assertEqual(result["best"]["score"], 1.0)

    def test_small_typo_still_yields_a_review_candidate(self):
        result = suggest_actors("母子交配 BKD-353 大槻ひひき 4K")
        self.assertIsNotNone(result["best"])
        self.assertEqual(result["best"]["name"], "大槻ひびき")
        self.assertLess(result["best"]["score"], 1.0)
        self.assertGreaterEqual(result["best"]["score"], 0.78)
        self.assertEqual(result["best"]["confidence"], "medium")

    def test_user_profile_aliases_override_the_seed_spelling(self):
        profiles = [
            {
                "key": normalize_key("大槻响"),
                "name": "大槻响",
                "category": "妻之味",
                "aliases": ["Hibiki"],
            }
        ]
        result = suggest_actors("BKD-353 Hibiki 母子交配", profiles)
        self.assertEqual(result["best"]["name"], "大槻响")
        self.assertEqual(result["best"]["category"], "妻之味")
        # The seed aliases are inherited even when the library uses a
        # different display spelling.
        self.assertEqual(suggest_actors("BKD-353 大槻ひびき", profiles)["best"]["name"], "大槻响")

    def test_ambiguous_exact_matches_are_flagged(self):
        profiles = [
            {"key": normalize_key("演员甲"), "name": "演员甲", "category": "", "aliases": ["大槻响"]},
            {"key": normalize_key("演员乙"), "name": "演员乙", "category": "", "aliases": ["大槻响"]},
        ]
        result = suggest_actors("BKD-353 大槻响 标题", profiles)
        self.assertTrue(result["ambiguous"])
        self.assertEqual(result["best"]["score"], 1.0)

    def test_unrelated_title_has_no_actor_candidate(self):
        self.assertIsNone(self.top("BKD-353 母子交配 4K 无演员字段"))

    def test_code_extraction_and_name_normalization(self):
        self.assertEqual(extract_code("BKD-353-4K 大槻响 母子交配"), "BKD-353")
        self.assertEqual(extract_code("fc2ppv1234567 标题"), "FC2-PPV-1234567")
        self.assertIsNone(extract_code("没有番号的文件夹"))
        self.assertEqual(normalize_key("大槻ヒビキ"), normalize_key("大槻ひびき"))
        self.assertEqual(normalize_key("大槻響"), normalize_key("大槻响"))


class ScratchServiceTests(unittest.TestCase):
    def setUp(self):
        self.ws = make_workspace("scratch")
        self.store = Store(self.ws.path / "test.db")
        self.library = self.ws.path / "verified"
        self.inbox = self.ws.path / "inbox"
        self.library.mkdir()
        self.inbox.mkdir()

    def tearDown(self):
        self.ws.cleanup()

    def make_work(self, name="BKD-353-4K 大槻响 母子交配 - 奥州-盐原下乡路 - 日木大月。", video="BKD-353-4K.mp4"):
        folder = self.inbox / name
        folder.mkdir()
        (folder / video).write_bytes(b"video-data")
        (folder / "poster.jpg").write_bytes(b"poster-data")
        (folder / "BKD-353-4K.chs.srt").write_text("subtitle", encoding="utf-8")
        return folder

    def configure_default(self):
        return configure(
            self.store,
            {"library_root": str(self.library), "inbox_paths": [str(self.inbox)]},
        )

    def test_configure_learns_categories_and_actors_then_scan_recognises(self):
        actor_folder = self.library / "妻之味" / "大槻响"
        actor_folder.mkdir(parents=True)
        work = self.make_work()
        state = self.configure_default()
        self.assertTrue(state["configured"])
        self.assertIn("妻之味", state["categories"])
        for category in ("熟之韵", "青柑", "形之美"):
            self.assertIn(category, state["categories"])
        profile = next(item for item in state["profiles"] if item["name"] == "大槻响")
        self.assertEqual(profile["category"], "妻之味")

        result = scan(self.store)
        self.assertEqual(result["total"], 1)
        item = result["items"][0]
        self.assertEqual(item["source"], str(work))
        self.assertEqual(item["status"], "ready")
        self.assertEqual(item["actor"], "大槻响")
        self.assertEqual(item["category"], "妻之味")
        self.assertEqual(item["code"], "BKD-353")
        self.assertEqual(item["poster"]["name"], "poster.jpg")
        self.assertEqual(item["video"]["name"], "BKD-353-4K.mp4")
        self.assertEqual(item["media"]["subtitles"], ["BKD-353-4K.chs.srt"])

    def test_alias_and_swapped_fields_move_into_existing_actor_folder(self):
        (self.library / "妻之味" / "大槻响").mkdir(parents=True)
        work = self.make_work()
        self.configure_default()
        scan(self.store)
        # Use the Japanese spelling as input; it must resolve to the existing
        # Chinese-spelled library actor instead of creating a duplicate folder.
        result = organize(self.store, str(work), "大槻ひびき", "妻之味")
        destination = self.library / "妻之味" / "大槻响" / work.name
        self.assertTrue(destination.is_dir())
        self.assertFalse(work.exists())
        self.assertEqual(result["move"]["actor"], "大槻响")
        self.assertTrue((destination / "poster.jpg").is_file())
        self.assertTrue((destination / "BKD-353-4K.chs.srt").is_file())
        profiles = [item for item in get_state(self.store)["profiles"] if item["name"] in ("大槻响", "大槻ひびき")]
        self.assertEqual(len(profiles), 1)
        self.assertEqual(profiles[0]["category"], "妻之味")

        undo = undo_move(self.store, result["move"]["id"])
        self.assertEqual(undo["move"]["state"], "undone")
        self.assertTrue(work.is_dir())
        self.assertFalse(destination.exists())
        self.assertTrue((work / "poster.jpg").is_file())

    def test_new_actor_gets_category_and_undo_reverts_the_learning(self):
        work = self.make_work("BKD-600 完全未知人物 标题", "BKD-600.mp4")
        self.configure_default()
        scan_result = scan(self.store)
        item = scan_result["items"][0]
        self.assertIn(item["status"], {"unresolved", "review"})
        result = organize(self.store, str(work), "完全未知人物", "新大类")
        destination = self.library / "新大类" / "完全未知人物" / work.name
        self.assertTrue(destination.is_dir())
        state = get_state(self.store)
        self.assertIn("新大类", state["categories"])
        profile = next(p for p in state["profiles"] if p["name"] == "完全未知人物")
        self.assertEqual(profile["category"], "新大类")

        undo_move(self.store, result["move"]["id"])
        self.assertTrue(work.is_dir())
        self.assertFalse(destination.exists())
        self.assertFalse(any(p["name"] == "完全未知人物" for p in get_state(self.store)["profiles"]))

    def test_actor_category_conflict_is_rejected_without_moving(self):
        self.make_work()
        work2 = self.make_work("BKD-354-4K 大槻响 第二部", "BKD-354-4K.mp4")
        self.configure_default()
        first = self.make_work("BKD-355-4K 大槻响 第三部", "BKD-355-4K.mp4")
        organize(self.store, str(first), "大槻响", "妻之味")
        with self.assertRaises(OperationError) as ctx:
            organize(self.store, str(work2), "大槻响", "熟之韵")
        self.assertEqual(ctx.exception.code, "actor_category_conflict")
        self.assertTrue(work2.is_dir())

    def test_existing_destination_is_never_overwritten(self):
        work = self.make_work()
        destination = self.library / "妻之味" / "大槻响" / work.name
        destination.mkdir(parents=True)
        marker = destination / "keep.txt"
        marker.write_text("keep", encoding="utf-8")
        self.configure_default()
        with self.assertRaises(OperationError) as ctx:
            organize(self.store, str(work), "大槻响", "妻之味")
        self.assertEqual(ctx.exception.code, "exists")
        self.assertTrue(work.is_dir())
        self.assertEqual(marker.read_text(encoding="utf-8"), "keep")
        self.assertFalse((self.library / "妻之味" / "大槻响" / work.name / "poster.jpg").exists())

    def test_source_and_path_components_are_validated(self):
        work = self.make_work()
        self.configure_default()
        nested = self.inbox / "nested" / "deeper" / "work"
        nested.mkdir(parents=True)
        with self.assertRaises(OperationError) as ctx:
            organize(self.store, str(nested), "大槻响", "妻之味")
        self.assertEqual(ctx.exception.code, "not_in_inbox")
        for actor, category in (("../逃逸", "妻之味"), ("大槻响", ".."), ("大槻响", "a/b"), ("", "妻之味")):
            with self.subTest(actor=actor, category=category):
                with self.assertRaises(OperationError):
                    organize(self.store, str(work), actor, category)
        self.assertTrue(work.is_dir())

    def test_undo_keeps_destination_when_original_name_is_occupied(self):
        work = self.make_work()
        self.configure_default()
        result = organize(self.store, str(work), "大槻响", "妻之味")
        destination = self.library / "妻之味" / "大槻响" / work.name
        work.mkdir()
        (work / "new.txt").write_text("new", encoding="utf-8")
        with self.assertRaises(OperationError) as ctx:
            undo_move(self.store, result["move"]["id"])
        self.assertEqual(ctx.exception.code, "exists")
        self.assertTrue(destination.is_dir())
        self.assertTrue((work / "new.txt").is_file())
        self.assertEqual(self.store.get_scratch_move(result["move"]["id"])["state"], "applied")

    def test_scan_skips_non_work_folders_and_orphan_files(self):
        self.make_work()
        (self.inbox / "readme.txt").write_text("x", encoding="utf-8")
        empty = self.inbox / "BKD-999 大槻响 没有视频"
        empty.mkdir()
        (empty / "poster.jpg").write_bytes(b"poster")
        self.configure_default()
        result = scan(self.store)
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["items"][0]["folder"], "BKD-353-4K 大槻响 母子交配 - 奥州-盐原下乡路 - 日木大月。")

    def test_actor_work_video_layout_uses_actor_folder_as_a_hint(self):
        (self.library / "妻之味" / "大槻响").mkdir(parents=True)
        container = self.inbox / "大槻响"
        work = container / "BKD-353-4K"
        work.mkdir(parents=True)
        (work / "BKD-353-4K.mp4").write_bytes(b"video")
        (work / "poster.jpg").write_bytes(b"poster")
        (work / "BKD-353-4K.chs.srt").write_text("subtitle", encoding="utf-8")
        self.configure_default()

        result = scan(self.store)
        self.assertEqual(result["total"], 1)
        item = result["items"][0]
        self.assertEqual(item["source"], str(work))
        self.assertEqual(item["folder"], "BKD-353-4K")
        self.assertEqual(item["actor_context"], "大槻响")
        self.assertEqual(item["layout"], "actor-work")
        # The work folder itself contains no actor string; the actor name comes
        # from the surrounding actor folder.
        self.assertEqual(item["actor"], "大槻响")
        self.assertEqual(item["status"], "ready")
        self.assertEqual(item["category"], "妻之味")
        self.assertEqual(item["code"], "BKD-353")
        self.assertEqual(item["poster"]["name"], "poster.jpg")
        self.assertEqual(item["media"]["subtitles"], ["BKD-353-4K.chs.srt"])

        moved = organize(self.store, str(work), "大槻响", "妻之味")
        destination = self.library / "妻之味" / "大槻响" / "BKD-353-4K"
        self.assertTrue(destination.is_dir())
        self.assertFalse(work.exists())
        self.assertEqual(moved["move"]["work_name"], "BKD-353-4K")
        self.assertEqual(scan(self.store)["total"], 0)

        undo_move(self.store, moved["move"]["id"])
        self.assertTrue(work.is_dir())
        self.assertFalse(destination.exists())
        self.assertTrue((container / "BKD-353-4K" / "poster.jpg").is_file())

    def test_direct_work_with_nested_extras_is_not_scanned_twice(self):
        work = self.make_work("BKD-400 大槻响 标题", "BKD-400.mp4")
        bonus = work / "extras" / "bonus"
        bonus.mkdir(parents=True)
        (bonus / "bonus.mp4").write_bytes(b"bonus")
        self.configure_default()
        result = scan(self.store)
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["items"][0]["source"], str(work))

    def test_actor_work_layout_preserves_literal_actor_folder_for_seed_alias(self):
        # Empty library: the seed knows 大槻响 ↔ 大槻ひびき, but the MDCx actor
        # folder spelling should be used for the new folder when no profile
        # already chooses a canonical name.
        work = self.inbox / "大槻响" / "BKD-410-4K"
        work.mkdir(parents=True)
        (work / "BKD-410-4K.mp4").write_bytes(b"video")
        self.configure_default()
        result = scan(self.store)
        item = result["items"][0]
        self.assertEqual(item["actor"], "大槻响")
        self.assertEqual(item["status"], "needs_category")
        moved = organize(self.store, str(work), item["actor"], "妻之味")
        self.assertEqual(moved["move"]["actor"], "大槻响")
        self.assertTrue((self.library / "妻之味" / "大槻响" / "BKD-410-4K").is_dir())

    def test_actor_work_layout_uses_unknown_actor_folder_as_review_candidate(self):
        work = self.inbox / "某位新演员" / "BKD-411"
        work.mkdir(parents=True)
        (work / "BKD-411.mp4").write_bytes(b"video")
        self.configure_default()
        item = scan(self.store)["items"][0]
        self.assertEqual(item["actor"], "某位新演员")
        self.assertEqual(item["status"], "review")
        self.assertEqual(item["candidates"][0]["name"], "某位新演员")
        self.assertEqual(item["candidates"][0]["confidence"], "medium")

    def test_nested_layout_deeper_than_actor_work_is_not_treated_as_a_work(self):
        deep_work = self.inbox / "某演员" / "某合集" / "BKD-401"
        deep_work.mkdir(parents=True)
        (deep_work / "BKD-401.mp4").write_bytes(b"video")
        self.configure_default()
        result = scan(self.store)
        self.assertEqual(result["total"], 0)
        with self.assertRaises(OperationError) as ctx:
            organize(self.store, str(deep_work), "大槻响", "妻之味")
        self.assertEqual(ctx.exception.code, "not_in_inbox")

    def test_added_alias_improves_recognition_and_respects_conflicts(self):
        self.configure_default()
        result = add_alias(self.store, "测试演员甲", "甲姐")
        self.assertEqual(result["actor"]["name"], "测试演员甲")
        self.assertIn("甲姐", result["actor"]["aliases"])
        work = self.make_work("BKD-700 甲姐 标题", "BKD-700.mp4")
        scan_result = scan(self.store)
        item = next(entry for entry in scan_result["items"] if entry["folder"] == work.name)
        self.assertEqual(item["actor"], "测试演员甲")
        self.assertEqual(item["status"], "needs_category")

        add_alias(self.store, "测试演员乙", "乙姐")
        with self.assertRaises(OperationError) as ctx:
            add_alias(self.store, "测试演员乙", "甲姐")
        self.assertEqual(ctx.exception.code, "alias_conflict")


if __name__ == "__main__":
    unittest.main()
