"""独立读表器的自制反例。故意破坏排序、登记号、头位置、成员和压缩方式。"""

import gzip
import struct
import tempfile
import unittest
from pathlib import Path

from pjd import scene_model as model, scene_verify as verify, song_model, voice_model


def archive(name, body, compressed=False):
    entry = name.encode() + b"\0"
    size = len(entry) + (24 if compressed else 20)
    packed = gzip.compress(body) if compressed else body
    header = struct.pack(">4sII", b"FArC" if compressed else b"FArc", size - 8, 1)
    extra = struct.pack(">I", len(body)) if compressed else b""
    return header + entry + struct.pack(">II", size, len(packed)) + extra + packed


class SceneModelTests(unittest.TestCase):
    def test_unmerged_lyrics(self):
        # 000 有字，001 占用，002 是中间缺句。缺句改为 0，空出的 002 可以放 000。
        fields = {0: {"lyric": b"a"}, 1: {"lyric": b"b"}, 3: {"lyric": b"a"}}
        events = [(t, n, -1) for t, n in enumerate([0, -1, 1, 2, 3])]
        numbers, _, counts = voice_model.lyric_plan(fields, [events])
        self.assertEqual([numbers.get(n, 0) for _, n, _ in events], [2, 0, 1, 0, 3])
        self.assertEqual(counts, dict(missing=1, invalid=0, excess=0))

    def test_merged_lyrics(self):
        # 先比较时间。第一档晚出现的同文沿用第二档的号，同刻则第一档在前。
        fields = {9: {"lyric": b"b"}, 200: {"lyric": b"b"}, 14: {"lyric": b"c"},
                  0: {"lyric": b"a"}, 1: {"lyric": b"b", "lyric_en": b""}}
        times = [[(10, 0, -1), (20, 9, -1), (30, 1, -1)], [(1, 200, -1), (10, 14, -1)]]
        numbers, _, _ = voice_model.lyric_plan(fields, times)
        self.assertEqual(numbers, {200: 1, 9: 1, 0: 2, 14: 3, 1: 4})

    def test_unused_lyrics(self):
        # 无需合并时保留未引用的合法行，源 000 可占用其中一行。合并后不再保留旧表。
        fields = {i: {"lyric": str(i).encode()} for i in (0, 1, 2, 3, 150)}
        fields[3]["lyric_en"] = b"x" * 256
        chart = [[(0, 0, -1), (10, 2, -1)]]
        numbers, _, _ = voice_model.lyric_plan(fields, chart)
        self.assertEqual(voice_model.lyric_table(fields, chart, numbers),
                         {1: {"lyric": b"0"}, 2: {"lyric": b"2"}, 3: {"lyric": b"3"}})
        chart[0].append((20, 150, -1))
        numbers, _, _ = voice_model.lyric_plan(fields, chart)
        self.assertEqual(voice_model.lyric_table(fields, chart, numbers),
                         {1: {"lyric": b"0"}, 2: {"lyric": b"2"}, 3: {"lyric": b"150"}})

    def test_excess_lyrics(self):
        fields = {n: {"lyric": str(n).encode()} for n in range(1, 151)}
        fields[151] = fields[150]
        numbers, _, counts = voice_model.lyric_plan(fields, [[(0, n, 1) for n in fields]])
        self.assertEqual([numbers.get(n, 0) for n in (1, 149, 150, 151)], [1, 149, 0, 0])
        self.assertEqual(counts, dict(missing=0, invalid=0, excess=1))

    def test_changes_only_first_lyric_argument(self):
        words = [0x14050921, 1, 24, 7, 24, 0, 0, 0, 24, 200, 24, 24, -1, -2, 0]
        source = struct.pack("<15i", *words)
        words[9], words[12] = 1, 0
        self.assertEqual(voice_model.renumber(source, {200: 1}), struct.pack("<15i", *words))
        self.assertEqual(voice_model.renumber(struct.pack("<15i", *words), {1: 1}), struct.pack("<15i", *words))

    def test_scene_only(self):
        prefix = [0x14050921, 1, 0, 25, 67, 1, 68, 1]
        rest = [58, 1200, 6, 1, 120001, 86000, 0, 220000, 500, 0, 1, 100000, 32, 0]
        for extra, expected in (
            ([7, 0, 0, 0, 0], "07e63b089e32675562b382ff5a2d85a2364fa473734f6082f37e5a1ed4e33a86"),
            ([14, 0], "8e7353ee8d649faefefea50b967cb447b1bdfcbae95e32767d443b93cc6200c4"),
        ):
            words = prefix + extra + rest
            data = struct.pack(f"<{len(words)}I", *words)
            self.assertEqual(song_model.revision([("easy", 0, song_model.inspect_chart(data))]), expected)
            ops = {command[0] for command in song_model.commands(data)}
            self.assertEqual(bool(model.SCENE_OPS & ops), extra[0] == 7)

    def test_selected_stage_slots(self):
        fields = {
            "field.01.stage": "OUT",
            "difficulty.easy.length": "4",
            "difficulty.easy.0.script_file_name": "bad",
            "difficulty.easy.0.field.01.stage": "BAD",
            "difficulty.easy.1.script_file_name": "first",
            "difficulty.easy.1.field.01.stage": "HIDDEN",
            "difficulty.easy.3.script_file_name": "second",
        }
        extra = {
            "field.01.stage": "OFFICIAL",
            "difficulty.easy.0.field.02.stage": "BAD",
            "difficulty.easy.1.field.01.stage": "FIRST",
            "difficulty.easy.2.field.01.stage": "BAD",
            "difficulty.easy.3.field.01.stage": "SECOND",
            "difficulty.hard.0.field.01.stage": "BAD",
        }
        got = model.scene_fields(fields, extra, {"easy.0": "T04"})
        self.assertEqual({key: val for key, val in got.items() if key.endswith(".stage")}, {
            "field.01.stage": "OFFICIAL",
            "difficulty.easy.0.field.01.stage": "FIRST",
            "difficulty.easy.1.field.01.stage": "SECOND",
        })

    def test_emitted_scene_keys(self):
        stage = "difficulty.easy.0.field.01.stage"
        main = {"difficulty.easy.0.script_file_name": "script", stage: "A"}
        self.assertEqual(verify.scene_rows(main, {"field.01.stage": "B"}), main | {"field.01.stage": "B"})
        with self.assertRaisesRegex(ValueError, "重复"):
            verify.scene_rows(main, {stage: "A"})
        with self.assertRaisesRegex(ValueError, "未入选"):
            verify.scene_rows(main, {"difficulty.easy.1.field.01.stage": "B"})
        with self.assertRaisesRegex(ValueError, "未入选"):
            verify.scene_rows(main | {"difficulty.hard.0.field.01.stage": "C"}, {})

    def test_sort(self):
        self.assertEqual(model.properties(b"# header\nx.10=a\nx.2=b\n"), {"x.10": "a", "x.2": "b"})
        for bad in (b"x.2=a\nx.10=b\n", b"x.1=a\nx.1=b\n", b"x\n"):
            with self.assertRaisesRegex(ValueError, "属性键"):
                model.properties(bad)

    def test_member(self):
        table = b"category.0.value=CAM\ncategory.length=1\nuid.0.category=CAM\nuid.0.org_uid=11500\n"
        table += b"uid.0.value=A CAM_VIEW\nuid.length=1\nuid.max=11501\n"
        with tempfile.TemporaryDirectory() as root:
            db, file = Path(root) / "registration", Path(root) / "camera"
            db.write_bytes(table)
            files = {verify.AUTH: db, "auth_3d/CAM.farc": file}
            file.write_bytes(archive("CAM_VIEW.a3da", b"abc"))
            names, _ = verify.known(files, verify.FIXTURE)
            self.assertEqual(names["auth3d"], {"CAM_VIEW", "LIGHT_ONE", "LIGHT_TWO"})
            for name, compressed in (("OTHER.a3da", False), ("CAM_VIEW.a3da", True)):
                file.write_bytes(archive(name, b"abc", compressed))
                with self.assertRaisesRegex(ValueError, "缺成员|未压缩"):
                    verify.known(files, verify.FIXTURE)
            with self.assertRaisesRegex(ValueError, "缺 auth3d"):
                verify.song_links({"field.01.auth_3d": "LOST"}, names)

    def test_mesh(self):
        # 日版登记使用大写。必须先按模型内的真实编号再按实体名转大写逐字核对。
        entries = {1: {"stage_floor"}}
        verify.mesh(entries, 1, "STAGE_FLOOR", "stage.farc")
        for ident, name in [(2, "STAGE_FLOOR"), (1, "STAGE_FLOOK")]:
            with self.assertRaisesRegex(ValueError, "网格"):
                verify.mesh(entries, ident, name, "stage.farc")

    def test_duplicate_mesh(self):
        # 实体号可重复。登记给出其中一个名字，要同时核对号和名字。
        data = bytearray(struct.pack("<9I", 0x05062500, 3, 0, 0, 0, 36, 48, 0, 0))
        data.extend(struct.pack("<6I", 60, 66, 72, 19, 0, 19))
        data.extend(b"first\0other\0last\0")
        entries, _ = model.model(data)
        for label in ("FIRST", "LAST"):
            with self.subTest(label=label):
                verify.mesh(entries, 19, label, "stage.farc")
        for index, label in [(0, "FIRST"), (19, "OTHER"), (19, "LASS"), (7, "LAST")]:
            with self.assertRaisesRegex(ValueError, "网格"):
                verify.mesh(entries, index, label, "stage.farc")

    def test_motion(self):
        data = bytearray(80)
        struct.pack_into("<6I", data, 0, 1, 24, 40, 1, 52, 255)
        struct.pack_into("<4I", data, 24, 60, 44, 1, 48)
        struct.pack_into("<3I", data, 40, 2000, 62, 8000)
        data[60:66] = b"P\0A\0B\0"
        struct.pack_into("<I", data, 16, len(data))
        data.extend(struct.pack("<255I", *([64] * 255)))
        with tempfile.TemporaryDirectory() as root:
            db, file, head = [Path(root) / k for k in ("table", "body", "head")]
            db.write_bytes(archive("mot_db.bin", data, True))
            files = {verify.MOT: db, "rob/mot_P.farc": file, "rob/mothead_P.bin": head}
            head.write_bytes(bytes(32) + struct.pack("<5I", 2000, 8000, 8000, 16, 0))
            body = struct.pack("<4I", 32, 36, 40, 44) + bytes(32)
            file.write_bytes(archive("mot_P.bin", body))
            self.assertEqual(verify.motions(files, ["B"] * 255)[0], {"A": "P"})
            with self.assertRaisesRegex(ValueError, "骨名"):
                verify.motions(files, ["B"] * 254 + ["C"])
            for bad in (bytes(16), body[:12] + struct.pack("<I", 48) + body[16:]):
                file.write_bytes(archive("mot_P.bin", bad))
                with self.assertRaisesRegex(ValueError, "动作"):
                    verify.motions(files, ["B"] * 255)
            file.write_bytes(archive("mot_P.bin", body))
            head.write_bytes(bytes(32) + struct.pack("<5I", 2000, 8000, 8001, 16, 0))
            with self.assertRaisesRegex(ValueError, "头范围"):
                verify.motions(files, ["B"] * 255)
