import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from pjd import device


class DeviceTests(unittest.TestCase):
    @patch("pjd.device.subprocess.check_output", return_value="x unauthorized model:ALT_AL00\n")
    def test_unavailable_phone(self, read):
        cfg = Mock()
        cfg.executable.return_value = "adb"
        with self.assertRaisesRegex(SystemExit, "没有跑"):
            device.test_phone(cfg)

    @patch("pjd.device.subprocess.run")
    def test_cleanup_on_failure(self, run):
        with self.assertRaisesRegex(ValueError, "中断"):
            with device.device_files(["adb"], "/data/local/tmp/pjdfa-s2/tests", [Path("一个 示例")]) as remote:
                self.assertEqual(remote, "/data/local/tmp/pjdfa-s2/tests")
                raise ValueError("中断")
        self.assertIn("/data/local/tmp/pjdfa-s2/tests", run.call_args.args[0][-1])
        self.assertIn("rm", run.call_args.args[0][-1])

    @patch("pjd.device.subprocess.run")
    def test_never_clean_a_preexisting_directory(self, run):
        run.side_effect = subprocess.CalledProcessError(1, "mkdir")
        with self.assertRaises(subprocess.CalledProcessError):
            with device.device_files(["adb"], "/data/local/tmp/pjdfa-s2", []):
                self.fail()
        self.assertEqual(run.call_count, 1)

    @patch("pjd.device.subprocess.run")
    def test_scope(self, run):
        for folder in ("/data/local/tmp", "/data/local/tmp/other", "/data/local/tmp/pjdfa-s2/../other"):
            with self.assertRaises(ValueError), device.device_files(["adb"], folder, []):
                self.fail()
        run.assert_not_called()

    @patch("pjd.device.subprocess.check_output", return_value=b"1\n5\nA\nB\r\nbad\n")
    @patch("pjd.device.subprocess.run")
    def test_exits_and_raw_bytes(self, run, read):
        with tempfile.TemporaryDirectory() as tmp, patch("pjd.device.config.load") as load:
            load.return_value.build = Path(tmp)
            result = device.run_cli(["adb"], "/data/local/tmp/pjdfa-s2", ["./pjdmod", "a b"], b"\0\r\n")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, b"A\nB\r\n")
        self.assertEqual(result.stderr, b"bad\n")
        self.assertIn("push", run.call_args.args[0])
        self.assertIn("'a b'", read.call_args.args[0][-1])
        self.assertLessEqual(read.call_args.kwargs["timeout"], 180)

    @patch("pjd.device.test_phone", return_value=["adb"])
    @patch("pjd.device.Process")
    @patch("pjd.device.subprocess.run")
    def test_total_timeout_stops_worker_and_cleans_own_install(self, run, process, phone):
        app = Mock()
        app.PKG = "dev.pjdfa.s2"
        app.package_present.side_effect = [False, True]
        worker = process.return_value
        worker.is_alive.return_value = True
        with self.assertRaisesRegex(TimeoutError, "900"):
            device.timed_phone(Mock(), app, [])
        self.assertLessEqual(worker.join.call_args_list[0].args[0], 900)
        worker.terminate.assert_called_once()
        commands = [call.args[0] for call in run.call_args_list]
        self.assertIn(["adb", "uninstall", "dev.pjdfa.s2"], commands)
        self.assertIn("rm -r", commands[-1][-1])

    @patch("pjd.device.test_phone", return_value=["adb"])
    @patch("pjd.device.Process")
    @patch("pjd.device.subprocess.run")
    def test_existing_app_is_never_overwritten(self, run, process, phone):
        app = Mock()
        app.package_present.return_value = True
        with self.assertRaisesRegex(RuntimeError, "已有"):
            device.timed_phone(Mock(), app, [])
        process.assert_not_called()
        run.assert_not_called()
