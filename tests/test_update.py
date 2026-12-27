"""K12 的门只依赖自制输入。私有样本拆分也用两首虚构记录验一次。"""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from pjd import library, modkit, update, update_real
from tools import gate


class UpdateGateTests(unittest.TestCase):
    def test_three_disjoint_shards(self):
        self.assertEqual(gate.GATES["update"], [*gate.PYTHON, "-m", "pjd.update"])
        groups = modkit.UPDATE
        self.assertEqual(set(groups), {"ordinary", "tables", "text"})
        selected = set()
        for name, cases in groups.items():
            self.assertTrue(cases <= modkit.EXTRA)
            self.assertIn(name, library.LABELS)
            self.assertNotIn(name, library.SHARDS)
            self.assertFalse(cases & selected)
            selected.update(cases)
        self.assertEqual(len(selected), 17)
        self.assertIn("AndroidUpdateTests/movieAlternatives", groups["ordinary"])
        self.assertIn("AndroidUpdateTests/repeatedBatch", groups["tables"])
        self.assertIn("AndroidUpdateTests/sharedLanguageRoot", groups["text"])
        self.assertTrue({"AndroidUpdateMatrixTests/" + n for n in ("ordinary", "songs", "text")} <= selected)

    def test_one_shard(self):
        cfg = SimpleNamespace(root=Path(__file__).resolve().parents[1])
        with patch("sys.argv", ["update", "tables"]), patch("pjd.update.config.load", return_value=cfg), \
                patch("pjd.library.run_shards") as run:
            update.main()
        self.assertEqual(run.call_args.args[1:], (modkit.UPDATE, "tables"))

    def test_split_uses_only_removed_chart_and_sound(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "input"
            old, partial = root / "old", root / "patch"
            resources = ["rom/script/a.dsc", "rom/sound/song/a.ogg"]
            kept = ["rom/movie/a.usm", "rom/script/b.dsc"]
            for name in ["config.toml", *resources, *kept]:
                path = source / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(name.encode())
            song = (b"pv_007.difficulty.easy.0.script_file_name=rom/script/a.dsc\r\n"
                    b"pv_007.song_file_name=rom/sound/song/a.ogg\r\n"
                    b"pv_007.movie_file_name=rom/movie/a.usm\r\n")
            rest = b"pv_008.difficulty.easy.0.script_file_name=rom/script/b.dsc\r\n"
            table = source / update_real.DB
            table.write_bytes(song + rest)
            self.assertEqual(update_real.samples(source, root, 7), 2)
            self.assertEqual((old / update_real.DB).read_bytes(), rest)
            self.assertEqual((partial / update_real.DB).read_bytes(), song + rest)
            self.assertEqual(table.read_bytes(), song + rest)
            for name in resources:
                self.assertTrue((partial / name).samefile(source / name))
                self.assertFalse((old / name).exists())
            for name in kept:
                self.assertTrue((old / name).samefile(source / name))
                self.assertFalse((partial / name).exists())
