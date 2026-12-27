import struct
import tempfile
import unittest
from pathlib import Path

from pjd.elf import check_elf

NDK = "27.2.12479018"


def library(*, release=b"r27c", build=b"12479018", owner=b"Android", align=0x4000, memsize=0x3E00,
            relro=True, machine=183):
    # 先放别的 note，保证读的是 Android 的描述。RELRO 的文件长度和内存长度不同。
    notes = struct.pack("<III4sI", 4, 4, 3, b"GNU", 42)
    notes += struct.pack("<III8sI64s64s", 8, 132, 1, owner, 31, release, build)
    segments = [
        struct.pack("<II6Q", 1, 4, 0, 0, 0, 512, 512, 0x4000),
        struct.pack("<II6Q", 1, 6, 0x200, 0x4200, 0, 64, 0x3E00, align),
        struct.pack("<II6Q", 4, 4, 320, 320, 0, len(notes), len(notes), 4),
    ]
    if relro:
        segments.append(struct.pack("<II6Q", 0x6474E552, 4, 0x200, 0x4200, 0, 64, memsize, 1))
    header = struct.pack("<16sHHI3QI6H", b"\x7fELF\x02\x01\x01", 3, machine, 1, 0, 64, 0, 0,
                         64, 56, len(segments), 64, 0, 0)
    return ((header + b"".join(segments)).ljust(320, b"\0") + notes).ljust(576, b"\0")


class ElfTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name, "检查 动态库.so")

    def test_versions(self):
        self.path.write_bytes(library())
        check_elf(self.path, NDK)
        self.path.write_bytes(library(release=b"r30", build=b"12345678"))
        check_elf(self.path, "30.0.12345678")
        with self.assertRaisesRegex(ValueError, r"r27c.*12479018.*r30.*12345678"):
            check_elf(self.path, NDK)

    def test_release_and_build_both_matter(self):
        for change in (dict(release=b"r27b"), dict(build=b"12479019")):
            self.path.write_bytes(library(**change))
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, r"\.note.android.ident"):
                check_elf(self.path, NDK)

    def test_absent_android_note(self):
        self.path.write_bytes(library(owner=b"Other"))
        check_elf(self.path, None)
        with self.assertRaisesRegex(ValueError, r"\.note.android.ident"):
            check_elf(self.path, NDK)

    def test_each_segment(self):
        for change, reason in [(dict(align=0x1000), "LOAD.*0x1000"), (dict(memsize=0xE00), "GNU_RELRO.*0x5000"),
                               (dict(relro=False), "GNU_RELRO")]:
            self.path.write_bytes(library(**change))
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "检查 动态库.so.*" + reason):
                check_elf(self.path, None)

    def test_not_an_arm64_library(self):
        for data in (b"", library(machine=62), library()[:100]):
            self.path.write_bytes(data)
            with self.assertRaisesRegex(ValueError, "检查 动态库.so"):
                check_elf(self.path, NDK)
