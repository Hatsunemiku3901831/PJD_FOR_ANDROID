"""输入配置的生成和拒错。键位与触控结果另由 tests/session/input.c 写死。"""

import tempfile
import unittest
from pathlib import Path

from pjd import config, generate


class InputHeaders(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.profile = root / "version/test"
        self.profile.mkdir(parents=True)
        self.out = root / "headers"
        self.overlay = self.profile / "overlay.tsv"
        self.keys = root / "test/keyboard.tsv"
        self.keys.parent.mkdir()
        self.overlay.write_bytes((config.PROFILE / self.overlay.name).read_bytes())
        (self.profile / "play_layout.h").write_text("// 测试布局\n", "utf-8")
        self.keys.write_bytes((config.ROOT / "profiles" / config.PROFILE.name / self.keys.name).read_bytes())

    def test_generate(self):
        generate.input_headers(self.profile, self.out)
        controls = self.out / "ext_overlay_table.h"
        keyboard = self.out / "PJDKeyMap.h"
        table = controls.read_text("utf-8")
        self.assertEqual((self.out / "play_layout.h").read_text("utf-8"), "// 测试布局\n")
        self.assertIn("#define DM_AOV_N 19", table)
        self.assertEqual(table.count("OV_BUTTON"), 32)
        self.assertEqual(table.count('"○"'), 2)
        self.assertEqual(keyboard.read_text("utf-8").count("AKEYCODE_"), 25)
        # 修改源表的标签和实键，二次生成必须跟着变。
        self.overlay.write_text(self.overlay.read_text("utf-8").replace("○", "A"), "utf-8")
        self.keys.write_text(self.keys.read_text("utf-8").replace("KeyW", "KeyV"), "utf-8")
        generate.input_headers(self.profile, self.out)
        self.assertEqual(controls.read_text("utf-8").count('"A"'), 2)
        self.assertIn("AKEYCODE_V", keyboard.read_text("utf-8"))

    def test_reject_keys(self):
        first = self.keys.read_text("utf-8")
        for broken, line in (("KeyA", 3), ("Unknown", 2), ("KeyV\tBogus", 2)):
            with self.subTest(broken=broken):
                self.keys.write_text(first.replace("KeyW", broken), "utf-8")
                with self.assertRaisesRegex(ValueError, rf"keyboard\.tsv:{line}"):
                    generate.input_headers(self.profile, self.out)
        self.keys.write_text(first.replace("KeyW\tUp", "KeyW\tBogus"), "utf-8")
        with self.assertRaisesRegex(ValueError, r"keyboard\.tsv:2"):
            generate.input_headers(self.profile, self.out)

    def test_reject_layout(self):
        first = self.overlay.read_text("utf-8")
        for before, broken in (("phone\tleft", "phone\tup"), ("0.125926", "NaN"),
                               ("DM_BTN_ZL", "DUMMY"), ("phone", "other")):
            with self.subTest(before=before):
                self.overlay.write_text(first.replace(before, broken), "utf-8")
                with self.assertRaisesRegex(ValueError, r"overlay\.tsv"):
                    generate.input_headers(self.profile, self.out)
        self.overlay.write_text("\n".join(first.splitlines()[:-1]), "utf-8")
        with self.assertRaisesRegex(ValueError, r"overlay\.tsv"):
            generate.input_headers(self.profile, self.out)
