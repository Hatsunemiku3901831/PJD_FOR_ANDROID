"""K11 的独立读表器只用现场造的输入测试。"""

import csv
import gzip
import io
import struct
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from tools import pack_expect as oracle


class ExpectationTests(unittest.TestCase):
    def test_identity_uses_author_or_explicit_id(self):
        self.assertEqual(oracle.identity(dict(name="Demo", author="Alice"), "替代名"), "mods-demo-alice-8ce45ac7")
        self.assertEqual(oracle.identity(dict(id="中文", name="Demo", author="Alice"), "替代名"),
                         "mods-pack-72726d88")
        self.assertNotEqual(oracle.identity(dict(name="Demo"), "甲"), oracle.identity(dict(name="demo"), "甲"))

    def test_whole_gzip_member_must_match_the_directory(self):
        # FArC 中有一张只含空模型头的模型，和一个占位贴图成员。
        obj = struct.pack("<9I", 0x05062500, *([0] * 8))
        texture = gzip.compress(b"texture")
        body = gzip.compress(obj)
        group = ("obj", "tex", {})
        for tail in (b"", b"\x05" * 5):
            with self.subTest(tail=tail):
                header = struct.pack(">4sII", b"FArC", 36, 1)
                header += b"obj\0" + struct.pack(">III", 44, len(body), len(obj))
                header += b"tex\0" + struct.pack(">III", 44 + len(body), len(texture + tail), 7)
                self.assertEqual(oracle.matches_model(header + body + texture + tail, group), not tail)

    def test_whole_pv_number_is_reserved_only_for_its_own_song(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = ["light_param/light_pv7.txt", "light_param/light_pv_07s.txt",
                     "light_param/light_pv70.txt", "light_param/light_pv77.txt"]
            (root / "rom/light_param").mkdir(parents=True)
            for key in paths:
                (root / "rom" / key).write_bytes(b"data")
            (root / "logs").mkdir()
            (root / "logs/demo").write_bytes(b"ignored")
            self.assertEqual(oracle.inventory(root, {7}, SimpleNamespace(paths=set(paths[:-1]))), (23, 1))

    def test_background_requires_all_primary_assets(self):
        need = {"motions": {"动作"}, "stages": {"舞台"}}
        partial = dict(need, motions=set())
        self.assertEqual(oracle.background(need, partial, False, False), "cover")
        self.assertEqual(oracle.background(need, partial, True, False), "movie")
        self.assertEqual(oracle.background(need, need, True, False), "3d")
        self.assertEqual(oracle.background(need, need, True, True), "movie")
        self.assertEqual(oracle.background(need, need, False, True), "3d")
        self.assertEqual(oracle.background({}, need, False, False), "cover")

    def test_tsv_keeps_pack_order_and_does_not_count_unplayable_charts(self):
        song = dict(id="demo-7", key="demo-7/pv-7", slot=None, lock=None, revision=None,
                    charts={"hard.0": "a" * 64}, discarded={}, reason="S16", background=None, with_core=None)
        pack = dict(id="demo", kind="歌曲", bytes=8, accepted=0, total=1,
                    costumes=0, hair=0, items=0, resources=0, songs={7: song})
        empty = dict(pack, id="zero", kind="资源", resources=1, total=0, songs={})
        text = oracle.serialize({"乙": pack, "甲": empty})
        self.assertNotIn("\r", text)
        self.assertTrue(text.endswith("\n"))
        first, second = csv.DictReader(io.StringIO(text), delimiter="\t")
        self.assertEqual((first["文件夹"], first["收下档数"], first["拒收"]), ("乙", "0", "S16"))
        self.assertEqual((second["文件夹"], second["原号"], second["资源"]), ("甲", "", "1"))
        self.assertNotIn(None, second.values())
