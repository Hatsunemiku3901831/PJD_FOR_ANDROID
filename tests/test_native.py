import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pjd import ctest, runtime
from tools import gate


class NativeTests(unittest.TestCase):
    @patch.dict(os.environ, ANDROID_SERIAL="")
    def test_test_device_only(self):
        listing = "List of devices attached\nx device model:other\ny unauthorized model:ALT_AL00\n"
        self.assertIsNone(ctest.test_device(listing))
        self.assertEqual(ctest.test_device(listing + "z device model:ALT_AL00\n"), "z")

    def test_native_respects_selected_serial_without_fallback(self):
        devices = ("a device model:ALT_AL00\nb device model:ALT_AL00\n"
                   "c unauthorized model:ALT_AL00\nd device model:other\n")
        with patch.dict(os.environ, ANDROID_SERIAL="b"):
            self.assertEqual(ctest.test_device(devices), "b")
        for serial in ("c", "d", "missing", ""):
            with patch.dict(os.environ, ANDROID_SERIAL=serial), self.assertRaisesRegex(ValueError, "ANDROID_SERIAL"):
                ctest.test_device(devices)

    def test_manifest_change_and_source_isolation(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            folder = out / "gen/example"
            folder.mkdir(parents=True)
            obj = out / "obj/host_ext_unity.c.o"
            obj.parent.mkdir()
            obj.touch()
            files = []
            for i in (1, 2):
                path = Path(tmp, f"{i}.c")
                path.write_text(f"static void observe(void) {{ }}\nvoid f{i}(void) {{ observe(); }}\n")
                files.append(path)
            manifest = runtime.write_sources(out, "example", files)
            self.assertFalse(obj.exists())  # 旧目标的 .d 里没有可选清单
            original = manifest.stat().st_mtime_ns
            obj.touch()
            runtime.write_sources(out, "example", files)
            self.assertTrue(obj.is_file())
            self.assertEqual(manifest.stat().st_mtime_ns, original)
            text = manifest.read_text("utf-8")
            self.assertIn("#define observe ext_0_observe", text)
            self.assertIn("#define observe ext_1_observe", text)
            self.assertEqual(text.count("#undef observe"), 2)
            runtime.write_sources(out, "example", files[:1])
            self.assertFalse(obj.exists())
            self.assertNotIn("2.c", manifest.read_text("utf-8"))

    def test_both_observers_keep_their_private_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            files = [runtime.ROOT / name for name in ("features/long-lyrics/native/observer.c",
                                                       "features/song-limit/native/extension.c")]
            text = runtime.write_sources(Path(tmp), "example", files).read_text("utf-8")
            for name in ("observe", "state"):
                self.assertEqual(text.count(f"#define {name} "), 2)
                self.assertEqual(text.count(f"#undef {name}"), 2)

    def test_native_requires_a_successful_build_in_the_same_run(self):
        for requested, build_ok in ((["native"], True), (["native-build", "native"], True),
                                    (["native"], False), (["native-build", "native"], False)):
            with self.subTest(requested=requested, build_ok=build_ok), tempfile.TemporaryDirectory() as folder:
                calls = []

                def invoke(name, logs):
                    calls.append(name)
                    return name != "native-build" or build_ok

                with patch.object(gate.config, "logs", return_value=Path(folder)), \
                        patch.object(gate, "passes", side_effect=invoke), \
                        patch("sys.argv", ["gate", "probe", *requested]), patch("builtins.print"), \
                        self.assertRaises(SystemExit) as status:
                    gate.main()
                self.assertEqual(status.exception.code, not build_ok)
                self.assertEqual(calls, ["native-build", "native"] if build_ok else ["native-build"])

    def test_no_device_does_not_pass(self):
        with patch("pjd.ctest.subprocess.check_output", return_value="List of devices attached\n"):
            with self.assertRaisesRegex(SystemExit, "没有跑"):
                ctest.run(["adb"], Path("empty"))

    @patch.dict(os.environ, ANDROID_SERIAL="z")
    def test_cleanup_even_on_failure(self):
        with patch("pjd.ctest.subprocess.check_output", return_value="z device model:ALT_AL00\n"), \
                patch("pjd.ctest.subprocess.run", side_effect=[None, None, RuntimeError, None]) as cmd:
            with self.assertRaises(RuntimeError):
                ctest.run(["adb"], Path("out"))
            self.assertTrue(all(call.args[0][:3] == ["adb", "-s", "z"] for call in cmd.call_args_list))
            self.assertIn("rmdir", cmd.call_args.args[0][-1])
            self.assertIn("/data/local/tmp/pjdfa-native", cmd.call_args.args[0][-1])
