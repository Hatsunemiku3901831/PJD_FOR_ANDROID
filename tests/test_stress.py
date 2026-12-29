"""D4 的进度、样本、分号和同进程巡检反例。"""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

from pjd import config, stress, stress_interrupt, stress_play
from tests import stress_cases
from tools.pack_verify import ordinary_slots


class StressChecks(unittest.TestCase):
    def test_waits_for_requested_stage_and_stops_if_missed(self):
        progress = "准备\t5\t5\n解包\t30\t100\n"
        self.assertIsNone(stress_interrupt.reached(progress, "应用", 30))
        self.assertIsNone(stress_interrupt.reached(progress, "解包", 70))
        self.assertEqual(stress_interrupt.reached(progress, "解包", 30), "解包\t30\t100")
        with self.assertRaisesRegex(ValueError, "错过"):
            stress_interrupt.reached("解包\t100\t100\n", "解包", 70)

    def test_generated_archives(self):
        lab = Path(self.enterContext(tempfile.TemporaryDirectory()))
        plan = stress_cases.create(SimpleNamespace(root=config.ROOT), lab)
        self.assertEqual(len(plan), 15)
        with ZipFile(lab / "locked/locked.zip") as archive:
            self.assertTrue(archive.infolist()[0].flag_bits & 1)
        with ZipFile(lab / "overflow/overflow.zip") as archive:
            self.assertEqual(archive.read("rom/mod_pv_db.txt").count(b".song_name="), 600)

    def test_ordinary_pool_and_last_fifteen(self):
        rows = [dict(status="ok", original=20000+i, slot=s) for i, s in enumerate(sorted(ordinary_slots()))]
        rows += [dict(status="deferred", original=20585+i, slot=None, reason="曲号用完") for i in range(15)]
        listing = dict(packs=[dict(songs=rows)], shortage=15)
        stress.overflow(listing, True)
        rows[-1]["slot"] = 900
        with self.assertRaisesRegex(ValueError, "待用"):
            stress.overflow(listing, True)
        with self.assertRaisesRegex(ValueError, "两次"):
            stress.overflow(listing, False)

    def test_fixed_heavy_then_sixty_distinct(self):
        charts = {"谱": dict(difficulty="extreme", edition=0)}
        songs = [dict(original=n, slot=i, status="ok", id=str(n), charts=charts)
                 for i, n in enumerate([*stress_play.HEAVY, *range(20000, 20208)])]
        route = stress_play.selection(dict(packs=[dict(songs=songs)]))
        self.assertEqual([s["original"] for s in route[:7]], [40, 266, 268, 268, 701, 721, 829])
        self.assertEqual(len({s["folder"] for s in route}), 67)
        self.assertEqual(len({s["slot"] for s in route if s["brief"]}), 60)
