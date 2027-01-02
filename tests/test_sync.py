import os
import pathlib
import sys
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from javpurifier.storage.store import Store  # noqa: E402
from javpurifier.sync.engine import (  # noqa: E402
    TRASH_DIR_NAME,
    SyncError,
    apply_sync,
    plan_sync,
)
from javpurifier.sync.service import SyncService, SyncWatcher  # noqa: E402
from javpurifier.sync import service as sync_service_module  # noqa: E402
from support import make_workspace  # noqa: E402


class SyncEngineTests(unittest.TestCase):
    def setUp(self):
        self.ws = make_workspace("sync")
        self.base = self.ws.path
        self.source = self.base / "CloudDrive" / "verified"
        self.target = self.base / "SA" / "verified"
        self.source.mkdir(parents=True)
        self.target.mkdir(parents=True)

    def tearDown(self):
        self.ws.cleanup()

    def write(self, root, rel, content):
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, str):
            content = content.encode("utf-8")
        path.write_bytes(content)
        return path

    def seed_work(self):
        folder = "妻之味/水户香奈/JUL-731 水户香奈 直到真正大学留级之前 都想沉醉在人妻的温柔乡"
        video = self.write(
            self.source, f"{folder}/JUL-731.mp4", b"video-bytes-" * 100
        )
        self.write(self.source, f"{folder}/JUL-731.nfo", "<movie><title>JUL-731</title></movie>")
        self.write(self.source, f"{folder}/poster.jpg", b"poster-bytes")
        self.write(self.source, f"{folder}/fanart.jpg", b"fanart-bytes")
        self.write(self.source, f"{folder}/JUL-731.chs.srt", "subtitle")
        return folder, video

    def test_initial_mirror_copies_metadata_and_converts_video_to_strm(self):
        folder, video = self.seed_work()
        self.write(self.target, "stale/old.nfo", "old")
        self.write(self.target, "orphan.strm", "/old/path.mp4\n")
        plan = plan_sync(self.source, self.target)
        self.assertTrue(plan.has_changes)
        self.assertEqual(plan.counts["strm_create"], 1)
        self.assertEqual(plan.counts["copy_create"], 4)
        self.assertEqual(plan.counts["cleanup_roots"], 2)
        self.assertFalse((self.target / folder).exists())

        result = apply_sync(self.source, self.target, plan)
        target_folder = self.target / folder
        self.assertFalse((target_folder / "JUL-731.mp4").exists())
        target_strm = target_folder / "JUL-731.strm"
        self.assertEqual(target_strm.read_bytes(), (str(video) + "\n").encode("utf-8"))
        self.assertEqual((target_folder / "JUL-731.nfo").read_text(encoding="utf-8"), "<movie><title>JUL-731</title></movie>")
        self.assertEqual((target_folder / "poster.jpg").read_bytes(), b"poster-bytes")
        self.assertEqual((target_folder / "fanart.jpg").read_bytes(), b"fanart-bytes")
        self.assertEqual((target_folder / "JUL-731.chs.srt").read_text(encoding="utf-8"), "subtitle")
        # Target-only content is moved to the recovery trash, not kept in the mirror.
        self.assertFalse((self.target / "stale").exists())
        self.assertFalse((self.target / "orphan.strm").exists())
        self.assertTrue(result["trashed_roots"])
        run_trash = self.target / TRASH_DIR_NAME / result["trash_run"]
        self.assertTrue((run_trash / "trash" / "stale" / "old.nfo").exists())
        self.assertTrue((run_trash / "trash" / "orphan.strm").exists())

        second = plan_sync(self.source, self.target)
        self.assertEqual(second.counts["total_changes"], 0)
        self.assertEqual(second.counts["files_unchanged"], 5)
        second_result = apply_sync(self.source, self.target, second)
        self.assertEqual(second_result["writes"], 0)
        self.assertEqual(second_result["trash_run"], "")

    def test_renamed_folder_and_updated_metadata_leave_no_stale_target_paths(self):
        folder, video = self.seed_work()
        apply_sync(self.source, self.target, plan_sync(self.source, self.target))
        old_folder = self.source / folder
        new_folder_name = "JUL-731 水户香奈 新标题"
        new_folder = old_folder.parent / new_folder_name
        old_folder.rename(new_folder)
        video_old = new_folder / "JUL-731.mp4"
        video_new = new_folder / "JUL-731 新标题.mp4"
        video_old.rename(video_new)
        (new_folder / "JUL-731.nfo").write_text("<movie><title>New</title></movie>", encoding="utf-8")
        (new_folder / "JUL-731.chs.srt").unlink()
        (new_folder / "cover.jpg").write_bytes(b"cover-bytes")

        plan = plan_sync(self.source, self.target)
        result = apply_sync(self.source, self.target, plan)
        target_new = self.target / "妻之味" / "水户香奈" / new_folder_name
        self.assertFalse((self.target / "妻之味" / "水户香奈" / folder.rsplit("/", 1)[1]).exists())
        self.assertFalse((target_new / "JUL-731.mp4").exists())
        self.assertEqual((target_new / "JUL-731 新标题.strm").read_bytes(), (str(video_new) + "\n").encode("utf-8"))
        self.assertFalse((target_new / "JUL-731.strm").exists())
        self.assertEqual((target_new / "JUL-731.nfo").read_text(encoding="utf-8"), "<movie><title>New</title></movie>")
        self.assertFalse((target_new / "JUL-731.chs.srt").exists())
        self.assertEqual((target_new / "cover.jpg").read_bytes(), b"cover-bytes")
        self.assertTrue(result["trash_run"])
        # The deleted/renamed old folder is recoverable from trash.
        trash = self.target / TRASH_DIR_NAME / result["trash_run"] / "trash"
        self.assertTrue(any(trash.rglob("JUL-731.strm")))

    def test_same_size_metadata_update_is_detected_by_newer_source_mtime(self):
        folder, _video = self.seed_work()
        apply_sync(self.source, self.target, plan_sync(self.source, self.target))
        source_nfo = self.source / folder / "JUL-731.nfo"
        target_nfo = self.target / folder / "JUL-731.nfo"
        original_size = source_nfo.stat().st_size
        source_nfo.write_text("<movie><title>JUL-732</title></movie>", encoding="utf-8")
        self.assertEqual(source_nfo.stat().st_size, original_size)
        stamp = time.time() + 5
        os.utime(source_nfo, (stamp, stamp))

        plan = plan_sync(self.source, self.target)
        self.assertEqual(plan.counts["copy_update"], 1)
        apply_sync(self.source, self.target, plan)
        self.assertEqual(target_nfo.read_text(encoding="utf-8"), "<movie><title>JUL-732</title></movie>")
        self.assertEqual(plan_sync(self.source, self.target).counts["total_changes"], 0)

    def test_file_rename_delete_and_update_in_a_stable_folder(self):
        folder, _video = self.seed_work()
        apply_sync(self.source, self.target, plan_sync(self.source, self.target))
        source_folder = self.source / folder
        (source_folder / "poster.jpg").rename(source_folder / "cover.jpg")
        (source_folder / "fanart.jpg").unlink()
        (source_folder / "JUL-731.nfo").write_text("updated", encoding="utf-8")
        (source_folder / "new.txt").write_text("new", encoding="utf-8")
        result = apply_sync(self.source, self.target, plan_sync(self.source, self.target))
        target_folder = self.target / folder
        self.assertFalse((target_folder / "poster.jpg").exists())
        self.assertFalse((target_folder / "fanart.jpg").exists())
        self.assertEqual((target_folder / "cover.jpg").read_bytes(), b"poster-bytes")
        self.assertEqual((target_folder / "JUL-731.nfo").read_text(encoding="utf-8"), "updated")
        self.assertEqual((target_folder / "new.txt").read_text(encoding="utf-8"), "new")
        trash = self.target / TRASH_DIR_NAME / result["trash_run"] / "trash"
        self.assertTrue((trash / folder / "poster.jpg").exists())
        self.assertTrue((trash / folder / "fanart.jpg").exists())

    def test_type_conflicts_are_moved_to_trash_before_writing(self):
        self.write(self.source, "A/B.nfo", "B")
        self.write(self.source, "C.mp4", b"video")
        self.write(self.target, "A", "target file blocks a source directory")
        self.write(self.target, "C.strm/extra.txt", "target directory blocks the expected strm file")
        plan = plan_sync(self.source, self.target)
        self.assertEqual(set(plan.conflict_roots), {"A", "C.strm"})
        self.assertNotIn("dirs", plan.to_dict())
        result = apply_sync(self.source, self.target, plan)
        self.assertTrue((self.target / "A" / "B.nfo").is_file())
        self.assertEqual((self.target / "C.strm").read_bytes(), (str(self.source / "C.mp4") + "\n").encode("utf-8"))
        trash = self.target / TRASH_DIR_NAME / result["trash_run"] / "trash"
        self.assertEqual((trash / "A").read_text(encoding="utf-8"), "target file blocks a source directory")
        self.assertEqual((trash / "C.strm" / "extra.txt").read_text(encoding="utf-8"), "target directory blocks the expected strm file")

    def test_empty_source_guard_requires_explicit_confirmation(self):
        folder, _video = self.seed_work()
        apply_sync(self.source, self.target, plan_sync(self.source, self.target))
        import shutil

        shutil.rmtree(self.source / "妻之味")
        plan = plan_sync(self.source, self.target)
        self.assertTrue(plan.source_empty)
        self.assertTrue(plan.empty_source_blocked)
        with self.assertRaises(SyncError) as ctx:
            apply_sync(self.source, self.target, plan)
        self.assertEqual(ctx.exception.code, "empty_source")
        self.assertTrue((self.target / folder).is_dir())
        apply_sync(self.source, self.target, plan, confirm_empty_source=True)
        self.assertFalse((self.target / "妻之味").exists())

    def test_temp_and_hidden_files_are_ignored(self):
        self.write(self.source, "JUL-731.mp4", b"video")
        self.write(self.source, "poster.jpg.tmp", b"temp")
        self.write(self.source, "poster.jpg.part", b"partial")
        self.write(self.source, ".DS_Store", b"hidden")
        self.write(self.source, "Thumbs.db", b"system")
        plan = plan_sync(self.source, self.target)
        self.assertEqual(plan.counts["source_files"], 1)
        apply_sync(self.source, self.target, plan)
        target_names = sorted(item.name for item in self.target.iterdir() if item.name != TRASH_DIR_NAME)
        self.assertEqual(target_names, ["JUL-731.strm"])

    def test_two_videos_with_same_stem_are_rejected(self):
        self.write(self.source, "A.mp4", b"a")
        self.write(self.source, "A.mkv", b"b")
        with self.assertRaises(SyncError) as ctx:
            plan_sync(self.source, self.target)
        self.assertEqual(ctx.exception.code, "target_collision")

    def test_stale_source_plan_is_rejected(self):
        self.write(self.source, "A.mp4", b"a")
        plan = plan_sync(self.source, self.target)
        self.write(self.source, "A.mp4", b"changed")
        with self.assertRaises(SyncError) as ctx:
            apply_sync(self.source, self.target, plan)
        self.assertEqual(ctx.exception.code, "source_changed")

    def test_old_trash_runs_are_pruned_but_recent_ones_remain(self):
        self.write(self.source, "A.mp4", b"a")
        apply_sync(self.source, self.target, plan_sync(self.source, self.target))
        old = self.target / TRASH_DIR_NAME / "20200101T000000-old"
        old.mkdir(parents=True)
        (old / "junk.txt").write_text("old", encoding="utf-8")
        stamp = time.time() - 40 * 86400
        os.utime(old, (stamp, stamp))
        self.write(self.target, "orphan.txt", "target-only")
        apply_sync(self.source, self.target, plan_sync(self.source, self.target), retention_days=30)
        self.assertFalse(old.exists())


class SyncServiceAndWatcherTests(unittest.TestCase):
    def setUp(self):
        self.ws = make_workspace("syncservice")
        self.base = self.ws.path
        self.source = self.base / "source"
        self.target = self.base / "target"
        self.source.mkdir()
        self.target.mkdir()
        self.store = Store(self.base / "test.db")
        self.service = SyncService(self.store)

    def tearDown(self):
        self.ws.cleanup()

    def write(self, root, rel, content):
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
        return path

    def add_mapping(self, **kwargs):
        return self.service.add_mapping(
            {
                "name": kwargs.pop("name", "main"),
                "source_path": str(self.source),
                "target_path": str(self.target),
                **kwargs,
            }
        )

    def test_mapping_crud_validation_and_state(self):
        mapping = self.add_mapping(settle_seconds=7)
        self.assertEqual(mapping["status"], "baseline_required")
        self.assertEqual(mapping["settle_seconds"], 7)
        with self.assertRaises(SyncError) as ctx:
            self.add_mapping()
        self.assertEqual(ctx.exception.code, "mapping_exists")
        updated = self.service.update_mapping(mapping["id"], {"settle_seconds": 12, "auto_sync": False})
        self.assertEqual(updated["settle_seconds"], 12)
        self.assertFalse(updated["auto_sync"])
        states = self.service.get_state()
        self.assertEqual(len(states["mappings"]), 1)
        self.assertFalse(states["watcher"]["running"])
        self.assertTrue(self.service.delete_mapping(mapping["id"]))
        self.assertEqual(self.service.get_state()["mappings"], [])
        with self.assertRaises(SyncError) as ctx:
            self.service.add_mapping(
                {"source_path": str(self.source), "target_path": str(self.source), "name": "bad"}
            )
        self.assertEqual(ctx.exception.code, "path_overlap")

    def test_slow_read_only_plan_does_not_block_state_reads(self):
        self.write(self.source, "A.mp4", b"video")
        mapping = self.add_mapping(settle_seconds=10)
        started = threading.Event()
        release = threading.Event()
        original = sync_service_module.plan_sync

        def slow_plan(*args, **kwargs):
            started.set()
            release.wait(5)
            return original(*args, **kwargs)

        with mock.patch.object(sync_service_module, "plan_sync", side_effect=slow_plan):
            thread = threading.Thread(target=lambda: self.service.plan(mapping["id"]), daemon=True)
            thread.start()
            try:
                self.assertTrue(started.wait(3))
                started_at = time.monotonic()
                state = self.service.get_state()
                self.assertLess(time.monotonic() - started_at, 1.0)
                self.assertEqual(len(state["mappings"]), 1)
            finally:
                release.set()
                thread.join(timeout=5)
            self.assertFalse(thread.is_alive())

    def test_manual_run_records_baseline_and_history(self):
        self.write(self.source, "A.mp4", b"video")
        mapping = self.add_mapping(settle_seconds=10)
        plan = self.service.plan(mapping["id"])
        self.assertEqual(plan["counts"]["strm_create"], 1)
        outcome = self.service.run(mapping["id"])
        self.assertEqual(outcome["result"]["status"], "succeeded")
        self.assertEqual((self.target / "A.strm").read_bytes(), (str(self.source / "A.mp4") + "\n").encode("utf-8"))
        mapping = self.store.get_sync_mapping(mapping["id"])
        self.assertTrue(mapping["last_source_hash"])
        self.assertEqual(mapping["status"], "idle")
        runs = self.store.list_sync_runs(mapping["id"])
        self.assertEqual(runs[0]["status"], "succeeded")
        self.assertEqual(runs[0]["trigger"], "manual")

    def test_watcher_requires_baseline_then_waits_for_settle_and_syncs(self):
        self.write(self.source, "A.mp4", b"v1")
        mapping = self.add_mapping(settle_seconds=10)
        watcher = SyncWatcher(self.service, poll_seconds=0.2, clock=lambda: 0.0, retry_seconds=60)
        self.assertEqual(watcher.poll_once(now=100.0)[str(mapping["id"])], "baseline_required")
        self.assertFalse((self.target / "A.strm").exists())
        self.service.run(mapping["id"])
        self.assertEqual((self.target / "A.strm").read_bytes(), (str(self.source / "A.mp4") + "\n").encode("utf-8"))

        self.write(self.source, "B.nfo", "new metadata")
        self.assertEqual(watcher.poll_once(now=101.0)[str(mapping["id"])], "pending")
        self.assertFalse((self.target / "B.nfo").exists())
        self.assertEqual(watcher.poll_once(now=105.0)[str(mapping["id"])], "pending")
        self.assertFalse((self.target / "B.nfo").exists())
        self.assertEqual(watcher.poll_once(now=112.0)[str(mapping["id"])], "synced")
        self.assertEqual((self.target / "B.nfo").read_text(encoding="utf-8"), "new metadata")
        self.assertEqual(self.store.get_sync_mapping(mapping["id"])["status"], "idle")
        # A stable snapshot after the sync does not trigger repeated work.
        self.assertEqual(watcher.poll_once(now=120.0)[str(mapping["id"])], "idle")

    def test_watcher_resets_settle_timer_when_mdcx_changes_more_files(self):
        self.write(self.source, "A.mp4", b"v1")
        mapping = self.add_mapping(settle_seconds=10)
        watcher = SyncWatcher(self.service, poll_seconds=0.2, clock=lambda: 0.0)
        watcher.poll_once(now=0.0)
        self.service.run(mapping["id"])
        self.write(self.source, "B.nfo", "partial")
        self.assertEqual(watcher.poll_once(now=10.0)[str(mapping["id"])], "pending")
        self.write(self.source, "B.nfo", "complete now")
        self.assertEqual(watcher.poll_once(now=15.0)[str(mapping["id"])], "pending")
        self.assertEqual(watcher.poll_once(now=20.0)[str(mapping["id"])], "pending")
        self.assertEqual(watcher.poll_once(now=26.0)[str(mapping["id"])], "synced")
        self.assertEqual((self.target / "B.nfo").read_text(encoding="utf-8"), "complete now")

    def test_watcher_ignores_temp_files_and_empty_source_blocks(self):
        self.write(self.source, "A.mp4", b"v1")
        mapping = self.add_mapping(settle_seconds=5)
        watcher = SyncWatcher(self.service, poll_seconds=0.2, clock=lambda: 0.0)
        watcher.poll_once(now=0.0)
        self.service.run(mapping["id"])
        self.write(self.source, "poster.jpg.tmp", b"partial")
        self.assertEqual(watcher.poll_once(now=10.0)[str(mapping["id"])], "idle")
        # An empty source after a mount problem must not wipe the target automatically.
        (self.source / "A.mp4").unlink()
        self.assertEqual(watcher.poll_once(now=20.0)[str(mapping["id"])], "pending")
        outcome = watcher.poll_once(now=30.0)
        self.assertEqual(outcome[str(mapping["id"])], "blocked")
        self.assertTrue((self.target / "A.strm").exists())
        self.assertEqual(self.store.get_sync_mapping(mapping["id"])["status"], "blocked")

    def test_watcher_compensates_for_changes_made_while_service_was_offline(self):
        self.write(self.source, "A.mp4", b"v1")
        mapping = self.add_mapping(settle_seconds=6)
        self.service.run(mapping["id"])  # last successful baseline before downtime
        self.write(self.source, "B.nfo", "written while watcher was offline")
        watcher = SyncWatcher(self.service, poll_seconds=0.2, clock=lambda: 0.0)
        self.assertEqual(watcher.poll_once(now=100.0)[str(mapping["id"])], "pending")
        self.assertFalse((self.target / "B.nfo").exists())
        self.assertEqual(watcher.poll_once(now=105.0)[str(mapping["id"])], "pending")
        self.assertEqual(watcher.poll_once(now=107.0)[str(mapping["id"])], "synced")
        self.assertEqual(
            (self.target / "B.nfo").read_text(encoding="utf-8"),
            "written while watcher was offline",
        )

    def test_missing_or_overlapping_roots_are_rejected(self):
        with self.assertRaises(SyncError) as ctx:
            self.service.add_mapping(
                {"source_path": str(self.source), "target_path": str(self.base / "missing")}
            )
        self.assertEqual(ctx.exception.code, "target_missing")
        nested_target = self.source / "nested"
        nested_target.mkdir()
        with self.assertRaises(SyncError) as ctx:
            self.service.add_mapping(
                {"source_path": str(self.source), "target_path": str(nested_target)}
            )
        self.assertEqual(ctx.exception.code, "path_overlap")


if __name__ == "__main__":
    unittest.main()
