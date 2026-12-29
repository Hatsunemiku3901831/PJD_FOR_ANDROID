import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pjd import ctest, romfs_image


class RomfsCTest(unittest.TestCase):
    def test_files_for_native_program(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder)
            ctest.romfs_fixtures(out)
            self.assertEqual(sorted(path.name for path in out.iterdir()), sorted(ctest.FIXTURES))
            image = out / "fixture.img"
            index = romfs_image.read_index(image)
            self.assertEqual(index["data/block"], (False, 32, 4352))
            self.assertEqual(image.read_bytes()[32:4384], bytes(range(256)) * 17)
            many = romfs_image.read_index(out / "many.img")
            self.assertEqual(sum(not entry[0] for entry in many.values()), 3000)
            self.assertEqual(many["many/2999"], (False, 3031, 1))
            rows = (out / "files.map").read_bytes().splitlines()
            self.assertEqual([row.split(b"\t")[0] for row in rows], [b"/a-b", b"/a.b", b"/a/key"])

    @patch.dict(os.environ, ANDROID_SERIAL="z")
    def test_runner_sends_fixture_and_runs_romfs(self):
        with patch("pjd.ctest.subprocess.check_output", return_value="z device model:ALT_AL00\n"), \
                patch("pjd.ctest.subprocess.run") as adb, patch("pjd.ctest.score_cases") as scores:
            ctest.run(["adb"], Path("out"))
        scores.assert_called_once_with(["adb", "-s", "z"], Path("out"))
        _, push, run, cleanup = [call.args[0] for call in adb.call_args_list]
        for name in ("romfs_image", "fixture.img", "many.img", "files.map"):
            self.assertIn(Path("out") / name, push)
            self.assertIn(name, cleanup[-1])
        self.assertIn("./romfs_image", run[-1])
        self.assertIn("rm -rf work", cleanup[-1])
