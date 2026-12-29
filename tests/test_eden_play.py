"""Eden 巡检只用自制歌单和调试设备替身。"""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from pjd import eden_play, eden_roster, eden_switch, phone, play_device
from tests.test_tour import TourAdb
from tools.pack_verify import CONFLICTS


class RouteTests(unittest.TestCase):
    def test_never_splits_a_pack(self):
        rows = [dict(pack=p, slot=n) for p in "甲乙丙丁" for n in (8, 5, 2)]
        parties = eden_roster.partition(rows)
        self.assertEqual(sorted(len(p) for p in parties), [3, 3, 6])
        for name in "甲乙丙丁":
            self.assertEqual(sum(any(r["pack"] == name for r in p) for p in parties), 1)

    def test_official_cannot_change(self):
        stock = b"pv_700.song_name=demo\r\n"
        eden_roster.official(stock, stock + b"pv_900.date=1\n", [900], None)
        with self.assertRaisesRegex(ValueError, "官方歌表"):
            eden_roster.official(stock, stock.replace(b"demo", b"fail"), [900], None)

    def test_only_one_winning_score(self):
        listing = dict(packs=[dict(id=i, songs=[dict(original=n, slot=844, status=status) for n in CONFLICTS])
                              for i, status in [("a", "ok"), ("b", "covered")]])
        lines = ["844\t" + eden_switch.KEYS[0] + "\trev\t1"]
        self.assertEqual(eden_switch.winner(listing, lines, eden_switch.KEYS[0], ["a", "b"]), (844, "rev"))
        with self.assertRaisesRegex(ValueError, "803"):
            eden_switch.winner(listing, lines, eden_switch.KEYS[1], ["a", "b"])
        listing["packs"][1]["songs"][0]["status"] = "ok"
        with self.assertRaisesRegex(ValueError, "次序切换"):
            eden_switch.winner(listing, lines, eden_switch.KEYS[0], ["a", "b"])

    def test_space_before_upload(self):
        target = SimpleNamespace(shell=lambda command: "disk 200 100 100 50% /data")
        eden_play.space(target, 102400)
        with self.assertRaisesRegex(ValueError, "差 1"):
            eden_play.space(target, 102401)

    def test_wrong_receipt_never_removes_upload(self):
        calls = []
        trial = SimpleNamespace(probe=SimpleNamespace(upload=lambda p: p.name),
                                target=SimpleNamespace(shell=calls.append),
                                call=lambda *args, **kw: dict(rejected=["失败"], packs=[]))
        with self.assertRaises(ValueError):
            eden_play.receive(trial, Path("示例"), "a")
        self.assertEqual(calls, [])

    def test_same_game_and_two_screenshots(self):
        class Fake(TourAdb):
            def answer(self, cmd):
                if "work-state/active.json" in cmd:
                    return ""
                if "--es op play" in cmd:
                    assert "--ez managerLibrary true" in cmd
                return super().answer(cmd)

        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        fake = Fake()
        target = phone.Phone("fake-adb", "test-serial", None)
        rows = [dict(original=i, slot=135, key="key", short="Hard") for i in (1, 2)]
        with patch("subprocess.run", fake.run), patch("time.monotonic", lambda: fake.now), patch("time.sleep", fake.sleep):
            probe = SimpleNamespace(player=play_device.player_hashes(target))
            eden_play.sequence(SimpleNamespace(target=target, logs=root, probe=probe), rows, True, 3900)
        self.assertEqual(fake.launches, 1)
        for i in (1, 2):
            folder = root / f"pv-{i}"
            self.assertTrue((folder / "play.png").is_file())
            self.assertGreaterEqual(json.loads((folder / "result.json").read_bytes())["samples"], 20)
