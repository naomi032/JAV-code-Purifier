import json
import pathlib
import shutil
import sys
import threading
import unittest
import urllib.error
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from javpurifier.storage.store import Store  # noqa: E402
from javpurifier.web.server import create_server  # noqa: E402
from support import make_workspace  # noqa: E402


class SyncApiTests(unittest.TestCase):
    def setUp(self):
        self.ws = make_workspace("syncapi")
        self.store = Store(self.ws.path / "test.db")
        self.server = create_server(self.store, "127.0.0.1", 0, watch_sync=False)
        self.thread = threading.Thread(
            target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
        )
        self.thread.start()
        self.port = self.server.server_address[1]
        self.source = self.ws.path / "source"
        self.target = self.ws.path / "target"
        self.source.mkdir()
        self.target.mkdir()
        self.folder = "妻之味/水户香奈/JUL-731 示例"
        self.write_source("adult/verified")

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)
        self.ws.cleanup()

    def write_source(self, prefix):
        folder = self.source / prefix / self.folder
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "JUL-731.mp4").write_bytes(b"video")
        (folder / "JUL-731.nfo").write_text("<movie/>", encoding="utf-8")
        (folder / "poster.jpg").write_bytes(b"poster")

    def request(self, method, path, body=None):
        url = f"http://127.0.0.1:{self.port}{path}"
        data = json.dumps(body).encode("utf-8") if body is not None else None
        request = urllib.request.Request(url, data=data, method=method)
        if body is not None:
            request.add_header("Content-Type", "application/json")
        request.add_header("X-Purifier-Token", self.server.state.token)
        try:
            with urllib.request.urlopen(request, timeout=15) as response:
                payload = response.read()
                status = response.status
        except urllib.error.HTTPError as error:
            payload = error.read()
            status = error.code
        return status, json.loads(payload.decode("utf-8")) if payload else None

    def add_mapping(self):
        return self.request(
            "POST",
            "/api/sync/mappings",
            {
                "name": "主库",
                "source_path": str(self.source),
                "target_path": str(self.target),
                "settle_seconds": 10,
                "auto_sync": True,
                "enabled": True,
            },
        )

    def test_manual_preview_run_cleanup_and_empty_source_guard(self):
        status, payload = self.add_mapping()
        self.assertEqual(status, 200)
        mapping = payload["mapping"]
        self.assertEqual(mapping["status"], "baseline_required")
        self.assertFalse(payload["state"]["watcher"]["running"])
        mapping_id = mapping["id"]

        status, state = self.request("GET", "/api/sync/state")
        self.assertEqual(status, 200)
        self.assertEqual(len(state["mappings"]), 1)

        status, plan_payload = self.request("POST", f"/api/sync/mappings/{mapping_id}/plan", {})
        self.assertEqual(status, 200)
        plan = plan_payload["plan"]
        self.assertEqual(plan["counts"]["strm_create"], 1)
        self.assertEqual(plan["counts"]["copy_create"], 2)
        self.assertFalse((self.target / "adult").exists())

        status, run = self.request("POST", f"/api/sync/mappings/{mapping_id}/run", {})
        self.assertEqual(status, 200)
        self.assertEqual(run["result"]["status"], "succeeded")
        self.assertEqual(run["mapping"]["status"], "idle")
        self.assertTrue(run["mapping"]["last_source_hash"])
        target_folder = self.target / "adult" / "verified" / self.folder
        self.assertFalse((target_folder / "JUL-731.mp4").exists())
        self.assertTrue((target_folder / "JUL-731.strm").read_text(encoding="utf-8").startswith(str(self.source / "adult" / "verified" / self.folder / "JUL-731.mp4")))
        self.assertEqual((target_folder / "JUL-731.nfo").read_text(encoding="utf-8"), "<movie/>")

        # Rename/delete/update and make sure the old target path disappears.
        source_folder = self.source / "adult" / "verified" / self.folder
        (source_folder / "JUL-731.nfo").write_text("<movie><title>new</title></movie>", encoding="utf-8")
        (source_folder / "poster.jpg").rename(source_folder / "cover.jpg")
        (source_folder / "JUL-731.mp4").unlink()
        status, run = self.request("POST", f"/api/sync/mappings/{mapping_id}/run", {})
        self.assertEqual(status, 200)
        self.assertEqual(run["result"]["status"], "succeeded")
        self.assertFalse((target_folder / "JUL-731.strm").exists())
        self.assertFalse((target_folder / "poster.jpg").exists())
        self.assertEqual((target_folder / "cover.jpg").read_bytes(), b"poster")
        self.assertEqual((target_folder / "JUL-731.nfo").read_text(encoding="utf-8"), "<movie><title>new</title></movie>")
        self.assertTrue((self.target / ".purifier-sync-trash").is_dir())

        shutil.rmtree(self.source / "adult")
        status, plan_payload = self.request("POST", f"/api/sync/mappings/{mapping_id}/plan", {})
        self.assertEqual(status, 200)
        self.assertTrue(plan_payload["plan"]["empty_source_blocked"])
        status, blocked = self.request("POST", f"/api/sync/mappings/{mapping_id}/run", {})
        self.assertEqual(status, 200)
        self.assertEqual(blocked["result"]["status"], "blocked")
        self.assertTrue((self.target / "adult").exists())
        status, forced = self.request(
            "POST", f"/api/sync/mappings/{mapping_id}/run", {"confirm_empty_source": True}
        )
        self.assertEqual(status, 200)
        self.assertEqual(forced["result"]["status"], "succeeded")
        self.assertFalse((self.target / "adult").exists())

    def test_update_notify_delete_and_validation(self):
        status, payload = self.add_mapping()
        mapping_id = payload["mapping"]["id"]
        status, updated = self.request(
            "PATCH",
            f"/api/sync/mappings/{mapping_id}",
            {"settle_seconds": 25, "auto_sync": False, "name": "改名"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(updated["mapping"]["settle_seconds"], 25)
        self.assertFalse(updated["mapping"]["auto_sync"])
        self.assertEqual(updated["mapping"]["name"], "改名")

        (self.source / "adult" / "verified" / self.folder / "new.txt").write_text("new", encoding="utf-8")
        status, notified = self.request("POST", "/api/sync/notify", {"mapping_id": mapping_id})
        self.assertEqual(status, 200)
        self.assertEqual(notified["result"]["status"], "succeeded")
        self.assertTrue((self.target / "adult" / "verified" / self.folder / "new.txt").exists())
        self.assertEqual(notified["state"]["runs"][0]["trigger"], "notify")

        status, payload = self.request(
            "POST",
            "/api/sync/mappings",
            {"source_path": str(self.source), "target_path": str(self.source), "name": "bad"},
        )
        self.assertEqual(status, 400)
        self.assertEqual(payload["error"]["code"], "path_overlap")
        status, payload = self.request(
            "POST",
            "/api/sync/mappings",
            {"source_path": str(self.source), "target_path": str(self.ws.path / "missing")},
        )
        self.assertEqual(status, 404)
        self.assertEqual(payload["error"]["code"], "target_missing")

        status, deleted = self.request("POST", f"/api/sync/mappings/{mapping_id}/delete", {})
        self.assertEqual(status, 200)
        self.assertTrue(deleted["deleted"])
        self.assertEqual(deleted["state"]["mappings"], [])
        status, payload = self.request("POST", f"/api/sync/mappings/{mapping_id}/plan", {})
        self.assertEqual(status, 404)


if __name__ == "__main__":
    unittest.main()
