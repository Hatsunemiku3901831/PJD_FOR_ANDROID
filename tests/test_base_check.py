import struct
import tempfile
import unittest
from pathlib import Path

from pjd import base_check


class BaseReview(unittest.TestCase):
    def test_table_reader_uses_slot_and_local_number(self):
        # 两组，一张纹理，字符串偏移手排。纹理属于组 1，组内编号 9。
        header = (2, 16, 1, 48, 10, 60, 62, 0, 20, 64, 66, 1, 42, 68)
        for shift, bits in [(15, 0x10008009), (16, 0x10010009)]:
            data = struct.pack("<15I", *header, bits) + b"A\0a\0B\0b\0T\0"
            groups, rows = base_check.sprite_rows(data, shift)
            self.assertEqual(groups, [(10, "A", "a", 0), (20, "B", "b", 1)])
            self.assertEqual(rows, [(42, "T", 1, 1, 9)])

    def test_mount_without_extra(self):
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root)
            rules = {"sprites": {"source": "x", "copies": ["a", "b"]},
                     "empty": {"without": "3", "path": "z"}}
            rows = b"/a\tt\t3\n/b\tt\t3\n/x\tt\t3\n"
            (folder / "t").write_bytes(b"abc")
            path = folder / "files.map"
            path.write_bytes(rows)
            self.assertEqual(base_check.check_mount(folder, rules, ["3"]), (b"abc", rows))
            with self.assertRaisesRegex(ValueError, "缺少"):
                base_check.check_mount(folder, rules, [])
            (folder / "blank").write_bytes(b"customize_item.length=0\r\n")
            path.write_bytes(rows + b"/z\tblank\t25\n")
            self.assertEqual(base_check.check_mount(folder, rules, []), (b"abc", rows))
            with self.assertRaisesRegex(ValueError, "引用不符"):
                base_check.check_mount(folder, rules, ["3"])
            (folder / "blank").write_bytes(b"x" * 25)
            with self.assertRaisesRegex(ValueError, "25"):
                base_check.check_mount(folder, rules, [])
