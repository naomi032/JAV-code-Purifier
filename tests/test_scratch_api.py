import json
import pathlib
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


class ScratchApiTests(unittest.TestCase):
    def setUp(self):
        self.ws = make_workspace("scratchapi")
        self.store = Store(self.ws.path / "test.db")
        self.server = create_server(self.store, "127.0.0.1", 0)
        self.thread = threading.Thread(
            target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
        )
        self.thread.start()
        self.port = self.server.server_address[1]
        self.library = self.ws.path / "verified"
        self.inbox = self.ws.path / "inbox"
        (self.library / "妻之味" / "大槻响").mkdir(parents=True)
        self.inbox.mkdir(parents=True)
        self.work = self.inbox / "BKD-353-4K 大槻响 母子交配"
        self.work.mkdir()
        (self.work / "BKD-353-4K.mp4").write_bytes(b"0123456789abcdef")
        (self.work / "poster.jpg").write_bytes(b"poster-bytes")
        (self.work / "BKD-353-4K.chs.srt").write_text("1\n00:00:01,000 --> 00:00:02,000\nhello\n", encoding="utf-8")

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)
        self.ws.cleanup()

    def request(self, method, path, body=None, token=True, headers=None, raw=False):
        url = f"http://127.0.0.1:{self.port}{path}"
        data = json.dumps(body).encode("utf-8") if body is not None and not raw else body
        request = urllib.request.Request(url, data=data, method=method)
        if body is not None and not raw:
            request.add_header("Content-Type", "application/json")
        if token:
            request.add_header("X-Purifier-Token", self.server.state.token)
        for key, value in (headers or {}).items():
            request.add_header(key, value)
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                payload = response.read()
                status = response.status
                response_headers = dict(response.headers)
        except urllib.error.HTTPError as error:
            payload = error.read()
            status = error.code
            response_headers = dict(error.headers)
        if raw:
            return status, payload, response_headers
        try:
            decoded = json.loads(payload.decode("utf-8")) if payload else None
        except (UnicodeDecodeError, json.JSONDecodeError):
            decoded = payload
        return status, decoded, response_headers

    def configure(self):
        return self.request(
            "POST",
            "/api/scratch/config",
            {
                "library_root": str(self.library),
                "inbox_paths": [str(self.inbox)],
                "nsfw_blur": True,
                "hover_video": True,
            },
        )

    def test_config_scan_media_tickets_and_single_move_undo(self):
        status, payload, _ = self.configure()
        self.assertEqual(status, 200)
        self.assertTrue(payload["configured"])
        self.assertTrue(payload["settings"]["nsfw_blur"])
        self.assertIn("妻之味", payload["categories"])

        status, scan, _ = self.request("POST", "/api/scratch/scan", {})
        self.assertEqual(status, 200)
        self.assertEqual(scan["total"], 1)
        item = scan["items"][0]
        self.assertEqual(item["status"], "ready")
        self.assertEqual(item["actor"], "大槻响")
        self.assertEqual(item["category"], "妻之味")
        self.assertTrue(item["poster"]["url"].startswith("/media/"))
        self.assertTrue(item["video"]["url"].startswith("/media/"))

        # A media element cannot send the API's custom header.  The signed URL
        # must work without it and support byte ranges for video seeking.
        status, poster, headers = self.request("GET", item["poster"]["url"], token=False, raw=True)
        self.assertEqual(status, 200)
        self.assertEqual(poster, b"poster-bytes")
        self.assertEqual(headers.get("Content-Type"), "image/jpeg")
        self.assertEqual(headers.get("Accept-Ranges"), "bytes")
        self.assertEqual(headers.get("X-Content-Type-Options"), "nosniff")

        status, part, headers = self.request(
            "GET", item["video"]["url"], token=False, raw=True, headers={"Range": "bytes=0-3"}
        )
        self.assertEqual(status, 206)
        self.assertEqual(part, b"0123")
        self.assertEqual(headers.get("Content-Range"), "bytes 0-3/16")
        self.assertEqual(headers.get("Content-Type"), "video/mp4")
        status, full, _ = self.request("GET", item["video"]["url"], token=False, raw=True)
        self.assertEqual(status, 200)
        self.assertEqual(full, b"0123456789abcdef")
        status, _, _ = self.request(
            "GET", item["video"]["url"], token=False, raw=True, headers={"Range": "bytes=99-120"}
        )
        self.assertEqual(status, 416)

        # The media route accepts only the signed exact file, not the API token
        # in a query string or an arbitrary library path.
        status, payload, _ = self.request("GET", "/media/not-a-ticket", token=False, raw=True)
        self.assertEqual(status, 403)
        status, payload, _ = self.request("GET", "/api/scratch/state", token=False)
        self.assertEqual(status, 403)

        status, organized, _ = self.request(
            "POST",
            "/api/scratch/organize",
            {"source": str(self.work), "actor": "大槻ひびき", "category": "妻之味"},
        )
        self.assertEqual(status, 200)
        destination = self.library / "妻之味" / "大槻响" / self.work.name
        self.assertTrue(destination.is_dir())
        self.assertFalse(self.work.exists())
        move_id = organized["move"]["id"]
        self.assertEqual(organized["move"]["actor"], "大槻响")

        status, undone, _ = self.request("POST", f"/api/scratch/moves/{move_id}/undo", {})
        self.assertEqual(status, 200)
        self.assertEqual(undone["move"]["state"], "undone")
        self.assertTrue(self.work.is_dir())
        self.assertFalse(destination.exists())
        status, _, _ = self.request("POST", f"/api/scratch/moves/{move_id}/undo", {})
        self.assertEqual(status, 409)

    def test_settings_alias_category_routes(self):
        self.configure()
        status, payload, _ = self.request(
            "POST", "/api/scratch/settings", {"nsfw_blur": False, "hover_video": False}
        )
        self.assertEqual(status, 200)
        self.assertFalse(payload["settings"]["nsfw_blur"])
        self.assertFalse(payload["settings"]["hover_video"])

        status, payload, _ = self.request(
            "POST", "/api/scratch/aliases", {"actor": "新演员", "alias": "新演员别名", "category": "青柑"}
        )
        self.assertEqual(status, 200)
        self.assertEqual(payload["actor"]["category"], "青柑")
        self.assertIn("新演员别名", payload["actor"]["aliases"])

        status, payload, _ = self.request(
            "POST", "/api/scratch/aliases", {"actor": "别的演员", "alias": "新演员别名"}
        )
        self.assertEqual(status, 409)
        self.assertEqual(payload["error"]["code"], "alias_conflict")

        status, payload, _ = self.request("POST", "/api/scratch/categories", {"name": "自定义大类"})
        self.assertEqual(status, 200)
        self.assertIn("自定义大类", payload["state"]["categories"])
        self.assertTrue((self.library / "自定义大类").is_dir())
        status, payload, _ = self.request("POST", "/api/scratch/categories", {"name": "自定义大类"})
        self.assertEqual(status, 409)

    def test_organize_rejects_path_traversal_and_outside_source(self):
        self.configure()
        status, payload, _ = self.request(
            "POST",
            "/api/scratch/organize",
            {"source": str(self.inbox / ".." / "outside"), "actor": "大槻响", "category": "妻之味"},
        )
        self.assertIn(status, (400, 404))
        status, payload, _ = self.request(
            "POST",
            "/api/scratch/organize",
            {"source": str(self.work), "actor": "../逃逸", "category": "妻之味"},
        )
        self.assertEqual(status, 400)
        self.assertTrue(self.work.is_dir())

    def test_single_rename_undo_route(self):
        status, plan, _ = self.request(
            "POST",
            "/api/preview",
            {"folder": str(self.inbox), "scope": "files", "recursive": False, "overrides": {}},
        )
        self.assertEqual(status, 200)
        # Rename history fixtures are separate from the work folder: use the
        # inbox's own files so this test stays focused on the undo route.
        first = self.inbox / "SSIS00123.mp4"
        second = self.inbox / "ABP001.mp4"
        first.write_bytes(b"a")
        second.write_bytes(b"b")
        status, plan, _ = self.request(
            "POST",
            "/api/preview",
            {"folder": str(self.inbox), "scope": "files", "recursive": False, "overrides": {}},
        )
        ids = [row["id"] for row in plan["rows"] if row["status"] == "ok"]
        self.assertEqual(set(ids), {"SSIS00123.mp4", "ABP001.mp4"})
        status, applied, _ = self.request(
            "POST",
            "/api/apply",
            {"folder": str(self.inbox), "included": ids, "overrides": {}},
        )
        self.assertEqual(status, 200)
        batch_id = applied["result"]["batch_id"]
        status, history, _ = self.request("GET", f"/api/history/{batch_id}")
        entry = next(item for item in history["batch"]["entries"] if item["source_rel"] == "SSIS00123.mp4")
        other = next(item for item in history["batch"]["entries"] if item["source_rel"] == "ABP001.mp4")
        status, undone, _ = self.request(
            "POST", f"/api/history/{batch_id}/undo", {"entry_ids": [entry["id"]]}
        )
        self.assertEqual(status, 200)
        self.assertEqual(undone["result"]["undone_count"], 1)
        self.assertEqual(undone["batch"]["status"], "partially_undone")
        self.assertTrue(first.exists())
        self.assertTrue((self.inbox / "ABP-001.mp4").exists())
        self.assertTrue(undone["batch"]["can_undo"])

        status, payload, _ = self.request(
            "POST", f"/api/history/{batch_id}/undo", {"entry_ids": "not-a-list"}
        )
        self.assertEqual(status, 400)
        status, undone, _ = self.request(
            "POST", f"/api/history/{batch_id}/undo", {"entry_ids": [other["id"]]}
        )
        self.assertEqual(status, 200)
        self.assertEqual(undone["batch"]["status"], "undone")
        self.assertTrue(second.exists())
        # The first preview was empty before fixtures were added; it should not
        # make the route state inconsistent for subsequent requests.
        self.assertIsInstance(plan, dict)


if __name__ == "__main__":
    unittest.main()
