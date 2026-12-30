"""自制日志和设备。温度、判定时刻和上屏数据各自独立。"""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pjd import phone, play, play_device as dev, refresh
from tests.test_play import FakeAdb

START = ("[nvn] present tick 120 Hz, interval mode display (one frame per tick, a cut)\n"
         "[vk] [perf] display timing: refresh 8.336 ms\n[perf] window frame rate 120 fps\n")
COUNTS = "[vk] replay up to present 1200: skipped (no program 0, no target 0, no pipeline 9)\n"


class DisplayRules(unittest.TestCase):
    def test_smoke_rejects_118_submitted_but_60_displayed(self):
        log = COUNTS + ("[dm] 20.0s [play] begin\n"
                        "[dm] 21.0s [vk] replay up to present 1200: presents shown 1200,\n"
                        "[dm] 31.0s [vk] replay up to present 2400: presents shown 2380,\n"
                        "[dm] 35.0s [play] result\n")
        for t, cost in [(18, 22), (22, 7), (32, 9), (38, 20)]:
            log += (f"[dm] {t}.0s [vk] [perf] latency (last 600 frames, p50 / p90 ms)\n"
                    f"[dm] {t}.0s [vk] replay per frame (last 600): GPU busy {cost}.00 ms\n")
        row = play.frame_metrics(log)
        with self.assertRaisesRegex(dev.StopSegment, "实际显示"):
            refresh.check_song(log, row, refresh.Trial(120, "smoke"))
        self.assertFalse(row["rate_ok"])
        self.assertEqual((row["fps"], row["shown_fps"], row["gpu_ms"]), (118, 60, 8))

    def test_required_evidence(self):
        trial = refresh.Trial(120)
        self.assertEqual(refresh.startup(START, trial), dict(tick=120, vote=120, refresh_ms=8.336, asynchronous=False))
        for before, after in [("120 Hz", "60 Hz"), ("display (", "game ("), ("120 fps", "90 fps"),
                              ("8.336", "16.672"), ("8.336", "8.400"), ("refresh", "missing")]:
            with self.subTest(item=before), self.assertRaises(dev.StopSegment):
                refresh.startup(START.replace(before, after), trial)
        with self.assertRaises(dev.StopSegment):
            refresh.startup(START, refresh.Trial(120, asynchronous=True))
        with self.assertRaises(dev.StopSegment):
            refresh.startup(START + "[nvn] asynchronous replay:", trial)
        for period in ("8.336", "16.672"):
            startup = START.replace("120", "60").replace("8.336", period)
            self.assertEqual(refresh.startup(startup, refresh.Trial(60))["tick"], 60)

    def test_limits_without_rounding(self):
        for hz, frames in [(120, 118000), (60, 59500)]:
            trial = refresh.Trial(hz)
            row = dict(begin_s=8.0, result_s=1080.0, frames=frames, counted_ms=1000000, pauses=[], fps=hz)
            log = COUNTS + ("[longframe] frame 42 (9.99 s) whole frame 90.0 ms\n"
                            "[longframe] frame 43 (10.00 s) whole frame 50.0 ms\n"
                            "[longframe] frame 44 (1080.01 s) whole frame 51.0 ms\n")
            refresh.check_song(log, row, trial)
            self.assertTrue(row["rate_ok"])
            self.assertEqual(row["over_50"], [])
            with self.assertRaises(dev.StopSegment):
                refresh.check_song(log, dict(row, counted_ms=1000001), trial)
            with self.assertRaises(dev.StopSegment):
                refresh.check_song(log.replace("50.0", "50.1"), row, trial)
            self.assertEqual(row["over_50"][0]["frame"], 43)
            with self.assertRaises(dev.StopSegment):
                refresh.check_song(log, dict(row, pauses=[(82, 83)]), trial)
            for missing in ("", COUNTS.replace("program 0", "program 1"), COUNTS + "[RED] shader abc"):
                with self.assertRaises(dev.StopSegment):
                    refresh.check_song(missing, row, trial)

    def test_30_second_shot_belongs_to_this_frame(self):
        trial = refresh.Trial(120, "timing")
        data = dict(notes=1, begin_s=35.005)
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        target = phone.Phone("fake-adb", "test-serial", None)
        log = COUNTS + ("[dm] 35.20s [timing] kind=3 remaining=-0.010000000\n"
                        "[dm] 65.015s [vk] frame shots: presents 7805 to 7805\n"
                        "[dm] 65.035s [vk] frame 7805 written to /demo/files/test/frames-2/frame_007805.ppm (1280x720)\n")
        game = refresh.MeasuredGame(target, folder, data, 100, trial)
        image = b"P6\n1280 720\n255\n" + bytes(1280 * 720 * 3)
        refresh.check_song(log, data, trial)
        self.assertEqual(data["judgments"], [(3, -.01)])
        with patch.object(target, "exec_out", return_value=image):
            game.read_capture(log)
            self.assertEqual((data["shot_frame"], data["shot_ms"]), (7805, 30010))
            self.assertEqual((folder / "timing.ppm").read_bytes(), image)
            with self.assertRaises(dev.StopSegment):
                game.read_capture(log.replace("007805", "007806"))
        with patch.object(target, "exec_out", return_value=image[:-1]), self.assertRaises(dev.StopSegment):
            game.read_capture(log)

    def test_only_play_requests_the_named_comparison_rate(self):
        for hz, option in ((60, "cap60"), (120, "compare120")):
            target = phone.Phone("fake-adb", "test-serial", None)
            game = refresh.MeasuredGame(target, Path("."), {}, 100, refresh.Trial(hz))
            with patch.object(dev.Game, "rpc") as rpc:
                game.rpc("play", "--es autoplay judge")
                rpc.assert_called_once_with("play", f"--es autoplay judge --ez {option} true")
                game.rpc("exit", "--el started 1")
                rpc.assert_called_with("exit", "--el started 1")

    def test_per_note_clock(self):
        one = [(1, .04), (2, -.01)]
        self.assertEqual(refresh.note_drift(one, [(1, .0233), (2, -.011)]), (2, 16.7))
        for other in ([], [(1, .04)], [(1, .023299999), (2, -.01)], [(2, .04), (1, -.01)]):
            with self.assertRaises(ValueError):
                refresh.note_drift(one, other)


class FakeRefresh(FakeAdb):
    def answer(self, cmd):
        if cmd == dev.THERMAL and self.fault == "hot-playing" and self.running and self.phase == "演奏":
            return "temperature: 410\nThermal Status: 3"
        if cmd.startswith("p=$(pidof ") and self.fault != "memory":
            raise AssertionError("帧率场不允许查内存")
        result = super().answer(cmd)
        if "--es op play" in cmd:
            self.log += START.replace("120", "60") + COUNTS
        return result


class Session(unittest.TestCase):
    def exercise(self, fault="", meter="frames"):
        fake = self.fake = FakeRefresh(fault)
        fake.phase = "启动"
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory())) / "test"
        target = phone.Phone("fake-adb", "test-serial", None)
        song = play.Song(135, "Hard", 30, trial=refresh.Trial(60, meter))
        with (patch("subprocess.run", fake.run), patch("time.sleep", fake.sleep),
              patch("time.monotonic", lambda: fake.now)):
            row = play.play_one(target, self.folder, song, {}, 300)
        self.assertFalse(fake.running)
        self.assertTrue(any("--ez cap60 true" in line for line in fake.calls))
        return row

    def test_frames_without_memory(self):
        row = self.exercise()
        self.assertIsNone(row["failure"])
        self.assertTrue(row["rate_ok"] and row["all_cool"])
        self.assertEqual(row["fps"], 60)
        self.assertEqual(row["no_program"], 0)
        self.assertEqual(len(row["temperatures"]), 4)
        self.assertEqual(self.fake.samples, [])
        self.assertFalse((self.folder / "first/memory").exists())
        self.assertIsNone(row["peak"])

    def test_frames_accept_thermal_two_after_full_cooling(self):
        row = self.exercise("warm")
        self.assertIsNone(row["failure"])
        self.assertEqual((row["start_battery_c"], row["start_thermal"], row["cooling_s"]), (38, 2, 1800))
        self.assertTrue(row["rate_ok"])
        self.assertFalse(self.fake.samples)

    def test_hot_segment_stops_twice(self):
        row = self.exercise("hot-playing")
        self.assertIn("热中断", row["failure"])
        self.assertEqual(row["attempts"], ["first", "retry"])
        self.assertFalse(self.fake.samples)

    def test_player_hash_and_timing_are_still_checked(self):
        row = self.exercise("changed")
        self.assertTrue(row["stop_segment"])
        self.assertIn("摘要", row["failure"])
        self.assertIn("采样", self.exercise("miss-result")["failure"])

    def test_memory_sampled_separately(self):
        row = self.exercise("memory", "memory")
        self.assertIsNone(row["failure"])
        self.assertEqual(row["samples"], 4)
        self.assertNotIn("rate_ok", row)
        self.assertNotIn("temperatures", row)
