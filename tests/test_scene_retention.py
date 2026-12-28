"""K9 旧件标记、号段和步骤的独立反例。"""

import struct
import unittest

from pjd import scene_retention as r, scene_verify


class SceneRetentionTests(unittest.TestCase):
    def test_interleaved_numbers(self):
        # 甲旧组 2000、后加组 2002，乙旧组 2001。包的最小到最大号重叠，实际号没有重用。
        scene_verify.unique([2000, 2002, 2001], 2000, "动作组")
        with self.assertRaisesRegex(ValueError, "重复"):
            scene_verify.unique([2000, 2002, 2002], 2000, "动作组")

    def test_idle_result(self):
        view = {"state": "ready", "priorResult": "started", "result": "started", "messages": [], "removed": True}
        r.check_idle(view)
        for field, wrong in (("state", "base"), ("result", "other"), ("messages", ["损坏"]), ("removed", False)):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "空闲开库"):
                r.check_idle(view | {field: wrong})

    def test_bindings(self):
        self.assertEqual(len(r.ORDER), 9)
        self.assertEqual(r.ORDER[3], ("BPCA", "CA"))
        self.assertEqual(r.ORDER[4], r.ORDER[0])
        self.assertEqual(r.ORDER[6], r.ORDER[7])
        self.assertEqual([s["slot"] for s in r.songs(3)], [984, 985])
        self.assertEqual([s["slot"] for s in r.songs(6)], [983, 984, 985, 986])
        self.assertEqual(r.motion_row("retainMixed", 702), (2001, "PVQ00", [(8001, "PVQ00_TURN")]))
        self.assertEqual(r.motion_row("retainSplit", 702), (2001, "PVM2001", [(8001, "ACTION_B")]))
        for name in ("retainWhole", "retainFull"):
            self.assertEqual(r.motion_row(name, 702), (2001, "PVQ01", [(8001, "PVQ01_TURN")]))
        for name in r.CASES:
            self.assertEqual(r.motion_row(name, 703), (2002, "PVM2002", [(8002, "POOL_ONE")]))
            self.assertEqual(r.motion_row(name, 704), (2003, "PVM2003", [(8003, "POOL_TWO")]))

    def test_nonzero_motion_head(self):
        raw = bytearray(100)
        struct.pack_into("<2I", raw, 0, 1, 32)
        raw[28] = 0x5a
        struct.pack_into("<4I", raw, 32, 2001, 8001, 8001, 64)
        struct.pack_into("<I", raw, 64, 100)
        struct.pack_into("<I", raw, 96, 32)
        r.check_head(raw, 2001, 8001)
        for offset in (28, 32, 36, 40, 64, 96):
            bad = raw.copy()
            bad[offset] ^= 1
            with self.subTest(offset=offset), self.assertRaisesRegex(ValueError, "动作头"):
                r.check_head(bad, 2001, 8001)

    def test_asset_retention(self):
        states = []
        for i, key in enumerate("012305678"):
            hashes = {701: "a", 702: "b", 703: "p"}
            if i == 3:
                del hashes[701]
            if i in (5, 8):
                hashes[704] = "q"
            if i in (6, 7):
                del hashes[703]
            if i == 8:
                hashes[703] = "fresh"
            states.append((key, hashes))
        r.check_series(states)
        for step, song in ((1, 701), (3, 702), (4, 701), (5, 703), (6, 702), (8, 701)):
            bad = states.copy()
            key, hashes = bad[step]
            bad[step] = key, hashes | {song: "rewritten"}
            with self.subTest(step=step, song=song), self.assertRaisesRegex(ValueError, "旧件"):
                r.check_series(bad)
        changed = states.copy()
        changed[4] = "4", states[4][1]
        with self.assertRaisesRegex(ValueError, "整库"):
            r.check_series(changed)
