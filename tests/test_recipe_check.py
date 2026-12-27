import hashlib
import struct
import unittest

from pjd.recipe_check import audit
from tests.test_hooks import sample_nso


def literal(block):
    return struct.pack("<BI", 1, len(block)) + block


def data(nso, records, output, fixups=b"", gates=b""):
    result = struct.pack("<8sI32s16s", b"NXRCP001", 1, hashlib.sha256(nso).digest(), nso[64:80])
    for blocks, payload in [(records, output), ([literal(fixups)] if fixups else [], fixups),
                            ([literal(gates)] if gates else [], gates)]:
        result += struct.pack("<II32s", len(payload), len(blocks), hashlib.sha256(payload).digest()) + b"".join(blocks)
    return result


class RecipeAuditTests(unittest.TestCase):
    def test_adjacent_literals_are_one_run(self):
        nso, other = sample_nso(), sample_nso()
        text = b"abcd1234wxyz"
        other[256 + 48:256 + 60] = text
        parts = [literal(text[:3]), literal(text[3:8]), literal(text[8:])]
        with self.assertRaisesRegex(ValueError, "连续.*3"):
            audit({"main": (nso, data(nso, parts, text))}, {"lib": other})

    def test_aligned_matches_and_fixed_exceptions(self):
        nso, other = sample_nso(), sample_nso()
        text = b"abcd1234"
        other[256 + 25:256 + 33] = text
        for pos in (40, 56):
            other[256 + pos:256 + pos + 8] = text
        for filler in (bytes(4), bytes.fromhex("1f2003d5")):
            payload = filler + text + filler + b"abcd" + filler + b"1234"
            other[256 + 80:256 + 80 + len(payload)] = payload
            result = audit({"main": (nso, data(nso, [literal(payload)], payload))}, {"lib": other})
            self.assertEqual(result, [("main", 4, "lib", pos) for pos in (40, 56, 84)])

    def test_far_observation_requires_the_actual_source(self):
        nso = sample_nso()
        nso[256 + 32:256 + 36] = nso[256 + 12:256 + 16]
        output = bytes(20) + nso[256 + 12:256 + 16]
        for gate in ("hook", "obs"):
            def make(address):
                return data(nso, [literal(bytes(20)), struct.pack("<BII", 2, 4, address)], output,
                            b"# PATCH_OFF\t-0x40\n# FILE_IMAGE_LEN\t0x10\n",
                            f"-0x40\t{gate}\t7\t0xc\n".encode())
            self.assertEqual(audit({"main": (nso, make(12))}), [])
            with self.assertRaisesRegex(ValueError, "观察点"):
                audit({"main": (nso, make(32))})

    def test_mask_decodes_operands_instead_of_guessing_registers(self):
        def check(word, mask):
            nso = sample_nso()
            struct.pack_into("<I", nso, 256 + 16, word)
            block = struct.pack("<BIII", 3, 4, 16, mask)
            return audit({"main": (nso, data(nso, [block], struct.pack("<I", word ^ mask)))})

        for word, mask in [(0xAA1203E1, 0x120000), (0xB4000012, 0x72), (0x90000012, 0x20000012),
                           (0x14000002, 0x100), (0x54000001, 0x40), (0x36000012, 0x32)]:
            with self.subTest(word=hex(word)):
                self.assertEqual(check(word, mask), [])
        # ADD 的立即数恰好为 18，不能当作 x18。TBZ 被测试的位、条件码、指令宽度也不能动。
        # MOVZ 和 ORR 都能被反汇编成 mov，但从前者换成后者已经改了操作码。
        for word, mask in [(0x91004800, 0x400), (0x36000012, 0x80000), (0x54000001, 1), (0xAA1203E1, 0x80000000),
                           (0xD2800032, 0xD2800032 ^ 0xB24003E0)]:
            with self.subTest(word=hex(word)), self.assertRaisesRegex(ValueError, "操作码"):
                check(word, mask)
