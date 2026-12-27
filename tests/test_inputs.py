import hashlib
import io
import json
import shutil
import struct
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from pjd import config, inputs


def sample():
    header = struct.pack("<8sQQQ", b"DMROMFS1", 35, 49, 2)
    index = struct.pack("<QQIHBB", 1, 1, 0, 0, 0, 0) + struct.pack("<QQIHBB", 32, 3, 0, 1, 1, 0) + b"a"
    row = dict(bytes="84", sha256=hashlib.sha256(header + b"abc" + index).hexdigest(),
               index=hashlib.sha256(header + index).hexdigest())
    return header + b"abc" + index, row


class InputsTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.profile = root / "profiles/v42/example"
        self.paths = config.Paths(root, root, root / "游戏", root / "包", root / "old", {}, self.profile)
        self.profile.mkdir(parents=True)
        (self.profile / "game.tsv").write_text("build\tv42\t1.0.9\tmain=" + "01" * 16 + "\tsdk=" + "02" * 16 + "\n")
        self.updated = self.paths.game_root / "v42"
        self.exefs = self.updated / "ExeFS"
        self.exefs.mkdir(parents=True)
        for i, name in enumerate(("main", "sdk", "rtld"), 1):
            (self.exefs / name).write_bytes(b"NSO0" + bytes(60) + bytes([i]) * 16)
        (self.exefs / "main.npdm").touch()
        lock = dict(main=hashlib.sha256((self.exefs / "main").read_bytes()).hexdigest(), rtld="03" * 16)
        (self.profile / "content-lock.json").write_text(json.dumps(lock))
        self.data, row = sample()
        self.rows = [dict(row, name="romfs", title="BASE"), dict(row, name="7", title="TEST07")]
        self.dlc = self.paths.game_root / "DLC/TEST07/RomFS"
        for source in (self.updated / "RomFS", self.dlc):
            source.mkdir(parents=True)
            (source / "a").write_bytes(b"abc")
        self.old = self.paths.old_images
        (self.old / "aoc").mkdir(parents=True)
        self.target = self.paths.images / "romfs.img"
        self.stdout = io.StringIO()
        self.enterContext(redirect_stdout(self.stdout))

    def run_inputs(self, check=False):
        inputs.prepare(self.paths, self.rows, check=check)

    def test_incomplete_manifest_does_not_validate_a_subset(self):
        (self.profile / "images.tsv").write_text("name\ttitle\nromfs\tBASE\n")
        (self.profile / "content-lock.json").write_text('{"mounts":{"dlc/test07/romfs":{}}}')
        with self.assertRaisesRegex(ValueError, "images.tsv.*TEST07"):
            inputs.image_rows(self.profile)

    def test_rtld_id_and_main_digest_are_distinct(self):
        rtld = self.exefs / "rtld"
        original = rtld.read_bytes()
        rtld.write_bytes(original[:-1] + b"\x04")
        with self.assertRaisesRegex(ValueError, "rtld.*" + "03" * 15 + "04.*" + "03" * 16):
            self.run_inputs()
        rtld.write_bytes(original)
        main = self.exefs / "main"
        main.write_bytes(main.read_bytes() + b"\x00")
        with self.assertRaisesRegex(ValueError, "main.*SHA-256"):
            self.run_inputs()
        self.assertFalse(self.target.exists())

    def test_wrong_version_and_missing_files(self):
        for wrong in ("Base", "v41"):
            other = self.updated.rename(self.paths.game_root / wrong)
            with self.assertRaisesRegex(ValueError, "要 1.0.9"):
                self.run_inputs()
            other.rename(self.updated)
        (self.exefs / "main.npdm").unlink()
        with self.assertRaisesRegex(ValueError, "缺少.*main.npdm"):
            self.run_inputs()
        (self.exefs / "main.npdm").touch()
        self.dlc.rename(self.dlc.with_name("gone"))
        with self.assertRaisesRegex(ValueError, "缺少.*DLC 7.*TEST07"):
            self.run_inputs()

    def test_no_publishing_or_linking_until_old_set_verified(self):
        base = self.old / "romfs.img"
        bad = self.old / "aoc/7.img"
        base.write_bytes(self.data)
        bad.write_bytes(self.data[:33] + b"!" + self.data[34:])
        self.run_inputs()
        self.assertIn(str(bad), self.stdout.getvalue())
        self.assertFalse(base.samefile(self.target))
        self.assertFalse(bad.samefile(self.paths.images / "aoc/7.img"))
        self.assertEqual((self.paths.images / "aoc/7.img").read_bytes(), self.data)
        self.assertEqual(bad.read_bytes()[33], ord("!"))

    def test_links_unchanged_and_check_is_read_only(self):
        for path in (self.old / "romfs.img", self.old / "aoc/7.img"):
            path.write_bytes(self.data)
        with self.assertRaisesRegex(ValueError, "缺少.*img"):
            self.run_inputs(check=True)
        self.assertFalse(self.target.exists())
        self.run_inputs()
        self.assertTrue(self.target.samefile(self.old / "romfs.img"))
        self.assertTrue((self.paths.images / "aoc/7.img").samefile(self.old / "aoc/7.img"))
        self.run_inputs(check=True)
        self.run_inputs()
        self.assertEqual(self.target.stat().st_nlink, 2)

    def test_short_space_and_failed_publish(self):
        with patch("pjd.inputs.shutil.disk_usage", return_value=shutil.disk_usage(self.old)._replace(free=100)):
            with self.assertRaisesRegex(ValueError, "空间.*168.*100"):
                self.run_inputs()
        self.assertFalse(self.target.exists())
        with patch("pjd.romfs_image.copy_file", side_effect=InterruptedError):
            with self.assertRaises(InterruptedError):
                self.run_inputs()
        self.assertFalse(self.target.exists())
        (self.updated / "RomFS/a").write_bytes(b"abX")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            self.run_inputs()
        self.assertFalse(self.target.exists())
