import hashlib
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pjd import inputs, romfs_image


class RomfsImageTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.src = Path(work.name) / "RomFS"
        self.src.mkdir()
        self.dst = Path(work.name) / "romfs.img"

    def test_byte_order_and_breadth_first_layout(self):
        (self.src / "音").write_bytes(b"\x00\xff")
        (self.src / "a").mkdir()
        (self.src / "a/k").write_bytes(b"A")
        (self.src / "Z/d").mkdir(parents=True)
        (self.src / "Z/z").touch()
        (self.src / "Z/d/X").write_bytes(b"B")
        (self.src / "Z/.listing").write_bytes(b"ignored")

        self.assertEqual(romfs_image.pack(self.src, self.dst), 8)
        # 期望字节手写，避免读写一起错时漏报。
        entries = [
            (1, 3, 0, 0, 0, 0),
            (4, 2, 0, 1, 0, 0),
            (6, 1, 1, 1, 0, 0),
            (32, 2, 2, 3, 1, 0),
            (7, 1, 5, 1, 0, 0),
            (34, 0, 6, 1, 1, 0),
            (34, 1, 7, 1, 1, 0),
            (35, 1, 8, 1, 1, 0),
        ]
        head = struct.pack("<8sQQQ", b"DMROMFS1", 36, 201, 8)
        index = b"".join(struct.pack("<QQIHBB", *row) for row in entries) + "Za音dzkX".encode()
        self.assertEqual(self.dst.read_bytes(), head + b"\x00\xffAB" + index)
        self.assertEqual(romfs_image.read_index(self.dst)["Z/d/X"], (False, 35, 1))

    def test_empty_romfs(self):
        self.assertEqual(romfs_image.pack(self.src, self.dst), 1)
        self.assertEqual(self.dst.stat().st_size, 56)
        self.assertEqual(romfs_image.read_index(self.dst), {})

    def test_offsets_over_four_gib(self):
        size = (1 << 32) + 7
        entries = [[b"", "", True, 1, 2], [b"a", "", False, 32, size], [b"b", "", False, 32 + size, 1]]
        head, index = romfs_image.layout(entries, 33 + size)
        self.assertEqual(struct.unpack_from("<Q", head, 8)[0], 33 + size)
        self.assertEqual(struct.unpack_from("<Q", index, 32)[0], size)
        self.assertEqual(struct.unpack_from("<Q", index, 48)[0], 32 + size)

    def test_copy_failure_keeps_last_image(self):
        source = self.src / "file"
        source.write_bytes(b"old")
        romfs_image.pack(self.src, self.dst)
        original = self.dst.read_bytes()
        source.write_bytes(b"changed")
        with patch.object(romfs_image, "copy_file", side_effect=OSError("read failed")):
            with self.assertRaisesRegex(OSError, "read failed"):
                romfs_image.pack(self.src, self.dst)
        self.assertEqual(self.dst.read_bytes(), original)
        self.assertFalse(self.dst.with_suffix(".img.part").exists())

    def test_verify_image_checks_size_content_and_index_separately(self):
        (self.src / "file").write_bytes(b"abc")
        romfs_image.pack(self.src, self.dst)
        image = self.dst.read_bytes()
        row = {
            "bytes": str(len(image)),
            "sha256": hashlib.sha256(image).hexdigest(),
            "index": hashlib.sha256(image[:32] + image[35:]).hexdigest(),
        }
        self.assertIsNone(inputs.verify_image(self.dst, row))
        for key, value in (("bytes", str(len(image) - 1)), ("sha256", "0" * 64), ("index", "0" * 64)):
            with self.subTest(key=key):
                with self.assertRaises(ValueError) as error:
                    inputs.verify_image(self.dst, {**row, key: value})
                self.assertIn(str(self.dst), str(error.exception))
        self.assertEqual(self.dst.read_bytes(), image)

    def test_utf8_order_empty_files_and_repeat(self):
        folder = self.src / "空 間/层/さらに/深/い"
        folder.mkdir(parents=True)
        (folder / "歌词.txt").write_text("自制样本", "utf-8")
        (folder / "空").touch()
        (self.src / "目录").mkdir()
        romfs_image.pack(self.src, self.dst)
        first = self.dst.read_bytes()
        romfs_image.pack(self.src, self.dst)
        self.assertEqual(first, self.dst.read_bytes())
        for name, (directory, start, size) in romfs_image.read_index(self.dst).items():
            path = self.src / name
            self.assertEqual(directory, path.is_dir())
            if not directory:
                self.assertEqual(first[start:start + size], path.read_bytes())

    def test_truncated_header_out_of_bounds_and_corrupt_index(self):
        (self.src / "a").write_bytes(b"x")
        romfs_image.pack(self.src, self.dst)
        data = self.dst.read_bytes()
        for pos, bad, reason in ((0, b"!", "魔数"), (8, struct.pack("<Q", 1000), "索引"),
                                 (33, struct.pack("<Q", 9), "子项"), (57, struct.pack("<Q", 80), "数据"),
                                 (73, struct.pack("<I", 1000), "名字"), (81, b"/", "名字"),
                                 (0, None, "截断"), (1, None, "索引")):
            with self.subTest(pos=pos, reason=reason):
                self.dst.write_bytes(data[:pos] + bad + data[pos + len(bad):] if bad else data[:10 if pos == 0 else -1])
                with self.assertRaisesRegex(ValueError, f"romfs.img.*{reason}"):
                    romfs_image.read_index(self.dst)
