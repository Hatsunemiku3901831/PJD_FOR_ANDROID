"""只用自制 NSO，手写配方字节和预期，覆盖读写、真实改写器和独立检查。"""

import hashlib
import struct
import tempfile
import unittest
from pathlib import Path

import lz4.block

from pjd import recipe, recipe_build, recipe_check
from pjd.hooks import observations, write_hooks
from tests.test_hooks import BUILD, sample_nso


def digest(data):
    return hashlib.sha256(data).digest()


def literal(data):
    return struct.pack("<BI", 1, len(data)) + data


def copied(offset, length):
    return struct.pack("<BII", 2, length, offset)


def masked(offset, mask):
    return struct.pack("<BIII", 3, 4, offset, mask)


def fixture(module, records, expected):
    data = struct.pack("<8sI32s16s", b"NXRCP001", 1, digest(module), module[64:80])
    for blocks, result in [(records, expected), ([literal(b"test\n")], b"test\n"), ([], b"")]:
        data += struct.pack("<II32s", len(result), len(blocks), digest(result)) + b"".join(blocks)
    return data


def compressed(module):
    raw = bytearray(module[:256])
    raw[12] = 7
    for i in range(3):
        pos = 16 + 16 * i
        offset, _, size = struct.unpack_from("<III", module, pos)
        data = lz4.block.compress(bytes(module[offset:offset + size]), store_size=False)
        struct.pack_into("<I", raw, pos, len(raw))
        struct.pack_into("<I", raw, 96 + 4 * i, len(data))
        raw.extend(data)
    return raw


class Reader(unittest.TestCase):
    def setUp(self):
        self.nso = sample_nso()
        # mov x1, x18，换源寄存器为 x0。
        struct.pack_into("<I", self.nso, 256 + 16, 0xaa1203e1)
        self.blocks = [literal(b"ours"), copied(12, 4), masked(16, 0x120000)]
        self.result = b"ours" + struct.pack("<II", 0xaa0903e1, 0xaa0003e1)

    def test_both_segment_encodings(self):
        for nso in (self.nso, compressed(self.nso)):
            data = fixture(nso, self.blocks, self.result)
            self.assertEqual(recipe.apply(nso, data), (self.result, b"test\n", b""))

    def test_bad_records_fail_before_writing(self):
        valid = fixture(self.nso, self.blocks, self.result)
        for bad, message in [
            (valid[:-1], "截断"), (valid + b"x", "多余"),
            (valid[:8] + struct.pack("<I", 4) + valid[12:], "版本"),
            (valid[:12] + bytes(32) + valid[44:], "输入.*SHA-256"),
            (valid[:44] + bytes(16) + valid[60:], "build ID"),
            (fixture(self.nso, [copied(415, 4)], b"test"), "越界"),
            (fixture(self.nso, [masked(16, 0x80000000)], bytes(4)), "操作码"),
            (fixture(self.nso, [literal(b"abcd")], b"abce"), "输出.*SHA-256"),
            (fixture(self.nso, [literal(b"abcd")], b"abc"), "输出.*越界"),
            (fixture(self.nso, [b"\x04" + bytes(4)], b"test"), "种类"),
        ]:
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                recipe.apply(self.nso, bad)

    def test_literal_matches_another_module(self):
        foreign = sample_nso()
        words = b"abcd1234----"
        foreign[256 + 80:256 + 92] = words
        for length in (8, 12):
            part = words[:length]
            data = fixture(self.nso, [literal(part)], part)
            if length == 12:
                with self.assertRaisesRegex(ValueError, "连续.*3"):
                    recipe_check.audit({"main": (self.nso, data)}, {"lib": foreign})
            else:
                pairs = recipe_check.audit({"main": (self.nso, data)}, {"lib": foreign})
                self.assertEqual(pairs, [("main", 0, "lib", 80)])

    def test_same_position(self):
        first = self.nso[256:260]
        data = fixture(self.nso, [literal(first)], first)
        with self.assertRaisesRegex(ValueError, "同位置"):
            recipe_check.audit({"main": (self.nso, data)})


class Provenance(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.path = self.root / "main"
        self.nso = sample_nso()
        struct.pack_into("<I", self.nso, 256 + 20, 0xaa1203e1)
        self.path.write_bytes(self.nso)

    def test_real_rewriter_and_observation_mislabeled_as_literal(self):
        table = self.root / "hooks.tsv"
        table.write_text("observe\tfixture\t12\t274\tAA0903E1\t自制观察点\n", encoding="utf8")
        hooks = self.root / "hooks.json"
        write_hooks(hooks, BUILD, observations(table, {"fixture"}))
        data = recipe_build.rewrite(self.path, self.root / "a", hooks=hooks)
        again = recipe_build.rewrite(self.path, self.root / "b", hooks=hooks)
        self.assertEqual(data, again)
        patched, _, gates = recipe.apply(self.nso, data)
        ret = int(next(line for line in gates.splitlines() if b"\thook\t" in line).split(b"\t")[0], 16)
        self.assertEqual(patched[ret + 4:ret + 8], self.nso[268:272])
        recipe_check.audit({"main": (self.nso, data)})
        # 把搬到 ret+4 的原字换成同长度的数据记录，输出摘要不变。
        correct = copied(12, 4)
        self.assertIn(correct, data)
        fake = data.replace(correct, literal(self.nso[268:272]), 1)
        self.assertEqual(recipe.apply(self.nso, data), recipe.apply(self.nso, fake))
        with self.assertRaisesRegex(ValueError, "观察点"):
            recipe_check.audit({"main": (self.nso, fake)})

    def test_external_patch_has_explicit_source(self):
        extra = self.root / "fixture.py"
        cuts = f'CUTS = {{"{BUILD}": [(16, "1f2003d5", "000080d2", "sample-feature")]}}\n'
        extra.write_text(cuts, encoding="utf8")
        with self.assertRaisesRegex(ValueError, "sample-feature.*0x10.*来源"):
            recipe_build.rewrite(self.path, self.root / "bad", patches=[extra])
        extra.write_text(cuts + f'RECIPE_SOURCES = {{"{BUILD}": {{16: [(4, None)]}}}}\n', encoding="utf8")
        data = recipe_build.rewrite(self.path, self.root / "ok", patches=[extra])
        output, _, _ = recipe.apply(self.nso, data)
        self.assertEqual(output[16:20], b"\0\0\x80\xd2")
        self.assertEqual(output, (self.root / "ok/main.patched.bin").read_bytes())
        recipe_check.audit({"main": (self.nso, data)})
