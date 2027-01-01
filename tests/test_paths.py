import pathlib
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from javpurifier.paths import call_with_volume_retry, friendly_path_error, normalize_path  # noqa: E402
from javpurifier.storage.store import Store  # noqa: E402
from support import REPO_ROOT, make_workspace  # noqa: E402


class FakeVolumeError(OSError):
    """Mimics WinError 1005 (unrecognized volume) on any platform for tests."""

    def __init__(self, message="the volume does not contain a recognized file system", winerror=1005):
        super().__init__(message)
        self.winerror = winerror


class PathHelperTests(unittest.TestCase):
    def test_normalize_path_is_absolute_and_lexical(self):
        target = REPO_ROOT / "docs" / "RULES.md"
        messy = str(REPO_ROOT / "src" / ".." / "docs" / "." / "RULES.md")
        self.assertEqual(str(normalize_path(messy)), str(target))
        self.assertTrue(normalize_path(".").is_absolute())

    def test_normalize_path_expands_environment_and_user(self):
        with mock.patch.dict("os.environ", {"PURIFIER_TEST_DIR": str(REPO_ROOT)}):
            self.assertEqual(str(normalize_path("$PURIFIER_TEST_DIR/docs")), str(REPO_ROOT / "docs"))
            expanded = normalize_path("~")
            self.assertTrue(expanded.is_absolute())
            self.assertNotIn("~", str(expanded))

    def test_friendly_messages_for_volume_errors(self):
        self.assertIn("CloudDrive", friendly_path_error(FakeVolumeError(winerror=1005), r"L:\115\集散"))
        self.assertIn("尚未就绪", friendly_path_error(FakeVolumeError(winerror=21)))
        self.assertIn("网络路径不可用", friendly_path_error(FakeVolumeError(winerror=53)))
        self.assertIn("不是文件夹", friendly_path_error(NotADirectoryError("x")))
        self.assertIn("没有权限", friendly_path_error(PermissionError("x")))
        self.assertIn("文件夹不存在", friendly_path_error(FileNotFoundError("x")))

    def test_retry_transient_error_then_success(self):
        calls = {"n": 0}

        def flaky():
            calls["n"] += 1
            if calls["n"] < 3:
                raise FakeVolumeError()
            return "ok"

        with mock.patch("javpurifier.paths.time.sleep", return_value=None):
            self.assertEqual(call_with_volume_retry(flaky), "ok")
        self.assertEqual(calls["n"], 3)

    def test_retry_gives_up_after_three_attempts(self):
        calls = {"n": 0}

        def always_failing():
            calls["n"] += 1
            raise FakeVolumeError()

        with mock.patch("javpurifier.paths.time.sleep", return_value=None):
            with self.assertRaises(FakeVolumeError):
                call_with_volume_retry(always_failing)
        self.assertEqual(calls["n"], 3)

    def test_real_errors_are_not_retried(self):
        calls = {"n": 0}

        def missing():
            calls["n"] += 1
            raise FileNotFoundError("missing")

        with self.assertRaises(FileNotFoundError):
            call_with_volume_retry(missing)
        self.assertEqual(calls["n"], 1)


class ServerPathTests(unittest.TestCase):
    def test_list_directories_maps_unrecognized_volume_to_friendly_503(self):
        from javpurifier.web.server import ApiError, _list_directories

        with mock.patch("javpurifier.web.server.os.scandir", side_effect=FakeVolumeError()), mock.patch(
            "javpurifier.paths.time.sleep", return_value=None
        ):
            with self.assertRaises(ApiError) as ctx:
                _list_directories("L:\\115\\集散")
        error = ctx.exception
        self.assertEqual(error.status, 503)
        self.assertEqual(error.code, "path_unavailable")
        self.assertIn("CloudDrive", error.message)
        self.assertIn("文件资源管理器", error.message)

    def test_list_directories_does_not_call_resolve(self):
        # A path that CloudDrive can list but whose resolve() would fail must
        # still work: the implementation is not allowed to call Path.resolve.
        from javpurifier.web.server import _list_directories

        with mock.patch("pathlib.WindowsPath.resolve", side_effect=AssertionError("resolve must not be used")):
            listing = _list_directories(str(REPO_ROOT))
        self.assertEqual(listing["path"], str(REPO_ROOT))
        self.assertTrue(any(entry["name"] == "src" for entry in listing["entries"]))


class ServeFolderTests(unittest.TestCase):
    def setUp(self):
        self.ws = make_workspace("serve")
        self.store = Store(self.ws.path / "test.db")
        self.folder = self.ws.path / "media"
        self.folder.mkdir()

    def tearDown(self):
        self.ws.cleanup()

    def test_serve_folder_is_remembered_as_default(self):
        from javpurifier.__main__ import main

        with mock.patch("javpurifier.__main__._store", return_value=self.store), mock.patch(
            "javpurifier.__main__.run_server", return_value=0
        ) as run:
            code = main(["serve", "--folder", str(self.folder), "--no-browser", "--port", "0"])
        self.assertEqual(code, 0)
        self.assertEqual(self.store.get_setting("last_folder"), str(normalize_path(self.folder)))
        run.assert_called_once()

    def test_missing_serve_folder_does_not_overwrite_default(self):
        from javpurifier.__main__ import main

        self.store.set_setting("last_folder", "C:/keep")
        with mock.patch("javpurifier.__main__._store", return_value=self.store), mock.patch(
            "javpurifier.__main__.run_server", return_value=0
        ) as run:
            code = main(["serve", "--folder", str(self.ws.path / "missing")])
        self.assertEqual(code, 1)
        self.assertEqual(self.store.get_setting("last_folder"), "C:/keep")
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
