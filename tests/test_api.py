import http.client
import json
import pathlib
import sys
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from javpurifier.storage.store import Store  # noqa: E402
from javpurifier.web.server import create_server, CSP  # noqa: E402
from support import make_workspace  # noqa: E402


class ApiTestCase(unittest.TestCase):
    def setUp(self):
        self.ws = make_workspace("api")
        self.root = self.ws.path / "library"
        self.root.mkdir()
        self.store = Store(self.ws.path / "test.db")
        self.server = create_server(self.store, "127.0.0.1", 0)
        self.thread = threading.Thread(
            target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
        )
        self.thread.start()
        self.port = self.server.server_address[1]

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)
        self.ws.cleanup()

    def request(self, method, path, body=None, token=True):
        url = f"http://127.0.0.1:{self.port}{path}"
        data = json.dumps(body).encode("utf-8") if body is not None else None
        request = urllib.request.Request(url, data=data, method=method)
        if body is not None:
            request.add_header("Content-Type", "application/json")
        if token:
            request.add_header("X-Purifier-Token", self.server.state.token)
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                raw = response.read()
                status = response.status
                headers = dict(response.headers)
        except urllib.error.HTTPError as error:
            raw = error.read()
            status = error.code
            headers = dict(error.headers)
        text = raw.decode("utf-8", "replace")
        try:
            payload = json.loads(text) if text else None
        except json.JSONDecodeError:
            payload = text
        return status, payload, headers

    def touch(self, name):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x", encoding="utf-8")
        return path

    def preview(self, **extra):
        body = {"folder": str(self.root), "scope": "files", "recursive": False, "overrides": {}}
        body.update(extra)
        return self.request("POST", "/api/preview", body)


class StaticAndAuthTests(ApiTestCase):
    def test_index_injects_token_and_security_headers(self):
        status, html, headers = self.request("GET", "/", token=False)
        self.assertEqual(status, 200)
        self.assertIn('name="purifier-token"', html)
        self.assertNotIn("__PURIFIER_TOKEN__", html)
        self.assertIn(self.server.state.token, html)
        self.assertEqual(headers.get("X-Frame-Options"), "DENY")
        # A local security suite (e.g. AdGuard) may append its own sources to
        # the CSP; assert that our directives are present rather than equality.
        policy = headers.get("Content-Security-Policy", "")
        for directive in ("default-src 'self'", "script-src 'self'", "frame-ancestors 'none'", "base-uri 'none'"):
            self.assertIn(directive, policy)
        self.assertEqual(headers.get("X-Content-Type-Options"), "nosniff")

    def test_api_requires_token(self):
        status, payload, _ = self.request("GET", "/api/bootstrap", token=False)
        self.assertEqual(status, 403)
        self.assertEqual(payload["error"]["code"], "forbidden")
        status, payload, _ = self.request("GET", "/api/bootstrap")
        self.assertEqual(status, 200)
        self.assertIn("settings", payload)

    def test_wrong_token_rejected(self):
        request = urllib.request.Request(f"http://127.0.0.1:{self.port}/api/history")
        request.add_header("X-Purifier-Token", "not-the-token")
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(request, timeout=10)
        self.assertEqual(ctx.exception.code, 403)

    def test_cross_origin_host_header_is_rejected(self):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        connection.request(
            "GET",
            "/api/bootstrap",
            headers={"Host": "evil.example", "X-Purifier-Token": self.server.state.token},
        )
        response = connection.getresponse()
        body = json.loads(response.read().decode("utf-8"))
        connection.close()
        self.assertEqual(response.status, 403)
        self.assertEqual(body["error"]["code"], "bad_host")

    def test_static_assets_served_and_traversal_blocked(self):
        status, js, headers = self.request("GET", "/js/main.js", token=False)
        self.assertEqual(status, 200)
        self.assertIn("text/javascript", headers.get("Content-Type", ""))
        self.assertIn("renderShell", js)
        for bad in ("/css/../server.py", "/css/%2e%2e/server.py", "/assets/../../web/server.py"):
            status, _, _ = self.request("GET", bad, token=False)
            self.assertIn(status, (400, 404), bad)

    def test_unknown_api_route(self):
        status, payload, _ = self.request("GET", "/api/nope")
        self.assertEqual(status, 404)
        self.assertEqual(payload["error"]["code"], "not_found")


class PreviewApplyUndoTests(ApiTestCase):
    def test_preview_flow(self):
        self.touch("SSIS00123.mp4")
        self.touch("already-clean.txt")
        status, payload, _ = self.preview()
        self.assertEqual(status, 200)
        rows = {row["name"]: row for row in payload["rows"]}
        self.assertEqual(rows["SSIS00123.mp4"]["target"], "SSIS-123.mp4")
        self.assertEqual(rows["SSIS00123.mp4"]["status"], "ok")
        self.assertEqual(rows["already-clean.txt"]["status"], "unchanged")
        self.assertEqual(payload["counts"]["ok"], 1)
        self.assertEqual(self.store.get_setting("last_folder"), payload["folder"])

    def test_preview_override_and_invalid(self):
        self.touch("SSIS00123.mp4")
        status, payload, _ = self.preview(overrides={"SSIS00123.mp4": "Custom Name.mp4"})
        self.assertEqual(status, 200)
        row = payload["rows"][0]
        self.assertEqual(row["target"], "Custom Name.mp4")
        self.assertTrue(row["overridden"])
        self.assertEqual(row["suggested"], "SSIS-123.mp4")

        status, payload, _ = self.preview(overrides={"SSIS00123.mp4": "bad/name.mp4"})
        row = payload["rows"][0]
        self.assertEqual(row["status"], "invalid")
        self.assertEqual(row["reason"], "invalid_chars")

    def test_preview_missing_folder(self):
        status, payload, _ = self.preview(folder=str(self.root / "missing"))
        self.assertEqual(status, 404)
        self.assertEqual(payload["error"]["code"], "not_found")

    def test_preview_requires_folder(self):
        status, payload, _ = self.preview(folder="")
        self.assertEqual(status, 400)

    def test_apply_and_undo_roundtrip(self):
        self.touch("SSIS00123.mp4")
        self.touch("ABP001.mp4")
        status, plan, _ = self.preview()
        ids = [row["id"] for row in plan["rows"] if row["status"] == "ok"]
        status, payload, _ = self.request(
            "POST",
            "/api/apply",
            {"folder": str(self.root), "scope": "files", "recursive": False, "included": ids, "overrides": {}},
        )
        self.assertEqual(status, 200)
        self.assertEqual(payload["result"]["renamed"], 2)
        batch_id = payload["result"]["batch_id"]
        self.assertTrue((self.root / "SSIS-123.mp4").exists())
        names = {row["name"] for row in payload["plan"]["rows"]}
        self.assertEqual(names, {"SSIS-123.mp4", "ABP-001.mp4"})

        status, history, _ = self.request("GET", "/api/history")
        self.assertEqual(status, 200)
        self.assertEqual(len(history["batches"]), 1)
        self.assertTrue(history["batches"][0]["can_undo"])

        status, payload, _ = self.request("POST", f"/api/history/{batch_id}/undo", {})
        self.assertEqual(status, 200)
        self.assertEqual(payload["result"]["undone_count"], 2)
        self.assertTrue((self.root / "SSIS00123.mp4").exists())
        self.assertFalse((self.root / "SSIS-123.mp4").exists())
        self.assertEqual(payload["batch"]["status"], "undone")
        self.assertEqual(payload["history"][0]["status"], "undone")

    def test_apply_conflict_rows_are_skipped(self):
        self.touch("ABP001.mp4")
        self.touch("ABP-001.mp4")
        status, payload, _ = self.request(
            "POST",
            "/api/apply",
            {
                "folder": str(self.root),
                "scope": "files",
                "recursive": False,
                "included": ["ABP001.mp4", "ABP-001.mp4"],
                "overrides": {},
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(payload["result"]["renamed"], 0)
        self.assertIsNone(payload["result"]["batch_id"])
        codes = {item["id"]: item["code"] for item in payload["result"]["skipped"]}
        self.assertEqual(codes["ABP001.mp4"], "conflict")
        self.assertEqual(codes["ABP-001.mp4"], "unchanged")
        self.assertEqual((self.root / "ABP-001.mp4").read_text(encoding="utf-8"), "x")

    def test_apply_requires_included(self):
        self.touch("ABP001.mp4")
        status, payload, _ = self.request("POST", "/api/apply", {"folder": str(self.root), "included": []})
        self.assertEqual(status, 400)
        self.assertEqual(payload["error"]["code"], "bad_request")

    def test_undo_is_strictly_lifo(self):
        self.touch("ABP001.mp4")
        _, plan, _ = self.preview()
        _, first, _ = self.request(
            "POST",
            "/api/apply",
            {
                "folder": str(self.root),
                "included": [row["id"] for row in plan["rows"] if row["status"] == "ok"],
            },
        )
        first_id = first["result"]["batch_id"]
        self.touch("SSIS00123.mp4")
        _, plan, _ = self.preview()
        _, second, _ = self.request(
            "POST",
            "/api/apply",
            {
                "folder": str(self.root),
                "included": [row["id"] for row in plan["rows"] if row["status"] == "ok"],
            },
        )
        second_id = second["result"]["batch_id"]
        status, payload, _ = self.request("POST", f"/api/history/{first_id}/undo", {})
        self.assertEqual(status, 409)
        self.assertEqual(payload["error"]["code"], "not_latest")
        self.assertEqual(payload["error"]["blocking_batch_id"], second_id)
        status, _, _ = self.request("POST", f"/api/history/{second_id}/undo", {})
        self.assertEqual(status, 200)

    def test_undo_missing_batch(self):
        status, payload, _ = self.request("POST", "/api/history/999/undo", {})
        self.assertEqual(status, 404)

    def test_apply_ignores_path_traversal_ids(self):
        self.touch("ABP001.mp4")
        status, payload, _ = self.request(
            "POST",
            "/api/apply",
            {
                "folder": str(self.root),
                "included": ["../outside.mp4", "ABP001.mp4"],
                "overrides": {},
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(payload["result"]["renamed"], 1)
        codes = {item["id"]: item["code"] for item in payload["result"]["skipped"]}
        self.assertEqual(codes["../outside.mp4"], "not_found")


class SettingsRulesTests(ApiTestCase):
    def test_patch_settings_options_scope_recursive(self):
        status, payload, _ = self.request(
            "PATCH",
            "/api/settings",
            {"options": {"clean_prefix": False, "pad_digits": False}, "scope": "folders", "recursive": True},
        )
        self.assertEqual(status, 200)
        self.assertFalse(payload["settings"]["options"]["clean_prefix"])
        self.assertFalse(payload["settings"]["options"]["pad_digits"])
        self.assertTrue(payload["settings"]["options"]["remove_hhb"])
        self.assertEqual(payload["settings"]["scope"], "folders")
        self.assertTrue(payload["settings"]["recursive"])

    def test_invalid_scope_rejected(self):
        status, payload, _ = self.request("PATCH", "/api/settings", {"scope": "nope"})
        self.assertEqual(status, 400)

    def test_rules_put_and_effect_on_preview(self):
        self.touch("SSIS00123.mp4")
        status, payload, _ = self.request(
            "PUT", "/api/rules", {"rules": [{"kind": "prefix", "find": "FAV-", "replace": ""}]}
        )
        self.assertEqual(status, 200)
        self.assertEqual(payload["rules"][0]["kind"], "prefix")
        _, plan, _ = self.preview()
        self.assertEqual(plan["rows"][0]["target"], "FAV-SSIS-123.mp4")
        status, payload, _ = self.request("PUT", "/api/rules", {"rules": "nope"})
        self.assertEqual(status, 400)

    def test_test_name_endpoint(self):
        status, payload, _ = self.request(
            "POST", "/api/test-name", {"name": "hhd800.com@SSIS00123.chs.srt"}
        )
        self.assertEqual(status, 200)
        self.assertEqual(payload["result"]["target"], "SSIS-123.chs.srt")
        status, payload, _ = self.request("POST", "/api/test-name", {"name": ""})
        self.assertEqual(status, 400)

    def test_fs_list_and_roots(self):
        (self.root / "sub").mkdir()
        (self.root / "file.mp4").write_text("x", encoding="utf-8")
        status, payload, _ = self.request("GET", "/api/fs/roots")
        self.assertEqual(status, 200)
        self.assertIn("roots", payload)
        self.assertIn("home", payload)
        status, payload, _ = self.request(
            "GET", "/api/fs/list?path=" + urllib.parse.quote(str(self.root))
        )
        self.assertEqual(status, 200)
        self.assertEqual([entry["name"] for entry in payload["entries"]], ["sub"])
        status, _, _ = self.request("GET", "/api/fs/list?path=" + urllib.parse.quote(str(self.root / "nope")))
        self.assertEqual(status, 404)
        status, _, _ = self.request("GET", "/api/fs/list?path=" + urllib.parse.quote(str(self.root / "file.mp4")))
        self.assertEqual(status, 400)


class MdcxApiTests(ApiTestCase):
    FAKE_HOME = pathlib.Path(__file__).resolve().parent / "fixtures" / "fake_mdcx"

    def configure_fake_mdcx(self):
        status, payload, _ = self.request(
            "PATCH",
            "/api/mdcx/config",
            {
                "home": str(self.FAKE_HOME),
                "python": sys.executable,
                "sites": ["airav_cc", "javbus"],
                "timeout": 5,
                "retries": 0,
            },
        )
        self.assertEqual(status, 200, payload)
        self.assertTrue(payload["status"]["available"], payload)
        return payload

    def test_mdcx_config_status_and_scrape_flow(self):
        self.configure_fake_mdcx()
        status, payload, _ = self.request("GET", "/api/mdcx/status?refresh=1")
        self.assertEqual(status, 200)
        self.assertTrue(payload["status"]["available"])
        self.assertEqual(payload["config"]["sites"], ["airav_cc", "javbus"])

        status, payload, _ = self.request("POST", "/api/scrape", {"codes": ["ssis-123", "ABP-001"]})
        self.assertEqual(status, 200, payload)
        job_id = payload["job"]["id"]
        final = None
        deadline = time.time() + 15
        while time.time() < deadline:
            status, payload, _ = self.request("GET", f"/api/scrape/jobs/{job_id}")
            self.assertEqual(status, 200)
            final = payload["job"]
            if final["status"] in ("done", "partial", "failed", "cancelled"):
                break
            time.sleep(0.08)
        self.assertIsNotNone(final)
        self.assertEqual(final["status"], "done", final)
        self.assertEqual(final["succeeded"], 2)
        self.assertEqual(final["items"][0]["metadata"]["title"], "SSIS-123 示例标题（airav_cc）")

        status, payload, _ = self.request("GET", "/api/metadata")
        self.assertEqual(status, 200)
        self.assertEqual(payload["count"], 2)
        codes = {item["code"] for item in payload["items"]}
        self.assertEqual(codes, {"SSIS-123", "ABP-001"})

        status, payload, _ = self.request("GET", "/api/scrape/jobs")
        self.assertEqual(status, 200)
        self.assertEqual(payload["jobs"][0]["id"], job_id)

        status, payload, _ = self.request("GET", "/api/scrape/jobs/nope")
        self.assertEqual(status, 404)

    def test_scrape_validation_errors(self):
        self.configure_fake_mdcx()
        status, payload, _ = self.request("POST", "/api/scrape", {"codes": []})
        self.assertEqual(status, 400)
        status, payload, _ = self.request("POST", "/api/scrape", {"codes": ["bad code with spaces"]})
        self.assertEqual(status, 400)
        status, payload, _ = self.request("POST", "/api/scrape", {"codes": ["SSIS-123"], "sites": 123})
        self.assertEqual(status, 400)

    def test_mdcx_status_unavailable_reports_hints(self):
        # An explicit bogus home with no usable Python environment.
        status, payload, _ = self.request(
            "PATCH",
            "/api/mdcx/config",
            {"home": str(self.ws.path / "no-mdcx-here"), "python": "definitely-not-a-python-binary"},
        )
        # Auto-discovery may still find a local checkout; either way the API
        # must answer with a structured status instead of failing.
        self.assertEqual(status, 200)
        self.assertIn("available", payload["status"])
        self.assertIn("hints", payload["status"])


class MigrateEndpointTests(ApiTestCase):
    def test_migrate_endpoint_returns_summary_settings_and_history(self):
        legacy = self.ws.path / "legacy"
        legacy.mkdir()
        (legacy / "state.json").write_text(
            json.dumps({"custom_prefix": "FAV-", "remove_hhb": False}), encoding="utf-8"
        )
        (legacy / "history.json").write_text(
            json.dumps([["ABP001.mp4", "ABP-001.mp4"]]), encoding="utf-8"
        )
        status, payload, _ = self.request("POST", "/api/migrate", {"path": str(legacy)})
        self.assertEqual(status, 200)
        self.assertEqual(payload["summary"]["history_entries"], 1)
        self.assertEqual(payload["settings"]["options"]["remove_hhb"], False)
        self.assertEqual(payload["settings"]["rules"][0], {"kind": "prefix", "find": "FAV-", "replace": ""})
        self.assertEqual(len(payload["history"]), 1)
        self.assertEqual(payload["history"][0]["status"], "archived")
        self.assertFalse(payload["history"][0]["can_undo"])

    def test_migrate_endpoint_missing_directory(self):
        status, payload, _ = self.request("POST", "/api/migrate", {"path": str(self.ws.path / "nope")})
        self.assertEqual(status, 400)
        self.assertEqual(payload["error"]["code"], "migration_failed")


if __name__ == "__main__":
    unittest.main()
