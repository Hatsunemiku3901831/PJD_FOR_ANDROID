import io
import os
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from pjd import phone
from pjd.manifest import digest


class FakeAdb:
    def __init__(self):
        self.serial = "test-device-id"
        self.devices = f"{self.serial}\tdevice\n"
        self.props = "31\narm64-v8a,armeabi-v7a\nSM8475\n"
        self.calls = []
        self.apk = ""
        self.owner = ""
        self.started = False
        self.game = ""
        self.thermal = [(350, 0)]
        self.hang = ""
        self.error = ""
        self.now = 0

    def sleep(self, seconds):
        self.now += seconds

    def run(self, command, *, capture_output, timeout):
        assert capture_output and timeout > 0
        executable, *args = map(str, command)
        assert executable == "fake-adb"
        if args == ["devices"]:
            return subprocess.CompletedProcess(command, 0, f"List of devices attached\n{self.devices}".encode(), b"")
        assert args[:2] == ["-s", self.serial]
        args = args[2:]
        self.calls.append((args, timeout))
        if self.hang and self.hang in " ".join(args):
            raise subprocess.TimeoutExpired(command, timeout)
        if self.error and self.error in " ".join(args):
            return subprocess.CompletedProcess(command, 1, b"", f"device {self.serial} failed".encode())
        if args[0] == "shell":
            result = self.shell(args[1]).encode()
        elif args[0] == "exec-out":
            result = b"\x00\n\x1a\xff\r"
        elif args[0] == "install":
            assert args[1] == "-r"
            self.apk = digest(Path(args[2]))
            result = b"Success\n"
        elif args[0] == "push":
            assert args[1] == "-Z"
            result = b""
        else:
            raise AssertionError(args)
        return subprocess.CompletedProcess(command, 0, result, b"")

    def shell(self, cmd):
        if cmd.startswith("getprop "):
            return self.props
        if cmd == f"pm path {phone.PACKAGE}":
            return "package:/data/app/example/base.apk\n" if self.apk else ""
        if cmd == "sha256sum /data/app/example/base.apk":
            return self.apk + "  /data/app/example/base.apk\n"
        if cmd == f"pm list packages -U {phone.PACKAGE}":
            return f"package:{phone.PACKAGE}.other uid:10222\npackage:{phone.PACKAGE} uid:10912\n"
        if cmd == f"stat -c %u {phone.ROOT}":
            return self.owner
        if cmd.startswith("am start -W") and cmd.endswith(f"{phone.PACKAGE}/.MainActivity"):
            self.started = True
            self.owner = "10912"
            return "Status: ok\r\n"
        if cmd == f"am start -W -n {phone.PACKAGE}/.GameProbeActivity --es op prepare":
            self.owner = "10912"
            return "Status: ok\r\n"
        if cmd == f"am force-stop {phone.PACKAGE}":
            self.started = False
            return ""
        if cmd in (f"pidof {phone.PACKAGE}:game", f"pidof {phone.PACKAGE}:game {phone.PACKAGE}:work"):
            return self.game
        if cmd.startswith("dumpsys battery "):
            temp, status = self.thermal[0]
            if len(self.thermal) > 1:
                self.thermal.pop(0)
            return f"  temperature: {temp}\nThermal Status: {status}\n"
        if cmd.startswith("df -k /data"):
            return "/dev/block/example 12000 9000 3000 75% /data\n"
        if cmd.startswith(f"tail -n 200 {phone.ROOT}/log.txt"):
            return "应用日志 " + self.serial
        if cmd == "date":
            return "2026-12-27\r\n"
        raise AssertionError(cmd)


class PhoneTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.cfg = SimpleNamespace(logs=Path(folder.name), executable=lambda name: "fake-" + name)
        self.app = Path(folder.name, "sample.apk")
        self.app.write_bytes(b"app")
        self.fake = FakeAdb()
        self.out = self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(patch.dict(os.environ, ANDROID_SERIAL=""))
        self.enterContext(patch("pjd.phone.subprocess.run", side_effect=self.fake.run))
        self.enterContext(patch("pjd.phone.time.monotonic", side_effect=lambda: self.fake.now))
        self.enterContext(patch("pjd.phone.time.sleep", side_effect=self.fake.sleep))

    def commands(self):
        return [" ".join(args) for args, timeout in self.fake.calls]

    def test_select_only_the_explicit_device(self):
        self.fake.devices += "second\tdevice\n"
        with self.assertRaisesRegex(ValueError, "ANDROID_SERIAL"):
            phone.connect(self.cfg)
        self.assertEqual(self.commands(), [])
        with patch.dict(os.environ, ANDROID_SERIAL=self.fake.serial):
            phone.connect(self.cfg)
        self.assertNotIn(self.fake.serial, self.out.getvalue())

    def test_unauthorized_and_missing_devices(self):
        self.fake.devices = "second\tunauthorized\n"
        with self.assertRaisesRegex(ValueError, "授权"):
            phone.connect(self.cfg)
        self.fake.devices += "other\tdevice\n"
        with patch.dict(os.environ, ANDROID_SERIAL=self.fake.serial), self.assertRaisesRegex(ValueError, "指定"):
            phone.connect(self.cfg)
        self.assertEqual(self.commands(), [])

    def test_device_requirements_precede_install(self):
        for sdk, abi, chip, reason in [(30, "arm64-v8a", "SM8475", "API 31"),
                                       (31, "x86_64", "SM8550", "arm64-v8a"),
                                       (36, "arm64-v8a", "MT6989", "骁龙 8"),
                                       (35, "arm64-v8a", "Snapdragon 7 Gen 3", "骁龙 8")]:
            self.fake.props = f"{sdk}\n{abi}\n{chip}\n"
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                phone.connect(self.cfg).install(self.app)
        self.assertTrue(all(c.startswith("shell getprop ") for c in self.commands()))

    def test_device_not_restricted_to_one_model(self):
        for chip in ("SM8475", "SM8550-AB", "Qualcomm SM8650", "Snapdragon 8 Gen 3", "Snapdragon® 8 Elite"):
            self.fake.props = f"34\narm64-v8a\n{chip}\n"
            with self.subTest(chip=chip):
                phone.connect(self.cfg)

    def test_first_install_and_repeated_launch(self):
        target = phone.connect(self.cfg)
        self.assertTrue(target.install(self.app))
        self.assertFalse(self.fake.started)
        self.assertEqual(self.fake.owner, "10912")
        self.assertFalse(any("mkdir" in cmd for cmd in self.commands()))
        self.fake.calls.clear()
        self.assertFalse(target.install(self.app))
        self.assertFalse(any(cmd.startswith(("install", "push", "shell am")) for cmd in self.commands()))
        self.fake.game = "4920"
        self.assertEqual(target.launch(), 4920)
        self.assertTrue(self.fake.started)

    def test_installed_but_folder_absent(self):
        self.fake.apk = digest(self.app)
        self.assertFalse(phone.connect(self.cfg).install(self.app))
        self.assertEqual(self.fake.owner, "10912")
        self.assertFalse(self.fake.started)
        self.assertFalse(any(cmd.startswith("install") for cmd in self.commands()))

    def test_corrupt_apk_and_wrong_owner(self):
        self.fake.apk = "0" * 64
        self.fake.owner = "2000"
        with self.assertRaisesRegex(ValueError, "不属于应用"):
            phone.connect(self.cfg).install(self.app)
        self.assertEqual(self.fake.apk, digest(self.app))
        self.assertFalse(any("uninstall" in cmd or " rm " in cmd or " mv " in cmd for cmd in self.commands()))

    def test_available_and_binary_output(self):
        target = phone.connect(self.cfg)
        self.assertEqual(target.available(), 3000 * 1024)
        self.assertEqual(target.shell("date"), "2026-12-27\n")
        self.assertEqual(target.exec_out("read"), b"\x00\n\x1a\xff\r")

    def test_shell_errors_hide_serial(self):
        target = phone.connect(self.cfg)
        self.fake.error = "date"
        self.assertEqual(target.shell("date", check=False), "")
        with self.assertRaisesRegex(ValueError, "失败") as error:
            target.shell("date")
        self.assertNotIn(self.fake.serial, str(error.exception))

    def test_cooling_is_excluded_from_all_deadlines(self):
        target = phone.connect(self.cfg)
        self.fake.thermal = [(420, 0), (410, 3), (419, 2)]
        with target.stage("总计", 9), target.stage("推送", 6):
            self.fake.sleep(1)
            self.assertEqual(target.cool(), 10)
            self.assertEqual(target.cool(), 0)
            target.push(self.app, "/fake")
            self.assertEqual(self.fake.calls[-1][1], 5)

    def test_deploy_without_launch_uses_only_probe_for_missing_directory(self):
        target = phone.connect(self.cfg)
        self.assertTrue(target.install(self.app, probe=True))
        self.assertFalse(target.install(self.app, probe=True))
        commands = self.commands()
        self.assertEqual(sum("GameProbeActivity" in c for c in commands), 1)
        self.assertFalse(any("MainActivity" in c or "force-stop" in c for c in commands))
        self.fake.game = "84"
        with self.assertRaisesRegex(ValueError, "保留现有会话"):
            target.install(self.app, probe=True)

    def test_timeout_keeps_only_package_logs_and_stops_app(self):
        target = phone.connect(self.cfg)
        target.install(self.app)
        self.fake.hang = "push"
        with self.assertRaisesRegex(TimeoutError, "传输.*push.*超时") as error:
            with target.stage("传输", 2400):
                self.fake.sleep(2395)
                target.push(self.app, "/fake")
        self.assertNotIn(self.fake.serial, str(error.exception))
        self.assertEqual(self.fake.calls[-3][1], 5)
        self.assertIn("logcat -d -b main -b crash --uid=10912", self.commands()[-2])
        self.assertEqual(self.commands()[-1], f"shell am force-stop {phone.PACKAGE}")
        log, = (self.cfg.logs / "B12").glob("timeout-*.log")
        self.assertNotIn(self.fake.serial, log.read_text("utf-8"))

    def test_no_game_process_is_not_a_successful_launch(self):
        target = phone.connect(self.cfg)
        with self.assertRaisesRegex(TimeoutError, "启动游戏.*超时"):
            target.launch()
        self.assertFalse(self.fake.started)
        self.assertNotIn("logcat", self.commands()[-2])

    def test_elapsed_stage_also_bounds_local_work(self):
        target = phone.connect(self.cfg)
        with self.assertRaisesRegex(TimeoutError, "核对.*超时"):
            with target.stage("核对", 2):
                self.fake.sleep(3)
