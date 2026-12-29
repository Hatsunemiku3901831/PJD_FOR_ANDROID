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
            put("gone-bom", b"\xef\xbb\xbfmaster_key_00 = " + b"c"*32)
            git("add", "-f", ".")
            git("commit", "-m", "first")
            git("rm", "gone", "old", "gone-bom")
            git("mv", "renamed.NCA", "now")
            git("commit", "-m", "second")
            put("staged", b"DMROMFS1")
            git("add", "staged")
            put("staged", b"clean")
            samples = {
                "p": b"master_key_00 = " + b"a"*32, "q": b"header_key = " + b"b"*64,
                "bom": b"\xef\xbb\xbfmaster_key_00 = " + b"c"*32,
                "widekey": ("master_key_00 = " + "d"*64).encode("utf-16"),
                "wide": ("D:" + "/"+ "Users/fixture/x").encode("utf-16"),
                "binary": bytes(16) + b"D:" + b"/" + b"Users/fixture/x",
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
            expected = {
                "密钥赋值": ("p", "q", "bom", "widekey"),
                "本机路径或用户名": ("where", "who", "wide", "binary"),
                "私钥或证书": ("cert", "private"),
                "私钥、证书或密钥库": ("store",),
                "游戏格式头": ("tests/fake", "nca", *(f"format-{i}" for i in range(10))),
                "原字节超过 16": ("profiles/v1/game/hooks.tsv",),
                "内部文档链接": ("doc.md",),
            }
            for reason, names in expected.items():
                for name in names:
                    self.assertIn(f"当前 {name} {reason}", errors)
            for name in ("gone", "staged"):
                self.assertRegex(report, rf"历史或暂存 {name} [0-9a-f]{{12}} 游戏格式头")
            for name in ("x.jks", "x.keys", "x.sqlite3", "PLAN.md", "renamed.NCA"):
                self.assertIn(f"受限路径 {name}", errors)
            self.assertIn("native/third_party/new/code.c 缺登记、缺许可索引", errors)
            self.assertRegex(report, r"历史或暂存 gone-bom [0-9a-f]{12} 密钥赋值")
            self.assertNotIn(" old ", report)
            self.assertNotIn("a"*32, report)
            self.assertNotIn("c"*32, report)
            self.assertEqual(count, 1)

    def test_binary_paths(self):
        samples = {}
        for i, folder in enumerate(("x", "xx", "项目")):
            path = "D:" + "\\" + folder + "\\review-user\\build.pdb"
            for encoding in ("utf8", "gbk", "utf-16-le", "utf-16-be"):
                name = f"path-{i}-{encoding}"
                samples[name] = bytes(32) + path.encode(encoding)
                if encoding.startswith("utf-16"):
                    for offset in (0, 1):
                        samples[f"{name}-{offset}"] = bytes(offset) + ("abc\0" + path).encode(encoding)
                    samples["late-" + encoding] = b"z"*8193 + bytes(2) + path.encode(encoding)
                    samples["account-" + encoding] = bytes(3) + "owner=review-user".encode(encoding)
        for prefix in ("home/项目", "Users/x", "mnt/c/x"):
            samples[prefix.split("/")[0]] = b"\0/" + prefix.encode() + b"/review-user/file"
        clean = {"url": b"\0https://example.invalid/file", "random": bytes(range(256))}
        hits = self.scan_fixtures(samples | clean)
        for name in samples:
            with self.subTest(name=name):
                self.assertIn(f"当前 {name} 本机路径或用户名", hits)
        for name in clean:
            self.assertNotIn(f"当前 {name} 本机路径或用户名", hits)

    def test_web_and_local_paths(self):
        base = "https://example.invalid/"
        prefixes = (base, "HTTPS://example.invalid:443/", base + "next/" + base)
        tails = ("users/x/profile", "home/x/a", "mnt/c/x/a")
        clean = {"random": bytes(range(256))}
        local = {}
        unix = "/" + "Users" + "/review-user/file"
        drive = "D:" + "\\x\\review-user\\build.pdb"
        for prefix in prefixes:
            for tail in tails:
                url = prefix + tail
                clean[f"text-{len(clean)}"] = url.encode()
                for encoding in ("utf8", "gbk", "utf-16-le", "utf-16-be"):
                    for offset in (1, 2):
                        clean[f"url-{len(clean)}"] = bytes(offset) + url.encode(encoding)
                    for sep in ("\0", " ", ","):
                        for path in (unix, drive):
                            local[f"both-{len(local)}"] = b"\0" + (url + sep + path).encode(encoding)
                    local[f"user-{len(local)}"] = b"\0" + (url + "\0owner=review-user").encode(encoding)
        local["query"] = (base + "a?p=" + unix).encode()
        local["drive"] = (base + drive).encode()
        local["file"] = ("file://" + unix).encode()
        sample = (base + tails[0] + "\nmaster_key_00 = " + "a"*32).encode()
        errors = self.scan_fixtures(clean | local | {"secret": sample})
        for name in clean:
            with self.subTest(clean=name):
                self.assertNotIn(f"当前 {name} 本机路径或用户名", errors)
        for name in local:
            with self.subTest(local=name):
                self.assertIn(f"当前 {name} 本机路径或用户名", errors)
        self.assertIn("当前 secret 密钥赋值", errors)

    def test_table_errors(self):
        for kind in ("utf16", "key", "header"):
            with self.subTest(kind=kind):
                name = "profiles/v1/" + kind + "/hooks.tsv"
                data, reason = {
                    "utf16": ("cut\tp\t0x100\t00000000\t00000000\tnote".encode("utf16"), "无法核对原字节"),
                    "key": (b"master_key_00 = " + b"f"*32, "密钥赋值"),
                    "header": (b"NSO0", "游戏格式头"),
                }[kind]
                hits = self.scan_fixtures({name: data, "z": b"FArc"})
                self.assertIn(f"当前 {name} {reason}", hits)
                self.assertIn("当前 z 游戏格式头", hits)

    def scan_fixtures(self, samples):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / ".gitignore").write_bytes(b"")
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            subprocess.run(["git", "-c", "user.name=fixture", "-c", "user.email=f@example.invalid",
                            "-c", "commit.gpgsign=false", "commit", "--allow-empty", "-q", "-m", "start"],
                           cwd=root, check=True)
            for name, data in samples.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            return check.scan(root, "review-user")[0]

    def test_nested_notice(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            component = "native/runtime/nxnative/dm/third_party/flip"
            nested = component + "/tool/stb_image.h"
            files = {"THIRD-PARTY.md", "LICENSE", component + "/FLIP.h", nested}
            (root / "LICENSE").write_text("sample")
            table = "## 发布许可索引\n| `" + component + "` | FLIP | [许可](LICENSE) |\n"
            page = root / "THIRD-PARTY.md"
            page.write_text(table, encoding="utf8")
            self.assertIn(nested + " 缺登记", list(check.licenses(files, root)))
            page.write_text(table + "| `" + nested + "` | stb | [许可](LICENSE) |\n", encoding="utf8")
            self.assertNotIn(nested + " 缺登记", list(check.licenses(files, root)))

    def test_limits(self):
        for width in (16, 17):
            data = b"observe\tt\t0x100\t212\t" + b"ab"*width + b"\tnote\n"
            count, bad = check.originals("hooks-android.tsv", data)
            self.assertEqual((count, bool(bad)), (1, width > 16))
        self.assertEqual(check.originals("patches.py", b"CUTS={x:[(1, words(1,2,3,4,5),0)]}"), (1, True))
        self.assertEqual(check.content("source.py", b'head = b"NSO0"'), ("", 0))
        for sample in ("30820100308200a0a003020102", "30820100020103308200a0"):
            self.assertEqual(check.content("der", bytes.fromhex(sample)), ("私钥、证书或密钥库", 0))
