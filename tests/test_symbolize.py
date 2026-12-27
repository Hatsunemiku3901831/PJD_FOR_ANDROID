import unittest
from pathlib import Path
from unittest.mock import patch
from tempfile import TemporaryDirectory

from pjd import symbolize


class SymbolizeTests(unittest.TestCase):
    def test_android_tombstone(self):
        lines = """F DEBUG: #00 pc 0000000000001234  /data/app/a/lib/arm64/libexample.so ($s4test+52) (BuildId: 0aBc)
F DEBUG: #01 pc 0000000000005678  /data/app/a/base.apk!lib/arm64-v8a/libexample.so (offset 0x1000)
F DEBUG: #02 pc 0000000000000090  /system/lib64/libc.so (memcpy+4)
F DEBUG: signal 5 (SIGTRAP), code 1
"""
        frames = list(symbolize.frames(lines, "libexample.so"))
        self.assertEqual(frames, [(0, 0x1234, "0abc"), (1, 0x5678, "")])
        self.assertEqual(list(symbolize.frames(lines, "libexamplexso")), [])

    def test_apk_library_and_multiple_crashes(self):
        lines = """#02 pc 0000000000000090 /data/app/a/base.apk!libsample.so (BuildId: 1234)
#00 pc 0000000000000190 /data/app/b/lib/arm64/libsample.so (BuildId: 4567)
"""
        self.assertEqual(list(symbolize.frames(lines, "libsample.so")), [(2, 0x90, "1234"), (0, 0x190, "4567")])

    def test_mismatched_build_is_never_symbolized(self):
        with TemporaryDirectory() as tmp:
            so = Path(tmp, "libsample.so")
            so.touch()
            with patch("pjd.symbolize.build_id", return_value="babc"), patch("pjd.symbolize.lookup") as lookup:
                with self.assertRaisesRegex(ValueError, "abcd.*babc"):
                    symbolize.resolve(None, "#01 pc 00000234 libsample.so (BuildId: abcd)", so)
                lookup.assert_not_called()

    def test_missing_library_and_missing_symbols(self):
        with self.assertRaisesRegex(ValueError, "libsample.so"):
            symbolize.resolve(None, "#03 pc 00000000 libother.so", Path("libsample.so"))
        with patch("pjd.symbolize.lookup", return_value="??\n??:0:0\n"):
            with self.assertRaisesRegex(ValueError, "行号"):
                symbolize.resolve(None, "#03 pc 00000100 libsample.so", Path("libsample.so"))

    def test_resolved_inline_frames(self):
        with patch("pjd.symbolize.lookup", return_value="0x150\nsample.check()\n/App/Probe.swift:18:5\n"):
            stack = symbolize.resolve(None, "#04 pc 00000150 libsample.so", Path("libsample.so"))
        self.assertIn("sample.check()", stack)
        self.assertIn("Probe.swift:18:5", stack)
