import os
import pathlib
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from javpurifier.integrations.mdcx import (  # noqa: E402
    DEFAULT_SITES,
    KNOWN_SITES,
    MdcxBridge,
    MdcxConfig,
    MdcxUnavailable,
    normalize_code,
)
from javpurifier.services.scrape import ScrapeService  # noqa: E402
from javpurifier.storage.store import Store  # noqa: E402
from support import make_workspace  # noqa: E402

FAKE_HOME = pathlib.Path(__file__).resolve().parent / "fixtures" / "fake_mdcx"


def make_config(**overrides):
    base = {
        "home": str(FAKE_HOME),
        "python": sys.executable,
        "sites": ["airav_cc", "javbus"],
        "timeout": 5,
        "retries": 0,
    }
    base.update(overrides)
    return MdcxConfig.from_dict(base)


class MdcxConfigTests(unittest.TestCase):
    def test_code_normalisation(self):
        self.assertEqual(normalize_code(" ssis-123 "), "SSIS-123")
        self.assertEqual(normalize_code("fc2-ppv-1234567"), "FC2-PPV-1234567")
        with self.assertRaises(ValueError):
            normalize_code("")
        with self.assertRaises(ValueError):
            normalize_code("no spaces allowed here")
        with self.assertRaises(ValueError):
            normalize_code("bad;rm -rf")

    def test_config_defaults_and_clamping(self):
        self.assertEqual(MdcxConfig.from_dict(None).sites, list(DEFAULT_SITES))
        config = MdcxConfig.from_dict({"sites": "airav_cc, javbus，jav321", "timeout": 1000, "retries": -5})
        self.assertEqual(config.sites, ["airav_cc", "javbus", "jav321"])
        self.assertEqual(config.timeout, 120)
        self.assertEqual(config.retries, 0)
        config = MdcxConfig.from_dict({"sites": ["../evil", "JAVBUS", "javbus"], "timeout": "abc"})
        self.assertEqual(config.sites, ["javbus"])
        self.assertEqual(config.timeout, 20)
        config = MdcxConfig.from_dict({"sites": []})
        self.assertEqual(config.sites, list(DEFAULT_SITES))
        for site in ("airav_cc", "jable", "javfree", "madou", "airav", "faleno"):
            self.assertIn(site, KNOWN_SITES)


class MdcxBridgeTests(unittest.TestCase):
    def setUp(self):
        self.ws = make_workspace("mdcx")
        self.bridge = MdcxBridge(make_config(), data_dir=self.ws.path / "tmp")

    def tearDown(self):
        self.ws.cleanup()

    def test_status_available_with_fake_package(self):
        status = self.bridge.status(force=True)
        self.assertTrue(status["available"], status)
        self.assertEqual(status["home"], str(FAKE_HOME))
        self.assertEqual(status["python_version"], "%d.%d.%d" % sys.version_info[:3])
        self.assertEqual(status["config"]["sites"], ["airav_cc", "javbus"])
        self.assertIn("known_sites", status)
        # Python 3.12 is below MDCx's official minimum, which is surfaced as a warning only.
        if sys.version_info < (3, 13):
            self.assertTrue(any("3.13" in issue for issue in status["issues"]))

    def test_status_without_installed_mdcx(self):
        ws = self.ws.path
        bridge = MdcxBridge(make_config(home=str(ws / "missing")), data_dir=ws / "tmp")
        with mock.patch.object(bridge, "repo_root", return_value=ws), mock.patch.dict(
            os.environ, {"JAVPURIFIER_MDCX_HOME": "", "MDCX_HOME": ""}, clear=False
        ):
            status = bridge.status(force=True)
        self.assertFalse(status["available"])
        self.assertIn("MDCx", status["error"])
        self.assertTrue(status["hints"])

    def test_status_detects_exe_only_release(self):
        ws = self.ws.path
        folder = ws / "mdcx-exe"
        folder.mkdir()
        (folder / "MDCx-22026072703-windows-x86_64.exe").write_bytes(b"MZ")
        (folder / "MDCx.config").write_text("", encoding="utf-8")
        bridge = MdcxBridge(make_config(home=str(folder), python=""), data_dir=ws / "tmp")
        status = bridge.status(force=True)
        self.assertFalse(status["available"])
        self.assertTrue(status["exe_only"])
        self.assertEqual(status["home"], str(folder))
        self.assertIn("exe", status["error"])
        self.assertIn("crawl.py", status["error"])
        self.assertTrue(any("mdcx-new" in hint for hint in status["hints"]))

    def test_resolve_home_auto_detects_mdcx_new_checkout(self):
        ws = self.ws.path
        home = ws / "mdcx-new"
        (home / "mdcx" / "cmd").mkdir(parents=True)
        (home / "mdcx" / "cmd" / "crawl.py").write_text("", encoding="utf-8")
        bridge = MdcxBridge(make_config(home=""), data_dir=ws / "tmp")
        with mock.patch.object(bridge, "repo_root", return_value=ws), mock.patch.dict(
            os.environ, {"JAVPURIFIER_MDCX_HOME": "", "MDCX_HOME": ""}, clear=False
        ):
            resolved = bridge.resolve_home()
        self.assertEqual(resolved, home)

    def test_subprocess_env_gets_writable_temp_directory(self):
        data_dir = self.ws.path / "data"
        bridge = MdcxBridge(make_config(), data_dir=data_dir)
        expected = data_dir / "mdcx-tmp"
        with mock.patch.dict(os.environ, {"JAVPURIFIER_MDCX_TMPDIR": ""}, clear=False):
            env = bridge._env(FAKE_HOME)
        self.assertTrue(expected.is_dir())
        for key in ("TEMP", "TMP", "TMPDIR"):
            self.assertEqual(os.path.normcase(os.path.abspath(env[key])), os.path.normcase(str(expected)))
        custom = self.ws.path / "custom-temp"
        with mock.patch.dict(os.environ, {"JAVPURIFIER_MDCX_TMPDIR": str(custom)}, clear=False):
            env = bridge._env(FAKE_HOME)
        self.assertTrue(custom.is_dir())
        for key in ("TEMP", "TMP", "TMPDIR"):
            self.assertEqual(os.path.normcase(os.path.abspath(env[key])), os.path.normcase(str(custom)))

    def test_search_merges_multiple_sites(self):
        outcome = self.bridge.search("ssis-123", ["airav_cc", "javbus"])
        self.assertTrue(outcome["ok"], outcome)
        self.assertEqual(outcome["code"], "SSIS-123")
        meta = outcome["metadata"]
        self.assertEqual(meta["code"], "SSIS-123")
        self.assertEqual(meta["title"], "SSIS-123 示例标题（airav_cc）")
        self.assertEqual(meta["original_title"], "SSIS-123 示例原标题（airav_cc）")
        self.assertEqual(meta["actors"], ["示例演员甲", "示例演员乙"])
        self.assertEqual(meta["studio"], "示例制作")
        self.assertEqual(meta["release"], "2026-01-15")
        self.assertIn("标签-airav_cc", meta["tags"])
        self.assertIn("标签-javbus", meta["tags"])
        self.assertEqual(meta["sites"], ["airav_cc", "javbus"])
        self.assertEqual(meta["failed_sites"], [])
        self.assertEqual(meta["source"], "airav_cc, javbus")
        self.assertTrue(meta["fetched_at"])
        self.assertTrue(outcome["sites"] and all(item["ok"] for item in outcome["sites"]))
        # Temporary per-job directories are cleaned up.
        leftovers = list((self.ws.path / "tmp" / "scrape-tmp").glob("job-*"))
        self.assertEqual(leftovers, [])

    def test_search_honors_temp_override_for_work_files(self):
        ws = self.ws.path
        data_dir = ws / "data"
        override = ws / "override"
        bridge = MdcxBridge(make_config(), data_dir=data_dir)
        with mock.patch.dict(os.environ, {"JAVPURIFIER_MDCX_TMPDIR": str(override)}, clear=False):
            outcome = bridge.search("SSIS-123", ["airav_cc"])
        self.assertTrue(outcome["ok"], outcome)
        self.assertTrue((override / "scrape-tmp").is_dir())
        self.assertFalse((data_dir / "scrape-tmp").exists())

    def test_search_partial_failure_still_succeeds(self):
        outcome = self.bridge.search("ABP-001", ["broken", "airav_cc"])
        self.assertTrue(outcome["ok"])
        meta = outcome["metadata"]
        self.assertEqual(meta["sites"], ["airav_cc"])
        self.assertEqual(meta["failed_sites"][0]["site"], "broken")
        self.assertTrue(meta["failed_sites"][0]["error"])
        self.assertEqual(meta["title"], "ABP-001 示例标题（airav_cc）")

    def test_search_all_sites_failed(self):
        outcome = self.bridge.search("FAIL-001", ["airav_cc", "javbus"])
        self.assertFalse(outcome["ok"])
        self.assertIsNone(outcome["metadata"])
        self.assertIn("所有来源", outcome["error"])
        self.assertTrue(all(not item["ok"] for item in outcome["sites"]))

    def test_search_unavailable_raises(self):
        bridge = MdcxBridge(make_config(home=str(self.ws.path / "missing")), data_dir=self.ws.path / "tmp")
        with mock.patch.object(bridge, "repo_root", return_value=self.ws.path), mock.patch.dict(
            os.environ, {"JAVPURIFIER_MDCX_HOME": "", "MDCX_HOME": ""}, clear=False
        ):
            with self.assertRaises(MdcxUnavailable):
                bridge.search("SSIS-123")


class FakeBridge:
    def __init__(self, fail_codes=()):
        self.fail_codes = set(fail_codes)
        self.calls = []

    def status(self, force=False):
        return {
            "available": True,
            "home": "/fake/mdcx",
            "python": "python",
            "python_version": "3.13.0",
            "sites": ["airav_cc"],
            "config": {"sites": ["airav_cc"]},
            "error": "",
            "issues": [],
            "hints": [],
            "known_sites": [],
            "checked_at": "now",
        }

    def search(self, code, sites=None):
        self.calls.append((code, list(sites or [])))
        if code in self.fail_codes:
            return {"ok": False, "code": code, "metadata": None, "sites": [], "error": "模拟失败"}
        metadata = {
            "code": code,
            "title": f"{code} 标题",
            "actors": ["演员甲"],
            "release": "2026-01-01",
            "source": "airav_cc",
            "sites": ["airav_cc"],
            "failed_sites": [],
            "fetched_at": "now",
        }
        return {"ok": True, "code": code, "metadata": metadata, "sites": [{"site": "airav_cc", "ok": True, "error": ""}], "error": ""}


class ScrapeServiceTests(unittest.TestCase):
    def setUp(self):
        self.ws = make_workspace("scrape")
        self.store = Store(self.ws.path / "test.db")

    def tearDown(self):
        self.ws.cleanup()

    def wait_for(self, service, job_id, timeout=5.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            job = service.get(job_id)
            if job and job["status"] in ("done", "partial", "failed", "cancelled"):
                return job
            time.sleep(0.03)
        self.fail(f"job {job_id} did not finish: {service.get(job_id)}")

    def test_job_completes_and_caches_metadata(self):
        fake = FakeBridge()
        service = ScrapeService(self.store, bridge_factory=lambda config: fake)
        job = service.start(["ssis-123", "SSIS-123", "ABP-001"])
        self.assertEqual(job["total"], 2)
        finished = self.wait_for(service, job["id"])
        self.assertEqual(finished["status"], "done")
        self.assertEqual(finished["succeeded"], 2)
        self.assertEqual(finished["completed"], 2)
        self.assertEqual(self.store.metadata_count(), 2)
        cached = self.store.get_metadata("SSIS-123")
        self.assertEqual(cached["title"], "SSIS-123 标题")
        items = service.cached()
        self.assertEqual({item["code"] for item in items}, {"SSIS-123", "ABP-001"})
        self.assertEqual(fake.calls[0][0], "SSIS-123")

    def test_partial_and_failed_jobs(self):
        fake = FakeBridge(fail_codes={"FAIL-001"})
        service = ScrapeService(self.store, bridge_factory=lambda config: fake)
        job = service.start(["SSIS-123", "FAIL-001"])
        finished = self.wait_for(service, job["id"])
        self.assertEqual(finished["status"], "partial")
        self.assertEqual(finished["succeeded"], 1)
        self.assertEqual(finished["failed"], 1)
        failed_item = next(item for item in finished["items"] if item["code"] == "FAIL-001")
        self.assertEqual(failed_item["status"], "failed")
        self.assertIn("模拟失败", failed_item["error"])
        self.assertEqual(self.store.metadata_count(), 1)

        failed_job = service.start(["FAIL-001"])
        finished = self.wait_for(service, failed_job["id"])
        self.assertEqual(finished["status"], "failed")

    def test_validation(self):
        fake = FakeBridge()
        service = ScrapeService(self.store, bridge_factory=lambda config: fake)
        with self.assertRaises(ValueError):
            service.start([])
        with self.assertRaises(ValueError):
            service.start(["bad code with spaces"])
        too_many = [f"ABC-{index:03d}" for index in range(31)]
        with self.assertRaises(ValueError):
            service.start(too_many)
        self.assertEqual(service.list_jobs(), [])
        self.assertIsNone(service.get("missing"))

    def test_unavailable_engine_blocks_start(self):
        class UnavailableBridge(FakeBridge):
            def status(self, force=False):
                return {"available": False, "error": "没有安装", "hints": [], "issues": [], "sites": []}

        service = ScrapeService(self.store, bridge_factory=lambda config: UnavailableBridge())
        with self.assertRaises(Exception) as ctx:
            service.start(["SSIS-123"])
        self.assertIn("没有安装", str(ctx.exception))

    def test_job_with_real_fake_mdcx_package(self):
        self.store.set_setting(
            "mdcx",
            {"home": str(FAKE_HOME), "python": sys.executable, "sites": ["airav_cc"], "timeout": 5, "retries": 0},
        )
        service = ScrapeService(self.store)
        job = service.start(["MIDE-099"])
        finished = self.wait_for(service, job["id"], timeout=15)
        self.assertEqual(finished["status"], "done", finished)
        self.assertEqual(self.store.get_metadata("MIDE-099")["title"], "MIDE-099 示例标题（airav_cc）")

    def test_metadata_cache_roundtrip_and_order(self):
        self.store.save_metadata("AAA-001", {"code": "AAA-001", "title": "A"})
        self.store.save_metadata("BBB-002", {"code": "BBB-002", "title": "B"})
        self.store.save_metadata("AAA-001", {"code": "AAA-001", "title": "A2"})
        self.assertEqual(self.store.metadata_count(), 2)
        self.assertEqual(self.store.get_metadata("AAA-001")["title"], "A2")
        self.assertIn("cached_at", self.store.get_metadata("AAA-001"))
        items = self.store.list_metadata()
        self.assertEqual({item["code"] for item in items}, {"AAA-001", "BBB-002"})
        self.assertIsNone(self.store.get_metadata("missing"))


if __name__ == "__main__":
    unittest.main()
