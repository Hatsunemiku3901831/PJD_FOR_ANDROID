"""按 K5 的先行期望表造小库。测试输入不依赖 Swift、真实包或游戏文件。"""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from pjd import library_check as check

TABLES = ["tables/roster.tsv", "tables/names.tsv", "tables/font.tsv"]
PACKS = ["乙", "mods-demo-alice-8ce45ac7"]
DEMO = (b"983\tmods-demo-alice-8ce45ac7-1369/pv-1369\t"
        b"e9f272ab37845220ee974babaa9e85006b429b8e1af51acafc7136782e2fa818\t0\n")
MAP = b"/a-b\t../../files/abc\t3\n/a.b\tout/dot\t0\n/a/key\tout/key\t5\n"


class Published(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "library"
        self.out = self.root / "applied/7"
        self.out.mkdir(parents=True)
        self.meta = self.out / "result.json"
        self.data = dict(format="pjdfa-result/1", base="K", packs=PACKS, map="files.map", tables=TABLES, files={})
        self.write(TABLES[0], DEMO)
        self.write(TABLES[1], b"")
        self.write(TABLES[2], b"")
        self.write("files.map", MAP)
        self.write("../../files/abc", b"abc")
        self.write("out/dot", b"")
        self.write("out/key", b"12345")

    def write(self, name, data):
        target = self.out / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        self.data["files"][name] = len(data)

    def save(self):
        self.meta.write_text(json.dumps(self.data, ensure_ascii=False), encoding="utf-8")

    def verify(self):
        self.save()
        return check.verify(self.out, "K", PACKS)

    def test_normal(self):
        rows = self.verify()
        self.assertEqual(list(rows), ["/a-b", "/a.b", "/a/key"])
        self.assertEqual([n for _, n in rows.values()], [3, 0, 5])
        self.assertEqual([p.read_bytes() for p, _ in rows.values()], [b"abc", b"", b"12345"])
        self.assertEqual(rows["/a-b"][0], self.root / "files/abc")
        self.assertEqual((self.out / TABLES[0]).read_bytes(), DEMO)

    def test_applied_response(self):
        self.save()
        current = self.root / "current"
        target = "applied/7/result.json"
        current.write_text(json.dumps(dict(result=target)), "utf-8")

        def answer(path):
            def call(operation, **options):
                if operation == "apply":
                    self.assertEqual(options, {"mounted": []})
                    return {"result": path}
                self.assertEqual(operation, "list")
                return {"pending": False}

            return check._published(call, self.root, Path("K"), PACKS)

        self.assertEqual(answer(target), self.out)
        before = check._result_bytes(self.root)
        for path in (None, "/applied/7/result.json", "applied/../7/result.json", "applied/8/result.json"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                answer(path)
        self.assertEqual(check._result_bytes(self.root), before)
        (self.out / "out/key").write_bytes(b"abcde")
        self.assertNotEqual(check._result_bytes(self.root), before)

    def test_empty(self):
        for name in ("files.map", "out/key", "out/dot", "../../files/abc"):
            (self.out / name).unlink()
            del self.data["files"][name]
        self.data.update(map=None, packs=[])
        self.write(TABLES[0], b"")
        self.save()
        self.assertEqual(check.verify(self.out, "K", []), {})
        for name, value in ((TABLES[0], DEMO), ("files.map", b"")):
            self.write(name, value)
            self.save()
            with self.assertRaises(ValueError):
                check.verify(self.out, "K", [])
            if name == TABLES[0]:
                self.write(name, b"")

    def test_alias_and_byte_order(self):
        # 同一份原件可供多个路径使用，退到库根看的是净层数。
        self.write("files.map", MAP + "/é\tout//./../../../files/abc\t3\n/字\tout/key\t5\n".encode())
        rows = self.verify()
        self.assertEqual(rows["/é"], rows["/a-b"])
        self.assertEqual(rows["/字"], rows["/a/key"])

    def test_result(self):
        for field, value in (("format", "pjdfa-result/0"), ("base", "K2"), ("packs", PACKS[::-1]),
                             ("packs", PACKS * 2), ("map", "/files.map"), ("map", None), ("tables", TABLES[:2]),
                             ("tables", ["../../other.tsv", *TABLES[1:]]), ("files", [])):
            with self.subTest(field=field, value=value):
                before = self.data[field]
                self.data[field] = value
                with self.assertRaisesRegex(ValueError, r"result\.json"):
                    self.verify()
                self.data[field] = before
        self.save()
        self.meta.write_text(self.meta.read_text("utf-8").replace('"base":', '"base":"K","base":'), "utf-8")
        with self.assertRaisesRegex(ValueError, r"result\.json"):
            check.verify(self.out, "K", PACKS)

    def test_files(self):
        for name, size in (("out/dot", False), ("out/dot", 0.0), ("out/key", -1), ("files.map", 3),
                           ("tables/names.tsv", 1), ("../../files/abc", 4), ("result.json", 42),
                           ("../../../out/key", 5), ("out/./key", 5), ("out/extra", 0)):
            with self.subTest(name=name, size=size):
                original = self.data["files"].copy()
                self.data["files"][name] = size
                with self.assertRaises(ValueError):
                    self.verify()
                self.data["files"] = original
        for name in ("out/key", "tables/font.tsv", "../../files/abc", "files.map"):
            before = self.data["files"].pop(name)
            with self.assertRaises(ValueError):
                self.verify()
            self.data["files"][name] = before

    def test_missing_and_truncated(self):
        for name in ("out/key", "../../files/abc", "tables/roster.tsv", "tables/font.tsv", "files.map"):
            with self.subTest(name=name):
                target = self.out / name
                payload = target.read_bytes()
                if payload:
                    target.write_bytes(payload[:-1])
                    with self.assertRaisesRegex(ValueError, target.name):
                        self.verify()
                target.unlink()
                with self.assertRaisesRegex(ValueError, target.name):
                    self.verify()
                target.write_bytes(payload)
        (self.out / "out/stray").write_bytes(b"lost")
        with self.assertRaises(ValueError):
            self.verify()

    def test_map_structure(self):
        for mutation in (MAP[:-1], b"\xef\xbb\xbf" + MAP, b"\xff" + MAP, MAP + b"\n", MAP.replace(b"\n", b"\r\n"),
                         MAP.replace(b"\t3", b"\t3\t"), MAP.replace(b"\t3", b"\t-3"), MAP.replace(b"\t3", b"\t03"),
                         MAP.replace(b"\t3", b"\t9223372036854775808"), MAP.replace(b"\t3", b"\t4"),
                         MAP.replace(b"/a.b", b"/a-b"), MAP.replace(b"/a.b", b"/a"), MAP.replace(b"/a-b", b"/a"),
                         MAP.replace(b"/a-b", b"/zz"), MAP.replace(b"/a-b", b"/a\0b")):
            self.write("files.map", mutation)
            with self.subTest(mutation=mutation[:32]), self.assertRaisesRegex(ValueError, r"files\.map"):
                self.verify()

    def test_game_paths(self):
        for path in ("", "/", "rom:/a", "a", "/a/", "/./a", "/a/../b", "//a", "/a\\b", "/" + "字" * 256):
            self.write("files.map", MAP.replace(b"/a-b", path.encode()))
            with self.subTest(path=path[:20]), self.assertRaisesRegex(ValueError, r"files\.map:1"):
                self.verify()

    def test_physical_paths(self):
        for path in ("/x", "C:/x", "C:x", "\\\\server\\file", "..\\files\\abc", "../../../library/files/abc",
                     "foo/../../../../library/files/abc", "out", ".", "a" * 1024 + "/../../../files/abc"):
            self.write("files.map", MAP.replace(b"../../files/abc", path.encode()))
            with self.subTest(path=path[:20]), self.assertRaisesRegex(ValueError, r"files\.map:1"):
                self.verify()

    def test_roster(self):
        for bad in (DEMO + DEMO, DEMO + DEMO.replace(b"983\t", b"985\t"),
                    DEMO + DEMO.replace(b"demo-", b"other-"), DEMO.replace(b"983", b"700"), DEMO.replace(b"983", b"1"),
                    DEMO.replace(b"983", b"1000"), DEMO.replace(b"983", b"0983"), DEMO.replace(b"mods-", b"Mods-"),
                    DEMO.replace(b"e9f", b"E9F"), DEMO.replace(b"\t0\n", b"\t4\n"), DEMO[:-1], b"\n"):
            self.write(TABLES[0], bad)
            with self.subTest(bad=bad[:32]), self.assertRaisesRegex(ValueError, r"roster\.tsv"):
                self.verify()

    def test_other_tables(self):
        self.write(TABLES[1], "1\t769\t春风\n2\t769\t春风 发饰\n".encode())
        self.write(TABLES[2], b"cell\t0\t4056\t76\t1396\nextra\t9f98\n")
        self.verify()
        for index, bad in ((1, b"1\t0\tx\n"), (1, b"2\t1536\tx\n"), (1, b"1\t1\t\n"),
                           (1, b"1\t1\tx\n1\t1\ty\n"), (2, b"cell\t1\t2\t3\t4\n"), (2, b"extra\tABCD\n"),
                           (2, b"extra\t9f98\ncell\t0\t4056\t76\t1396\n")):
            name = TABLES[index]
            self.write(name, bad)
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, Path(name).name):
                self.verify()
            self.write(name, b"")


class Models(unittest.TestCase):
    def test_earliest_valid(self):
        cases = list(check.order_cases())
        self.assertEqual(len(cases), 48)
        self.assertEqual(len({(order, enabled) for order, enabled, _ in cases}), 48)
        self.assertEqual(sum(len(rows) for _, _, rows in cases), 192)
        self.assertEqual(next(rows for order, enabled, rows in cases if order == "甲乙丙" and len(enabled) == 3),
                         {820: "甲", 821: "甲", 822: "乙", 823: "丙"})
        self.assertEqual(next(rows for order, enabled, rows in cases if order == "丙乙甲" and len(enabled) == 3),
                         {820: "乙", 821: "丙", 822: "丙", 823: "丙"})
        self.assertEqual(sum(value is None for _, _, rows in cases for value in rows.values()), 60)

    def test_twenty_samples(self):
        self.assertEqual(check.percentile([999, 300] + list(range(18))), 300)
        for bad in ([2] * 19, [2] * 21, [2] * 19 + [float("nan")], [-1] + [2] * 19, [2] * 18 + [300.01, 999]):
            with self.subTest(sample=bad[-2:]), self.assertRaises(ValueError):
                check.percentile(bad)

    def test_zip_names(self):
        for raw, expected in (("93fa", "日"), ("d6d0", "中"), ("f040", "餈"), ("b1", "ｱ")):
            self.assertEqual(check.zip_name(bytes.fromhex(raw), False), expected)
        self.assertEqual(check.zip_name(bytes.fromhex("e6ad8c"), True), "歌")
        with self.assertRaises(UnicodeDecodeError):
            check.zip_name(bytes.fromhex("93fa"), True)


class Originals(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.library = root / "mods"
        self.source = root / "raw"
        self.pack = self.library / "Packs/demo/pack.json"
        self.pack.parent.mkdir(parents=True)
        self.skipped = {"logs/1", "photo_print/2", "osage_play_data/3", "test.DLL"}
        for name in self.skipped:
            path = self.source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"")
        self.files = {"config.toml": b"include=[]", "logs2/test.unknown": b"abc",
                      "rom/a.usm": b"src", "rom/b.mp4": b"bad"}
        self.entries = {}
        for name, content in self.files.items():
            path = self.source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
            self.entries[name] = dict(bytes=len(content), sha256=hashlib.sha256(content).hexdigest())
        for name in ("rom/a.usm", "rom/b.mp4"):
            info = self.entries[name]
            info.update(originalBytes=info["bytes"], originalSha256=info["sha256"])
        self.files["rom/a.usm"] = b"output"
        self.entries["rom/a.usm"].update(bytes=6, sha256=hashlib.sha256(b"output").hexdigest(), movie={})
        self.entries["rom/b.mp4"].update(movieError="不支持")
        self.store()

    def store(self):
        index = json.dumps(self.entries, sort_keys=True, separators=(",", ":")).encode()
        digest = hashlib.sha256(index).hexdigest()
        payload = self.library / "files" / digest
        payload.mkdir(parents=True, exist_ok=True)
        self.output = payload / "data"
        for name, content in self.files.items():
            path = self.output / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        (payload / "index.json").write_bytes(index + b"\n")
        self.pack.write_text(json.dumps(dict(input=digest, omitted=sorted(self.skipped), bytes=22)), "utf-8")

    def verify(self):
        return check.originals(self.library, self.source, "demo")

    def test_imported(self):
        self.assertEqual(self.verify(), (4, 2, self.skipped))
        (self.output / "test.DLL").write_bytes(b"")
        with self.assertRaises(ValueError):
            self.verify()

    def test_changed(self):
        (self.output / "logs2/test.unknown").write_bytes(b"abd")
        with self.assertRaisesRegex(ValueError, "摘要"):
            self.verify()
        self.store()
        (self.output.parent / "index.json").write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "索引"):
            self.verify()

    def test_movie(self):
        self.entries["rom/a.usm"]["originalSha256"] = "0" * 64
        self.store()
        with self.assertRaisesRegex(ValueError, "影片"):
            self.verify()
