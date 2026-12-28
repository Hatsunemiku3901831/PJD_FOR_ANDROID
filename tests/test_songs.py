"""用文档固定向量和自制容器页校准独立判据。"""

import struct
import tempfile
import unittest
from pathlib import Path

from pjd import song_model as model

A = [0x14050921, 1, 0, 25, 67, 1, 68, 1, 58, 1200, 6, 1, 120001, 86000, 0, 220000, 500, 0, 1, 100000, 32, 0]


def chart(words):
    return struct.pack(f"<{len(words)}i", *words)


def page(flags, samples, payload, serial=1):
    data = bytearray(struct.pack("<4sBBqIIIBB", b"OggS", 0, flags, samples, serial, flags >> 2, 0, 1, len(payload)))
    data.extend(payload)
    crc = 0
    for byte in data:
        crc ^= byte << 24
        for _ in range(8):
            crc = ((crc << 1) ^ (0x04c11db7 if crc >> 31 else 0)) & 0xffffffff
    struct.pack_into("<I", data, 22, crc)
    return bytes(data)


class SongModelTests(unittest.TestCase):
    def test_vectors(self):
        a = model.inspect_chart(chart(A))
        b = model.inspect_chart(chart(A[:12] + [120002] + A[13:]))
        self.assertEqual(a, "40c2f7a4b719db2994652f24bedfd61c36e15082fee97d5c16e826bcccb86997")
        self.assertEqual(b, "2e844f6a1a0c6278068a7a00d57228cb22163cf6b5cafd7790d189ecfef93e3c")
        self.assertEqual(model.revision([("easy", 0, a)]),
                         "e9f272ab37845220ee974babaa9e85006b429b8e1af51acafc7136782e2fa818")
        self.assertEqual(model.revision([("normal", 0, a), ("easy", 0, a)]),
                         "48e533d5e9c500977afda09901666fd9020469458d091044015e000000df4c6a")

    def test_time_segments(self):
        prefix = A[:10] + [1, 120, 1, 80, 1, 110]
        for allowed in ([], [14, 1]):
            model.inspect_chart(chart(prefix + allowed + [1, 120] + A[10:]))
        for rejected in ([24, 2, -1], [65, 1], A[10:18]):
            with self.assertRaisesRegex(ValueError, "T07"):
                model.inspect_chart(chart(prefix + rejected + [1, 120] + A[10:]))
        with self.assertRaisesRegex(ValueError, "T06"):
            model.inspect_chart(chart(A[:1] + [1, -1] + A[1:]))

    def test_ordinary(self):
        with tempfile.TemporaryDirectory() as root:
            a = Path(root) / "borrowed.dsc"
            a.write_bytes(chart(A))
            fields = {"difficulty.extreme.length": "2", "difficulty.extreme.1.script_file_name": "ROM/Script/test.dsc",
                      "difficulty.extreme.1.edition": "1", "difficulty.easy.length": "1",
                      "difficulty.easy.0.script_file_name": "rom/script/test.dsc", "difficulty.easy.0.edition": "0"}
            rows, lost, supplied = model.select(fields, {"rom/script/test.dsc": a})
            self.assertEqual([(d, i) for d, i, _ in rows], [("easy", 0), ("extreme", 1)])
            self.assertTrue(supplied)
            self.assertEqual(lost, {})

    def test_crc(self):
        head = page(2, 0, b"\x01vorbis" + bytes(4) + b"\x02" + struct.pack("<I", 48000) + bytes(14))
        tail = page(4, 48000, bytes(12))
        self.assertTrue(model.vorbis(head + tail))
        for data in (head, head + tail[:-1], head + tail[:-1] + b"\x01", head + tail + bytes(256),
                     head + page(4, 48000, bytes(12), 2), head + page(4, 0, bytes(12))):
            self.assertFalse(model.vorbis(data))
