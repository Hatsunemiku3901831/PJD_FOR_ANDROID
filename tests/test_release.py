"""在独立小仓库证明发布门能识别现存、删掉和改名的内容。"""
import subprocess
import tempfile
import unittest
from pathlib import Path

from tools import check_release as check


class Release(unittest.TestCase):
    def test_repository(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            def git(*args):
                subprocess.run(["git", "-c", "user.name=fixture", "-c", "user.email=f@example.invalid",
                                "-c", "commit.gpgsign=false", *args], cwd=root, check=True, capture_output=True)

            def put(name, data):
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)

            git("init")
            put(".gitignore", b"*.nca\n*.jks\n*.keys\n*.sqlite*\n")
            put("THIRD-PARTY.md", b"")
            put("gone", b"NSO0")
            put("renamed.NCA", b"same")
            put("old", b"D:" + b"/" + b"Users/fixture/x")
            git("add", "-f", ".")
            git("commit", "-m", "first")
            git("rm", "gone", "old")
            git("mv", "renamed.NCA", "now")
            git("commit", "-m", "second")
            put("staged", b"DMROMFS1")
            git("add", "staged")
            put("staged", b"clean")
            samples = {
                "p": b"master_key_00 = " + b"a"*32, "q": b"header_key = " + b"b"*64,
                "cert": b"-----" + b"BEGIN CERTIFICATE-----", "private": b"-----" + b"BEGIN RSA PRIVATE KEY-----",
                "store": bytes.fromhex("feedfeed"), "nca": bytes(512)+b"NCA3",
                "where": b"D:" + b"/" + b"Users/fixture/x", "who": b"author=fixture-test",
                "profiles/v1/game/hooks.tsv": b"cut\tx\t0x1\t"+b"cc"*17+b"\t00\tx\n",
                "doc.md": b"[x](../local/notes.md)", "PLAN.md": b"plan",
                "tests/fake": b"FArC", "native/third_party/new/code.c": b"/* file */",
                "x.jks": b"test", "x.keys": b"test", "x.sqlite3": b"test",
            }
            for i, magic in enumerate((b"NSO0", b"NCA3", b"PFS0", b"HFS0", b"DMROMFS1", b"DMSV",
                                       b"CRID", b"FArC", b"FArc", b"FARC")):
                samples[f"format-{i}"] = magic
            for name, data in samples.items():
                put(name, data)
            git("add", "-f", "x.jks", "x.keys", "x.sqlite3")
            errors, count, _ = check.scan(root, "fixture-test")
            report = "\n".join(errors)
            for path in [*samples, "gone", "renamed.NCA", "staged"]:
                self.assertIn(path, report)
            self.assertIn("缺许可", report)
            self.assertIn("缺登记", report)
            self.assertNotIn(" old ", report)
            self.assertNotIn("a"*32, report)
            self.assertEqual(count, 1)

    def test_limits(self):
        for width in (16, 17):
            data = b"observe\tt\t0x100\t212\t" + b"ab"*width + b"\tnote\n"
            count, bad = check.originals("hooks-android.tsv", data)
            self.assertEqual((count, bool(bad)), (1, width > 16))
        self.assertEqual(check.originals("patches.py", b"CUTS={x:[(1, words(1,2,3,4,5),0)]}"), (1, True))
        self.assertFalse(check.content("source.py", b'head = b"NSO0"'))
        self.assertTrue(check.content("der", bytes.fromhex("30820100308200a0a003020102")))
        self.assertTrue(check.content("p12", bytes.fromhex("30820100020103308200a0")))
