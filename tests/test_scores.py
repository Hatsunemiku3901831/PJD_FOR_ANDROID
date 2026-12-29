"""版本事实、门组合和电脑 SQLite 对照，均不读游戏文件。"""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from pjd import config, scores


class Scores(unittest.TestCase):
    def test_demo_readings_are_independent_of_display_names(self):
        from pjd import song_layer, song_model

        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        rom = root / "rom_switch_dlc/sample/rom"
        (rom / "script").mkdir(parents=True)
        (rom / "script/pv_040_hard.dsc").write_bytes(b"demo")
        (rom / "demo_pv_db.txt").write_text(
            "pv_040.song_name_reading=かりよみ\n"
            "pv_040.difficulty.hard.0.script_file_name=rom/script/pv_040_hard.dsc\n", "utf-8")
        for title, name in ((None, "plain"), ("中文试验", "title")):
            folder = root / name
            with patch.object(song_layer.inputs, "romfs_sources", return_value={"sample": root}):
                song_layer.prepare(Mock(profile=config.PROFILE), folder, range(900, 904), title)
            songs = song_model.read_songs(folder)
            self.assertEqual({n: s["song_name_reading"] for n, s in songs.items()},
                             {900: "かりよみ", 901: "てすときゅうまるいち", 902: "てすときゅうまるに", 903: "かりよみ"})
            for pv, fields in songs.items():
                self.assertEqual(fields["song_name"], title or f"TEST {pv}")
                self.assertEqual(fields["difficulty.hard.0.script_file_name"], f"rom/script/pv_{pv}_hard.dsc")

    def test_layout(self):
        text = scores.header(config.PROFILE)
        self.assertIn("0x4d0f18cc", text)
        self.assertIn("179265bd41f7781dac979e7770201124", text)
        self.assertNotIn("pjd_eden_catalog", text)
        charts = scores.official(config.PROFILE)
        self.assertEqual((len(charts), sum(a for a, b in charts.values()),
                          sum(b for a, b in charts.values())), (267, 252, 120))
        for song in 700, 701:
            self.assertEqual(charts[song], (0, 0))
        self.assertEqual(charts[40], (1, 1))
        self.assertNotIn(900, charts)

    def test_bad_chart(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            path = root / "official-charts.tsv"
            text = (config.PROFILE / path.name).read_text("utf-8")
            for name in ("modkit.json", "content-lock.json"):
                (root / name).write_bytes((config.PROFILE / name).read_bytes())
            for bad in (text + "701\t0\t0\n", text.replace("700\t0\t0", "700\t1\t0"),
                        text.replace("40\t1\t1", "40\t0\t0"), text.replace("700\t0\t0", "900\t0\t0")):
                path.write_text(bad, "utf-8")
                with self.assertRaises(ValueError):
                    scores.official(root)

    def test_real_callbacks_and_headroom(self):
        from pjd.score_phone import stack
        score = "[hook-stack] tid=22 guest=1001 gate=18 event=15 used=23552 free=500736"
        lyric = "[hook-stack] tid=35 guest=1007 gate=17 event=3 used=512 free=523776"
        log = score + "\n" + lyric
        self.assertEqual(stack(log, lyrics=True), {"22/1001/18": 23552, "35/1007/17": 512})
        for invalid in (score, lyric, log.replace("1001", "1010"),
                        log.replace("23552 free=500736", "262144 free=262144")):
            with self.assertRaises(ValueError):
                stack(invalid, lyrics=True)

    def test_narrow_preserves_group_and_position(self):
        import struct
        from pjd.song_layer import narrow_table
        for bit in (0, 1 << 28):
            wide = struct.pack("<7I", 3930, 16, 1, 16, 777, 888, bit | (3929 << 15) | 555)
            self.assertEqual(struct.unpack("<7I", narrow_table(wide))[-1], bit | (3929 << 16) | 555)
