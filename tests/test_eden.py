"""Eden 真包核对脚本的独立用例，只使用自制输入。"""

import hashlib
import struct
import tempfile
import unittest
from pathlib import Path

from pjd import eden


class EdenTests(unittest.TestCase):
    def test_author_and_number(self):
        with tempfile.TemporaryDirectory() as tmp:
            mods = Path(tmp)
            samples = [
                ("EdenAPack", "Eden", "Eden Project Team", [1450, 1369, 42]),
                ("EdenBPack", "Demo", "Alice", [1369]),
            ]
            for folder, name, author, numbers in samples:
                path = mods / folder
                (path / "rom").mkdir(parents=True)
                text = f'name = "{name}"\nauthor = "{author}"\nversion = "1.0.0"\n'
                (path / "config.toml").write_text(text, encoding="utf-8-sig")
                rows = "".join(f"pv_{n:03d}.song_name=Test\npv_{n:03d}.bpm=120\n" for n in numbers)
                (path / "rom/mod_pv_db.txt").write_text(rows, encoding="utf-8-sig")
            rows = eden.songs(mods, {1369: ("edenclubmixpack-1369", "a"*64)}, {42}, 24575)
            self.assertEqual([row["original"] for row in rows], [42, 1369, 1450, 1369])
            self.assertEqual([row["slot"] for row in rows], [24575, 1369, 1450, None])
            self.assertEqual(rows[1]["pack"], "mods-eden-eden-project-team-6eca0274")
            self.assertEqual(rows[1]["key"], "edenclubmixpack-1369/pv-1369")
            self.assertEqual(rows[-1]["key"], "mods-demo-alice-8ce45ac7-1369/pv-1369")

    def test_double_end_keeps_both_commands(self):
        source = struct.pack("<8I", 0x14050921, 1, 32, 32, 1, 35, 32, 0)
        self.assertEqual(eden.chart(source), ("double", hashlib.sha256(source).hexdigest()))

    def test_eight_notes_after_end(self):
        first = struct.pack("<4I", 0x14050921, 1, 100, 32)
        pair = struct.pack("<10I", 1, 120, 6, 0, 1, 2, 3, 4, 5, 6)
        kept = first + bytes(4)
        normal = hashlib.sha256(kept).hexdigest()
        self.assertEqual(eden.chart(kept), ("normal", normal))
        self.assertEqual(eden.chart(first + pair * 8 + bytes(4)), ("trim", normal))
        with self.assertRaises(ValueError):
            eden.chart(first + pair * 7 + bytes(4))

    def test_whole_song_vector(self):
        # identity.md 第 4 节的独立向量，版次按整数写入，难度按字节排序。
        actual = eden.revision([("hard", 0, "b" * 64), ("extreme", 1, "a" * 64)])
        self.assertEqual(actual, "5254504345ef55a4750d9dfa4b3f63bfb2f102221895a8bf8532db7819b01543")

    def test_same_counts_but_wrong_content(self):
        song = dict(folder="Test", original=1001, id="sample", slot=1001)
        expected = {"songs": [song], "doatz": {"1": {"revision": "whole", "charts": {"hard.0": "sample"}}}}
        for field in ("slot", "id"):
            with self.assertRaisesRegex(ValueError, "原号 1001"):
                eden.compare(expected, dict(expected, songs=[dict(song, **{field: "changed"})]))
        for field in ("charts", "revision"):
            with self.assertRaisesRegex(ValueError, "Doatz 原号 1"):
                eden.compare(expected, dict(expected, doatz={"1": dict(expected["doatz"]["1"], **{field: "changed"})}))
