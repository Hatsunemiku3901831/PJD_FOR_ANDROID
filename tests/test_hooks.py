import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from pjd.config import ROOT
from pjd.hooks import observations, write_hooks
from pjd.runtime import DM

TOOLS = DM / "tools"
BUILD = "0123456789abcdef" * 2


def sample_nso():
    """自制的短函数，含普通系统调用和函数中间仍在用 x9 的位置。"""
    image = bytearray(0x2A0)
    image[:4] = b"NSO0"
    image[64:80] = bytes.fromhex(BUILD)
    for i, (offset, size) in enumerate([(0, 256), (256, 128), (384, 32)]):
        struct.pack_into("<III", image, 16 + 16 * i, 256 + offset, offset, size)
        struct.pack_into("<I", image, 96 + 4 * i, size)
    struct.pack_into("<IIII", image, 256, 0x14000002, 256, 0xD4000021, 0xAA0903E1)
    for pos in range(16, 252, 4):
        struct.pack_into("<I", image, 256 + pos, 0xD503201F)
    struct.pack_into("<I", image, 256 + 252, 0xD65F03C0)
    struct.pack_into("<4s12xII", image, 512, b"MOD0", 32, 44)
    struct.pack_into("<4BII", image, 544, 1, 3, 3, 3, 0, 0)
    return image


class HookTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.src = self.root / "sample"
        self.src.write_bytes(sample_nso())
        self.table = self.root / "hooks.tsv"
        self.registrations = self.root / "已选 hooks.json"

    def select(self, text, build=BUILD):
        self.table.write_text("# 自制\n" + text, encoding="utf-8")
        write_hooks(self.registrations, build, observations(self.table, {"sample"}))

    def rewrite(self, out="out", tools=TOOLS, *, hooks=True, extra=None, fails=False):
        env = dict(os.environ, PYTHONUTF8="1", DM_TARGET="android")
        env["EXT_HOOKS"] = str(self.registrations) if hooks else ""
        env["DM_PATCHES_EXTRA"] = str(extra) if extra else ""
        result = subprocess.run([sys.executable, "-B", tools / "patch_nso.py", self.src, self.root / out, "main"],
                                env=env, encoding="utf-8", stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=15)
        self.assertEqual(bool(result.returncode), fails, result.stdout)
        return result.stdout

    def test_no_hooks_matches_upstream_snapshot(self):
        snapshot = json.loads((ROOT / "upstream.json").read_text("utf-8"))["nx2android"]["snapshot"]
        upstream = self.root / "upstream"
        upstream.mkdir()
        for filename in ("patch_nso.py", "sdk_patches.py", "nso_asm.py", "nso_code.py"):
            path = (TOOLS / filename).relative_to(ROOT).as_posix()
            data = subprocess.check_output(["git", "show", f"{snapshot}:{path}"], cwd=ROOT)
            (upstream / filename).write_bytes(data)
        self.rewrite("baseline", upstream, hooks=False)
        self.rewrite(hooks=False)
        names = {"main." + ext for ext in ("patched.bin", "gates.tsv", "fixups.tsv", "sites.tsv", "cuts.tsv", "obs.tsv")}
        for name in names:
            self.assertEqual((self.root / "baseline" / name).read_bytes(), (self.root / "out" / name).read_bytes(), name)
        # 这张表记录源码本身的摘要。插过行的改写器必然不同。
        def sources(folder):
            return [line for line in (self.root / folder / "build_src.sha256").read_text().splitlines()
                    if not line.endswith("  patch_nso.py")]
        self.assertEqual(sources("baseline"), sources("out"))

    def test_selected_hooks_are_distinct_from_builtin_gates(self):
        events = [0, 255, 65280, 65535, 274, 3858, 4114]
        table = ("observe\tother\t0x40\t22\tAAAAAAAA\t停用\n"
                 "data\tsample\t0x48\t\t\t数据\ncut\tsample\t0x50\t01000000\t02000000\t改写\n")
        for i, event in enumerate(events):
            word = "AA0903E1" if i == 0 else "D503201F"
            table += f"observe\tsample\t{12 + 4 * i}\t{event}\t{word}\t事件\n"
        self.select(table)
        self.rewrite()
        folder = self.root / "out"
        gates = [line.split("\t") for line in (folder / "main.gates.tsv").read_text().splitlines()]
        self.assertEqual([row[1:] for row in gates],
                         [["svc", "1", "0x8"]] + [["hook", str(arg), hex(12 + 4 * i)] for i, arg in enumerate(events)])
        patched = (folder / "main.patched.bin").read_bytes()
        for ret, _, _, offset in gates[1:]:
            # 返回先恢复 x29、x30，再执行被挪开的原指令，最后回到原地址下一条。
            at = int(ret, 16)
            resume = int(offset, 16) + 4
            original = 0xAA0903E1 if offset == "0xc" else 0xD503201F
            branch = 0x14000000 | (((resume - at - 8) // 4) & 0x3FFFFFF)
            self.assertEqual(struct.unpack_from("<III", patched, at), (0xA8C17BFD, original, branch))

    def test_table_errors_locate_the_row(self):
        for row in ("typo\tother\t0x20\t1\tAAAAAAAA\t未知种类", "observe\tsample\t0x20",
                    "observe\tsample\t0x20\t1\tFFFF\t原指令不全", "observe\tsample\t??\t1\tAAAAAAAA\t地址",
                    "observe\tsample\t0x20\tNaN\tAAAAAAAA\t编号"):
            with self.subTest(row=row), self.assertRaisesRegex(ValueError, r"hooks\.tsv:2"):
                self.select(row)
        with self.assertRaisesRegex(ValueError, r"hooks\.tsv:3.*hooks\.tsv:2"):
            self.select("observe\tsample\t0x20\t1\tAAAAAAAA\t一\nobserve\tsample\t32\t2\tAAAAAAAA\t二")

    def test_builtin_obs_and_hook_can_share_a_number(self):
        # 在临时运行层放一个上游 OBS 夹具，插在 bl 后。新门 19 使用另一个地址。
        tools = self.root / "dm/tools"
        tools.mkdir(parents=True)
        for file in TOOLS.glob("*.py"):
            shutil.copyfile(file, tools / file.name)
        builtin = self.root / "dm/games/sample/patches.py"
        builtin.parent.mkdir(parents=True)
        builtin.write_text(f"OBS = {{'{BUILD}': [(24, 19, 'd503201f', 'obs')]}}\n")
        image = sample_nso()
        struct.pack_into("<I", image, 256 + 20, 0x94000001)
        self.src.write_bytes(image)
        self.select("observe\tsample\t12\t19\tAA0903E1\t新门")
        self.rewrite(tools=tools)
        gates = (self.root / "out/main.gates.tsv").read_text().splitlines()
        self.assertEqual([line.split("\t")[1:] for line in gates],
                         [["svc", "1", "0x8"], ["obs", "19", "0x18"], ["hook", "19", "0xc"]])
        self.select("observe\tsample\t24\t19\tD503201F\t冲突")
        self.assertIn("hooks.tsv:2", self.rewrite(tools=tools, fails=True))

    def test_bad_site_keeps_last_output(self):
        self.rewrite(hooks=False)
        output = self.root / "out/main.patched.bin"
        saved = output.read_bytes()
        for pos, event, word, reason in [(16, 65536, "D503201F", "65536"), (12, -1, "AA0903E1", "-1"),
                                         (12, 1, "D503201F", "aa0903e1"), (8, 1, "D4000021", "0x8"),
                                         (256, 1, "AAAAAAAA", "0x100"), (252, 1, "D65F03C0", "0xfc")]:
            with self.subTest(pos=pos, number=event):
                self.select(f"observe\tsample\t{pos}\t{event}\t{word}\t测试")
                error = self.rewrite(fails=True)
                self.assertIn("hooks.tsv:2", error)
                self.assertIn(reason, error)
                self.assertEqual(output.read_bytes(), saved)

    def test_wrong_build_and_external_cuts(self):
        row = "observe\tsample\t16\t1\tD503201F\t测试"
        self.select(row, "0" * 32)
        self.assertIn(BUILD, self.rewrite(fails=True))
        self.select(row)
        extra = self.root / "patches.py"
        extra.write_text(f"OBS = {{'{BUILD}': [(0, 1, '12345678', 'test')]}}\n")
        self.assertIn("DM_PATCHES_EXTRA files hold CUTS only", self.rewrite(extra=extra, fails=True))
        extra.write_text(f"CUTS = {{'{BUILD}': [(12, 'e10309aa1f2003d5', '1f2003d51f2003d5', 'test')]}}\n")
        self.assertIn("hooks.tsv:2", self.rewrite(extra=extra, fails=True))
