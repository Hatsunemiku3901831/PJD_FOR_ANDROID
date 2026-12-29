"""只用自制歌单、调试应答、图片和内存样本。"""

import argparse
import io
import json
import re
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

from pjd import phone, play, play_device as dev, tour, tour_report as report
from tests.test_memory import SAMPLE
from tests.test_play import FakeAdb, RESULT, SELECT


def profile(folder):
    entries = ["pv\tdifficulty\tround\treason"]
    for n in range(60):
        full = "Extreme" if n == 0 else "Hard" if n in (1, 2) else ""
        entries.append(f"{135 + n}\tHard\t{full}\t自制")
    (folder / "tour.tsv").write_text("\n".join(entries), "utf-8")
    (folder / "accept.tsv").write_text("stage\tpv\tdifficulty\tseconds\treason\n" + "".join(
        f"1\t{135 + n}\tHard\t30\t自制\n" for n in range(10)), "utf-8")
    (folder / "play-check.tsv").write_text("pv\tdifficulty\tnotes\tscore\tmax_mib\n"
                                          "135\tExtreme\t5\t900\t-\n136\tHard\t5\t900\t-\n137\tHard\t5\t900\t2560\n",
                                          "utf-8")


def measurement(index, total):
    peak = {"corrected_kib": total, "dmabuf_kib": 300 * 1024, "category_GL mtrack_kib": (200 + index * 4) * 1024,
            "category_Unknown_kib": (150 - index) * 1024, "category_Native Heap_kib": 100 * 1024}
    return dict(peak=peak, pv=100 + index, cooling=[], pid=17, started=123)


class TourRules(unittest.TestCase):
    def test_short_playlists(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            profile(folder)
            tsv = folder / "tour.tsv"
            text = tsv.read_text("utf-8")
            for index, pv in enumerate((48, 728, 609, 637, 631, 268, 266, 40), 155):
                text = text.replace(f"{index}\t", f"{pv}\t")
            tsv.write_text(text, "utf-8")
            six, = report.sections(folder, "six")
            self.assertEqual([s.pv for s in six], [48, 728, 609, 637, 631, 48])
            retry, = report.sections(folder, "restart")
            self.assertEqual([(s.pv, s.difficulty) for s in retry], [(40, "Extreme")] * 11)
            groups = report.sections(folder, "twenty")
            self.assertEqual([len(group) for group in groups], [10, 10])
            self.assertEqual([s.pv for group in groups for s in group],
                             [*range(135, 149), 609, 637, 631, 268, 266, 48])

    def test_short_heat_limits(self):
        game = tour.TourGame(SimpleNamespace(active_now=lambda: 0), None, {}, 1200)
        game.functional = True
        self.assertTrue(game.ready(41.9, 3))
        self.assertFalse(game.overheated(41.9, 3))
        self.assertTrue(game.overheated(42, 1))
        self.assertTrue(game.overheated(35, 4))
        game.functional = False
        self.assertFalse(game.ready(38, 2))
        self.assertTrue(game.overheated(35, 3))

    def test_order_and_sections(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            profile(folder)
            scan = report.sections(folder, "scan")
            repeat = report.sections(folder, "repeat")
            self.assertEqual([len(s) for s in scan], [10] * 6)
            self.assertEqual([row.pv for group in scan for row in group], list(range(135, 195)))
            self.assertTrue(all(s.difficulty == "Hard" and s.mode == "judge" and s.seconds == 20
                                for section in scan for s in section))
            self.assertEqual([[(s.pv, s.difficulty, s.seconds) for s in section] for section in repeat],
                             [[(135, "Extreme", 30), (136, "Hard", 30), (137, "Hard", 30)]] * 3)
            path = folder / "tour.tsv"
            data = path.read_text("utf-8")
            for bad in (data.rsplit("\n", 1)[0], data.replace("136", "135"), data.replace("Hard", "Easy", 1)):
                path.write_text(bad, "utf-8")
                with self.assertRaises(ValueError):
                    report.sections(folder, "scan")

    def test_limits_and_projection_use_raw_kib(self):
        rows = [measurement(i, (1600 if i <= 40 else 2380 + i * 3) * 1024) for i in range(1, 61)]
        result = report.trend("scan", rows)
        self.assertEqual(result["peak_mib"], 2560)
        self.assertEqual(result["slopes"], dict(total=3, buffers=0, gl=4, unknown=-1, native=0))
        self.assertFalse(result["investigate"])
        self.assertTrue(result["memory_ok"])
        for index, item in enumerate(rows[40:], 41):
            item["peak"]["corrected_kib"] = (2000 + index * 5) * 1024
        result = report.trend("scan", rows)
        self.assertEqual((result["slopes"]["total"], result["forecast_251_mib"]), (5, 3255))
        self.assertTrue(result["investigate"] and result["memory_ok"])
        for kib, extreme in [(2560 * 1024 + 1, False), (3072 * 1024, False), (3072 * 1024 + 1, True)]:
            rows[2]["peak"]["corrected_kib"] = kib
            result = report.trend("scan", rows)
            self.assertFalse(result["memory_ok"])
            self.assertEqual(result["over_3072"], extreme)
            self.assertEqual(result["slopes"]["total"], 5)
        rows[2]["peak"]["corrected_kib"] = 1600 * 1024
        rows[20]["peak"]["corrected_kib"] = 3072 * 1024
        self.assertTrue(report.trend("scan", rows)["memory_ok"])
        rows[20]["peak"]["corrected_kib"] += 1
        self.assertFalse(report.trend("scan", rows)["memory_ok"])
        with self.assertRaises(ValueError):
            report.trend("scan", rows[:-1])

    def test_third_round_compared_to_second(self):
        rows = [measurement(n, (1000 if j < 2 else 1400 + n * 100 + j * 4) * 1024)
                for j in range(1, 4) for n in range(3)]
        result = report.trend("repeat", rows)
        self.assertEqual(result["slopes"]["total"], 4)
        self.assertEqual(result["per_song"], {"100": 4, "101": 4, "102": 4})
        self.assertTrue(result["investigate"] and result["memory_ok"])
        rows[-1]["started"] = 124
        with self.assertRaisesRegex(ValueError, "会话"):
            report.trend("repeat", rows)

    def test_texture_samples_and_shader_deduplication(self):
        log = ("[dm] 14.3s [vk] images: 18 live, 7 MB of textures, 9 evicted so far\n"
               "[dm] 64.3s [vk] images: 19 live, 6 MB of textures, 9 evicted so far\n")
        self.assertEqual(report.textures(log), [dict(at_s=14.3, live=18, mib=7), dict(at_s=64.3, live=19, mib=6)])
        self.assertEqual(report.textures(""), [])
        self.assertEqual(report.missing_shaders("[vk] no pipeline"), [])
        log = ("[RED] shader aaaa1111bbbb2222 (stage 1) is not in the bundle\n"
               "[RED] shader AAAA1111BBBB2222 is not in the bundle\n"
               "[RED] shader 3333cccc11112222: reflection: left out as if missing\n")
        self.assertEqual(report.missing_shaders(log), ["3333cccc11112222", "aaaa1111bbbb2222"])

    def test_cross_pause_frame_window_and_unfinished_pause(self):
        log = "".join(f"[dm] {i}.0s [vk] replay up to present {i * 60}: draws 1; presents shown {shown},\n"
                      for i, shown in [(1, 60), (4, 240), (24, 300), (30, 660)])
        log += "[dm] 5.0s [nvn] graphics suspended\n[dm] 20.0s [nvn] graphics resumed\n"
        log += "[longframe] frame 35 (10.0 s) whole frame 110 ms\n"
        metrics = play.frame_window(log, 0, 31)
        self.assertEqual((metrics["fps"], metrics["counted_s"], metrics["long_frames"]), (60, 9, 0))
        with self.assertRaisesRegex(ValueError, "未恢复"):
            play.frame_window(log + "[dm] 25.0s [nvn] graphics suspended\n", 0, 31)

    def test_blank_middle_of_screen_does_not_pass_on_hud(self):
        with tempfile.TemporaryDirectory() as tmp:
            frame = Path(tmp) / "play.png"
            image = Image.new("RGB", (208, 90))
            image.paste("green", (10, 0, 90, 11))
            image.save(frame)
            with self.assertRaisesRegex(ValueError, "纯色"):
                report.picture(frame)
            image.paste("blue", (70, 40, 130, 55))
            image.save(frame)
            self.assertEqual(report.picture(frame), [208, 90])

    def test_pause_before_first_note(self):
        from pjd.tour_game import pause_menu, playing
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "menu.png"
            image = Image.new("RGB", (400, 180))
            for i in range(5):
                y = round(180 * (.228 + i * .135))
                image.paste("cyan" if i == 0 else "white", (133, y-6, 267, y+6))
            image.save(path)
            self.assertTrue(pause_menu(path))
            self.assertFalse(playing(path))
            image.paste("black", (133, 0, 267, 180))
            image.paste("#00ff00", (128, 10, 154, 14))
            image.save(path)
            self.assertFalse(pause_menu(path))
            self.assertTrue(playing(path))


class TourAdb(FakeAdb):
    """自制调试设备。用独立日程送出手柄与上屏事件，首判 24 秒后自然结算。"""

    def __init__(self, fault=""):
        super().__init__(fault)
        self.hz = 60
        self.pv, self.level = 135, 2
        self.epoch = self.pauses = self.last_mark = 0
        self.heated = self.paused = False
        self.events = []
        self.active = self.posted = 0
        self.shots = {}
        for state in ("playing", "paused", "blank"):
            canvas = Image.new("RGB", (400, 180))
            if state != "blank":
                canvas.paste("blue", (180, 80, 230, 150))
            if state == "playing":
                canvas.paste("#00ff00", (128, 10, 154, 14))
            out = io.BytesIO()
            canvas.save(out, "PNG")
            self.shots[state] = out.getvalue()

    def add(self, text):
        self.log += f"[dm] {self.now:.3f}s {text}\n"

    def menu(self):
        self.phase, self.state = "选曲", "menu"
        self.add("[play] order " + ",".join(str(i) for i in range(135, 195)))
        self.add(f"[play] select pv={self.pv} difficulty={self.level} edition=0 index={self.pv - 135} total=60 sort=0")

    def key(self, key):
        self.presses.append(key)
        mask = {"Plus": "400", "A": "1", "Up": "2000", "Down": "8000", "Left": "1000", "Right": "4000"}[key]
        self.add(f"DM_CTL: press 0x{mask} (hold 0.17 s)")
        self.add(f"[input] sample ns=15 buttons=0x{mask} axes=0,0,0,0")
        self.add("[input] sample ns=18 buttons=0x0 axes=0,0,0,0")
        if self.phase == "选曲":
            if key == "A":
                self.now += .25
                self.phase, self.state = "演奏", "playing"
                self.begin, self.posted = self.now, 0
                self.active += 1
                self.add("[play] controls autoplay=judge delay=0")
                self.add("[play] begin")
            else:
                self.level += (key == "Right") - (key == "Left")
                self.pv = (self.pv - 135 + (key == "Down") - (key == "Up")) % 60 + 135
                self.menu()
        elif self.phase == "演奏":
            if self.paused:
                assert key == "A"
                self.paused = False
            else:
                assert key == "Plus" and self.now - self.begin >= 20
                self.phase = "暂停"
        elif self.phase == "暂停":
            assert key == "Up"
            self.phase = "退歌"
        else:
            assert key == "A" and self.phase in ("退歌", "结算")
            self.now += 1
            if self.fault == "miss-return":
                self.now += 2.1
            self.add("[play] return")
            self.menu()
            if self.fault == "new-menu":
                self.started += 1
        return ""

    def events_now(self):
        n = int((self.now - self.epoch - self.pauses) * self.hz)
        if n // 3000 > self.last_mark:
            self.add("[vk] images: 7 live, 10 MB of textures, 0 evicted so far")
            self.last_mark = n // 3000
        if self.phase == "演奏" and not self.paused and self.sleep_at is None:
            elapsed = self.now - self.begin
            if elapsed >= (1, 8, 12, 19, 999)[self.posted]:
                self.posted += 1
                programs = int(self.fault == "program")
                self.add(f"[vk] replay up to present {n}: draws 2, skipped (no program {programs}, "
                         f"no target 0, no pipeline 3), presents shown {n},")
            if elapsed >= 24:
                self.phase = "结算"
                result = RESULT.split("s ", 1)[1].replace("pv=135", f"pv={self.pv}")
                self.add(result.replace("difficulty=2", f"difficulty={self.level}"))
                self.log += f"[dm] {self.now + 2:.3f}s [nvn] on-screen up to frame 1555: measured\n"
        return n

    def answer(self, cmd):
        import shlex

        if cmd.startswith("pm path "):
            return "package:/demo/base.apk"
        if cmd.startswith("run-as ") and "/maps" in cmd:
            return "15000-17000 r-xp 00006000 01:01 3 /demo/base.apk\n"
        if cmd.startswith("grep -E 'no program "):
            return self.log
        if cmd == "stat -c %s " + dev.LOG:
            return str(len(self.log))
        if cmd == "cat " + dev.LOG:
            return self.log
        if cmd.startswith("tail -c +"):
            return self.log[int(cmd.split("+")[1].split()[0]) - 1:]
        if cmd.startswith("am start ") and "--es op play" in cmd:
            self.epoch, self.last_mark, self.pauses = self.now, 0, 0
            result = super().answer(cmd)
            self.add(f"[nvn] present tick {self.hz} Hz, interval mode display")
            return result
        if cmd.startswith("echo pid="):
            self.events_now()
            if self.fault == "new-pid":
                return "pid=42\n"
            tail = re.search(r"tail -c \+(\d+) ", cmd)
            start = int(tail[1]) - 1 if tail else 0
            return f"pid=17\n{self.state}\t17\t{self.started}\ttest\n{self.log[start:]}"
        if cmd.startswith("run-as ") and "play.ctl" in cmd:
            line = shlex.split(cmd)[-1]
            if "peek " in line:
                frame = self.events_now()
                assert re.findall(r"peek (\w+) 2", line) == ["19090", "19098", "190a0"]
                for offset, number in zip((0x19090, 0x19098, 0x190a0), (7, 10485760, frame)):
                    self.add(f"DM_CTL: peek {offset:#x}: 0 0 0 0 ({number:08x} 00000000 00000000 00000000)")
                return ""
            if self.phase in ("开场", "标题", "菜单"):
                value = super().answer(cmd)
                if self.phase == "选曲":
                    self.log = self.log.removesuffix(SELECT)
                    self.menu()
                return value
            return self.key(line.split("'")[1].split("~")[0])
        if cmd == "screencap -p":
            return self.shots["blank" if self.fault == "blank" else "paused" if self.paused else "playing"]
        if cmd == "input keyevent KEYCODE_SLEEP":
            self.events.append(("sleep", self.active))
            self.sleep_at = self.now
            if self.running:
                self.add("[nvn] graphics suspended")
                self.state = "background"
                self.paused = self.phase == "演奏"
            return ""
        if "KEYCODE_WAKEUP" in cmd and self.sleep_at is not None:
            self.events.append(("wake", self.active))
            self.pauses += self.now - self.sleep_at
            if self.running:
                self.add("[nvn] graphics resumed")
                self.state = "playing" if self.paused else "menu"
                if self.paused:
                    self.begin += self.now - self.sleep_at
            self.sleep_at = None
            return ""
        if cmd == "dumpsys power | grep mWakefulness=":
            return "mWakefulness=Asleep"
        if cmd == dev.THERMAL and self.fault == "level2" and self.active:
            return "temperature: 380\nThermal Status: 2"
        if cmd.startswith("p=$(pidof "):
            self.samples.append(self.now)
            sample = SAMPLE.replace("       .apk mmap", "         Unknown  11 10 0 1 12\n       .apk mmap")
            if self.phase == "演奏" and self.fault in ("one-hot", "late-hot") and not self.heated and self.now - self.begin >= 9:
                self.heated = True
                self.hot_until = self.now + 21
                if self.fault == "late-hot":
                    self.now += 2.2
                return sample.replace("Thermal Status: 1", "Thermal Status: 4")
            if self.phase == "选曲" and self.active:
                sample = sample.replace("1062", "5062")
            if self.fault == "level2":
                return sample.replace("Thermal Status: 1", "Thermal Status: 2")
            return sample
        value = super().answer(cmd)
        if cmd == dev.THERMAL:
            return value.replace("Thermal Status: 3", "Thermal Status: 4")
        return value


class DeviceFlow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        profile(self.folder)
        self.cfg = SimpleNamespace(profile=self.folder, logs=self.folder, build=self.folder)
        self.fake = TourAdb()
        self.target = phone.Phone("fake-adb", "test-serial", None)
        self.target.provenance = dict(apk_sha256="a" * 64, manifest_sha256="b" * 64)
        self.capture = io.StringIO()
        self.enterContext(redirect_stdout(self.capture))
        for context in (patch("subprocess.Popen", side_effect=AssertionError("不能运行外部进程")),
                        patch.object(play.config, "load", return_value=self.cfg), patch.object(play.config, "PROFILE", self.folder),
                        patch.object(play, "verified_target", return_value=self.target), patch("subprocess.run", self.fake.run),
                        patch("time.monotonic", lambda: self.fake.now), patch("time.sleep", self.fake.sleep),
                        patch.object(tour.tex, "host_layout", return_value=([(0x6120, 0x5120)], (0x9090, 0x9098, 0x90a0)))):
            self.enterContext(context)
        self.warm = self.folder / "DEMO" / "tour-warm-1"
        self.warm.mkdir(parents=True)
        play.write_result(self.warm, dict(kind="warm", complete=True, passed=True, calibrated=True,
                                          provenance=self.target.provenance))

    def execute(self, *args):
        parser = argparse.ArgumentParser()
        tour.commands(parser.add_subparsers())
        opts = parser.parse_args(["tour", *args, "--card", "DEMO"])
        opts.run(opts)
        return max((self.folder / "DEMO").glob(f"tour-{args[0]}-*"), key=lambda p: len(p.name))

    def test_vanilla_twenty_distinct_and_memory_boundary(self):
        folder = self.execute("vanilla", "--warm", self.warm.name, "--all")
        parts = [report.read(folder / n) for n in ("01", "02")]
        rows = [row for part in parts for row in part["songs"]]
        self.assertEqual([row["pv"] for row in rows], list(range(135, 155)))
        self.assertTrue(report.read(folder)["passed"])
        rows[-1]["peak"]["corrected_kib"] = 2560 * 1024
        self.assertTrue(report.compute(folder, parts, "vanilla")["passed"])
        rows[-1]["peak"]["corrected_kib"] += 1
        self.assertFalse(report.compute(folder, parts, "vanilla")["passed"])
        rows[-1]["pv"] = rows[0]["pv"]
        with self.assertRaisesRegex(ValueError, "20 首不同"):
            report.compute(folder, parts, "vanilla")

    def test_final_session_log_timeout_does_not_discard_sixty_songs(self):
        original = self.target.exec_out
        queries = []

        def delayed(cmd, **kwargs):
            if cmd.startswith("grep -E 'no program "):
                queries.append(cmd)
                if len(queries) == 1:
                    self.fake.now += kwargs["timeout"]
                    raise TimeoutError("末场证据读取超时")
            return original(cmd, **kwargs)

        with patch.object(self.target, "exec_out", delayed):
            folder = self.execute("scan", "--warm", self.warm.name, "--all")
        self.assertEqual(queries, [queries[0]] * 2)
        self.assertTrue(report.read(folder)["passed"])
        self.assertEqual(len(list(folder.glob("*/*/session.txt"))), 1)

    def test_log_timeout_stops_after_one_recheck(self):
        game = dev.Game(self.target, self.folder, {}, 100)
        with patch.object(self.target, "exec_out", side_effect=TimeoutError("持续超时")) as query:
            with self.assertRaisesRegex(TimeoutError, "持续超时"):
                game.read_log()
        self.assertEqual(query.call_count, 2)
        self.assertFalse((self.folder / "log.txt").exists())

    def test_snapshot_rechecks_only_one_query_and_preserves_clock(self):
        original = self.target.shell
        queries = []

        def delayed(cmd, **kwargs):
            if cmd.startswith("echo pid=") and self.fake.phase == "演奏":
                queries.append(cmd)
                if len(queries) == 1:
                    self.fake.now += 6
                    raise TimeoutError("只读查询超时")
            return original(cmd, **kwargs)

        with patch.object(self.target, "shell", delayed), self.assertRaisesRegex(SystemExit, "错过第"):
            self.execute("scan", "--warm", self.warm.name)
        self.assertEqual(queries[:2], [queries[0]] * 2)

    def test_slow_picture_does_not_block_sampling(self):
        started, sampled = Event(), Event()
        screenshot, take = tour.TourGame.screenshot, tour.TourGame.sample

        def picture(game, name):
            if name == "play.png" and not started.is_set():
                started.set()
                self.assertTrue(sampled.wait(3))
            screenshot(game, name)

        def sample(game):
            count = len(game.recorder.rows)
            take(game)
            if started.is_set() and len(game.recorder.rows) > count:
                sampled.set()

        with patch.object(tour.TourGame, "screenshot", picture), patch.object(tour.TourGame, "sample", sample):
            self.execute("warm")
        self.assertTrue(sampled.is_set())

    def test_warm_uses_actual_120_hz_and_consecutive_markers(self):
        self.fake.hz = 120
        self.fake.now = 1024.
        folder = self.execute("warm")
        self.assertTrue(report.read(folder)["calibrated"])
        report.review(SimpleNamespace(folder=folder))

    def test_warm_keeps_consecutive_markers_after_delayed_third_read(self):
        self.check_delayed_third(1.6, [1, 2, 3])

    def test_warm_starts_new_sequence_if_a_marker_was_skipped(self):
        self.check_delayed_third(3.4, [4, 5, 6])

    def check_delayed_third(self, lag, expected):
        read = tour.tex.Meter.read
        delays = iter([0, 0, lag, 0, 0, 0])

        def delayed(meter, game, label):
            if label == "校准前":
                self.fake.now += next(delays)
            return read(meter, game, label)

        with patch.object(tour.tex.Meter, "read", delayed):
            folder = self.execute("warm")
        checks = report.read(folder / "01")["songs"][0]["calibration"]
        self.assertEqual([p["after"]["frame"] // 3000 for p in checks], expected)
        report.review(SimpleNamespace(folder=folder))

    def test_calibration_and_three_visits_share_one_session(self):
        folder = self.execute("warm")
        data = report.read(folder)
        self.assertTrue(data["passed"] and data["calibrated"])
        self.assertEqual((self.fake.launches, self.fake.read_hashes, self.fake.running), (1, 6, False))
        rows = report.read(folder / "01")["songs"]
        self.assertEqual([r["pv"] for r in rows], [135, 136, 137])
        self.assertTrue(all(len(r["readings"]) == 4 and r["texture"]["label"] == "首判后20秒" for r in rows))
        self.assertEqual(rows[0]["peak"]["stage"], "退歌")
        self.assertEqual(rows[0]["peak"]["corrected_kib"], 5205)
        report.review(SimpleNamespace(folder=folder))
        raw = folder / "01" / rows[0]["folder"] / "memory/00000.log"
        raw.write_text(raw.read_text("utf-8").replace("1062", "9062"), "utf-8")
        with self.assertRaisesRegex(ValueError, "原始样本"):
            report.review(SimpleNamespace(folder=folder))

    def test_first_two_rounds_and_automatic_continuation(self):
        folder = self.execute("repeat", "--warm", self.warm.name)
        self.assertEqual(self.fake.events, [("sleep", 6)])
        self.assertTrue(self.fake.running)
        self.assertEqual(report.read(folder)["segments"], 2)
        self.execute("repeat", "--resume", folder.name, "--all")
        self.assertEqual((self.fake.launches, self.fake.active, self.fake.read_hashes), (1, 9, 18))
        self.assertEqual([n for event, n in self.fake.events if event == "sleep"], [6])
        result = report.read(folder)
        self.assertTrue(result["passed"] and result["first_two_uninterrupted"])
        self.assertFalse(self.fake.running)
        report.review(SimpleNamespace(folder=folder))

    def test_automatic_scan_uses_one_launch_in_six_segments(self):
        folder = self.execute("scan", "--warm", self.warm.name, "--all")
        result = report.read(folder)
        self.assertEqual((result["songs"], result["segments"], result["no_program"]), (60, 6, 0))
        self.assertTrue(result["passed"])
        self.assertEqual((self.fake.launches, self.fake.read_hashes, self.fake.running), (1, 120, False))
        self.assertEqual([n for event, n in self.fake.events if event == "sleep"], [10, 20, 30, 40, 50])
        report.review(SimpleNamespace(folder=folder))

    def test_replaced_pid(self):
        folder = self.execute("scan", "--warm", self.warm.name)
        self.fake.fault = "new-pid"
        with self.assertRaisesRegex(SystemExit, "PID"):
            self.execute("scan", "--resume", folder.name)
        self.assertNotIn(f"am force-stop {dev.PACKAGE}", self.fake.calls)
        self.assertEqual(self.fake.launches, 1)
        with self.assertRaisesRegex(ValueError, "不得接续"):
            self.execute("scan", "--resume", folder.name)

    def test_reused_pid(self):
        folder = self.execute("scan", "--warm", self.warm.name)
        self.fake.started += 1
        with self.assertRaisesRegex(SystemExit, "会话"):
            self.execute("scan", "--resume", folder.name)
        self.assertNotIn(f"am force-stop {dev.PACKAGE}", self.fake.calls)
        self.assertTrue(self.fake.running)

    def test_heat_pause_and_resume_once(self):
        self.fake.fault = "one-hot"
        folder = self.execute("scan", "--warm", self.warm.name)
        row = report.read(folder / "01")["songs"][0]
        self.assertEqual((row["cooling_count"], row["cooling_s"], row["playing_s"]), (1, 30, 20))
        self.assertEqual(self.fake.events[:2], [("sleep", 1), ("wake", 1)])
        self.assertTrue(row["exclude"])
        self.assertLess(row["counted_s"], 20)
        self.assertEqual(row["player_before"], row["player_after"])

    def test_paused_run_can_be_recomputed_without_inventing_samples(self):
        self.fake.fault = "one-hot"
        folder = self.execute("warm")
        report.review(SimpleNamespace(folder=folder))
        song = report.read(folder / "01")["songs"][0]
        self.assertEqual(song["cooling_count"], 1)
        self.assertLess(song["samples"], 26)
        self.assertEqual(song["playing_s"], 20)

    def test_level_two_can_resume_without_cooling(self):
        self.fake.fault = "level2"
        folder = self.execute("scan", "--warm", self.warm.name)
        self.assertEqual(self.fake.events, [("sleep", 10)])
        self.execute("scan", "--resume", folder.name)
        row = report.read(folder / "02")["songs"][0]
        self.assertEqual((row["cooling_count"], row["start_thermal"], row["cooling_s"]), (0, 2, 0))

    def test_second_round_level_two_stays_continuous(self):
        self.fake.fault = "level2"
        folder = self.execute("repeat", "--warm", self.warm.name, "--all")
        self.assertEqual(self.fake.events[:2], [("sleep", 6), ("wake", 6)])
        result = report.read(folder)
        self.assertTrue(result["passed"])
        self.assertTrue(result["first_two_uninterrupted"])
        self.assertEqual(result["cooling_count"], 0)
        second = report.read(folder / "02")
        self.assertEqual(second["songs"][0]["start_thermal"], 2)
        self.assertEqual(second["cooling_s"], 0)
        self.assertLess(second["effective_s"], 1500)

    def test_waiting_before_launch_does_not_break_first_two_rounds(self):
        self.fake.hot_until = 10
        folder = self.execute("repeat", "--warm", self.warm.name, "--all")
        result = report.read(folder)
        first = report.read(folder / "01")["songs"][0]
        self.assertEqual((result["cooling_count"], first["cooling_s"]), (1, 15))
        self.assertEqual(result["duration"][0]["cooling_s"], 15)
        self.assertTrue(result["passed"] and result["first_two_uninterrupted"])
        entry, = first["cooling"]
        self.assertEqual((entry["phase"], entry["pid"], entry["wall_s"]), ("启动", None, 15))
        report.review(SimpleNamespace(folder=folder))

    def test_startup_cooling_with_game_pid_is_an_interruption(self):
        answer = self.fake.answer

        def heat_at_boot(cmd):
            if "--es op play" in cmd:
                self.fake.now += 1.25
                self.fake.hot_until = self.fake.now + 10
            return answer(cmd)

        with patch.object(self.fake, "answer", heat_at_boot):
            folder = self.execute("repeat", "--warm", self.warm.name, "--all")
        result = report.read(folder)
        entry, = report.read(folder / "01")["songs"][0]["cooling"]
        self.assertEqual((entry["phase"], entry["wall_s"], result["cooling_count"]), ("启动", 15, 1))
        self.assertFalse(result["first_two_uninterrupted"])
        self.assertEqual(entry["pid"], result["pid"])

    def test_prelaunch_wait_does_not_hide_a_later_interruption(self):
        self.fake.hot_until = 10
        self.fake.fault = "one-hot"
        folder = self.execute("repeat", "--warm", self.warm.name, "--all")
        result = report.read(folder)
        row = report.read(folder / "01")["songs"][0]
        self.assertEqual((row["cooling_count"], row["cooling_s"], result["cooling_count"]), (2, 45, 2))
        self.assertFalse(result["first_two_uninterrupted"])
        self.assertEqual([(e["phase"], e["pid"]) for e in row["cooling"]], [("启动", None), ("演奏", 17)])

    def test_late_hot_sample_is_not_reset(self):
        self.fake.fault = "late-hot"
        with self.assertRaisesRegex(SystemExit, "错过"):
            self.execute("scan", "--warm", self.warm.name)

    def test_late_return_cannot_pass(self):
        self.fake.fault = "miss-return"
        with self.assertRaisesRegex(SystemExit, "错过"):
            self.execute("scan", "--warm", self.warm.name)
        self.assertEqual(self.fake.read_hashes, 2)

    def test_different_build_rejected_before_session(self):
        self.target.provenance["apk_sha256"] = "d" * 64
        with self.assertRaisesRegex(ValueError, "APK"):
            self.execute("scan", "--warm", self.warm.name)
        self.assertFalse(self.fake.launches)


    def test_changed_player_and_replaced_session_do_not_continue(self):
        self.fake.fault = "changed"
        with self.assertRaisesRegex(SystemExit, "玩家区"):
            self.execute("scan", "--warm", self.warm.name)
        self.assertEqual(self.fake.read_hashes, 2)
        self.assertEqual(self.fake.active, 1)

    def test_pid_reused_on_return_never_stops_replacement(self):
        self.fake.fault = "new-menu"
        with self.assertRaisesRegex(SystemExit, "会话"):
            self.execute("scan", "--warm", self.warm.name)
        self.assertTrue(self.fake.running)
        self.assertNotIn(f"am force-stop {dev.PACKAGE}", self.fake.calls)

    def test_previous_begin_is_not_a_new_play(self):
        answer = self.fake.answer

        def stale(cmd):
            return "0" if cmd == "stat -c %s " + dev.LOG else answer(cmd)

        with patch.object(self.fake, "answer", stale), self.assertRaisesRegex(SystemExit, "本轮作废"):
            self.execute("scan", "--warm", self.warm.name)
        self.assertEqual(self.fake.active, 1)

    def finish_at(self, seconds):
        save = play.write_result

        def timed(folder, data):
            save(folder, data)
            if folder.name == "10-144-Hard":
                self.fake.now = seconds

        with patch.object(play, "write_result", timed):
            return self.execute("scan", "--warm", self.warm.name)

    def test_exact_1500_is_within_section_limit(self):
        folder = self.finish_at(1500)
        data = report.read(folder / "01")
        self.assertEqual(data["active_raw_s"], 1500)
        self.assertIsNone(data["failure"])
        self.assertEqual(self.fake.read_hashes, 20)

    def test_unrounded_section_clock_includes_final_write(self):
        with self.assertRaisesRegex(SystemExit, "1500"):
            self.finish_at(1500.0004)
        folder, = (self.folder / "DEMO").glob("tour-scan-*")
        data = report.read(folder / "01")
        self.assertEqual(data["effective_s"], 1500)
        self.assertEqual(data["active_raw_s"], 1500.0004)
        self.assertFalse(self.fake.running)
        self.assertEqual(self.fake.read_hashes, 20)


class ReviewTests(unittest.TestCase):
    def test_native_pause_without_cooling_only_breaks_rounds_one_and_two(self):
        log = ("1.000s [play] begin\n"
               "2.000s [vk] replay up to present 120: no program 0, presents shown 120,\n"
               "5.000s [vk] replay up to present 300: no program 0, presents shown 300,\n"
               "6.000s [nvn] graphics suspended\n9.000s [nvn] graphics resumed\n"
               "11.000s [vk] replay up to present 480: no program 0, presents shown 480,\n"
               "14.000s [vk] replay up to present 660: no program 0, presents shown 660,\n"
               "15.000s [play] result")
        metrics = play.frame_metrics(log)
        rows = [dict(measurement(i % 3, 1024), memory_config=dev.BASELINE, player_before={}, player_after={},
                     provenance={"demo": "same"}, readings={}, programs=[0], texture={"live": 4}, missing=[],
                     fps=60, pauses=[]) for i in range(9)]
        for position, continuous in [(1, False), (6, False), (7, True)]:
            with self.subTest(position=position):
                records = [row | metrics if i == position else row for i, row in enumerate(rows, 1)]
                result = report.summary("repeat", records, log)
                self.assertTrue(result["passed"])
                self.assertEqual(result["cooling_count"], 0)
                self.assertEqual(result["first_two_uninterrupted"], continuous)
                self.assertEqual((metrics["fps"], metrics["windows"], metrics["pauses"]), (60, 2, [(6, 9)]))
        rows[0]["cooling"] = [{"phase": "启动"}]  # 旧记录没有 PID 字段，不能当作已证实的启动前候温。
        self.assertFalse(report.summary("repeat", rows, log)["first_two_uninterrupted"])

    def test_no_program_crossing_labels_both_songs_and_pipeline_is_distinct(self):
        log = ("[dm] 1s [vk] replay up to present 1: draws 2, skipped (no program 0, "
               "no target 0, no pipeline 4), presents shown 1,\n")
        rows = [{"missing": [], "programs": [0]}, {"missing": [], "programs": [0]}]
        self.assertTrue(report.shader_check(rows, log)["shaders_ok"])
        rows[1]["programs"] = [1]
        measured = report.shader_check(rows, log + log.replace("no program 0", "no program 1"))
        self.assertFalse(measured["shaders_ok"])
        self.assertEqual(measured["suspect_positions"], [1, 2])
        self.assertEqual(measured["no_program"], 1)

    def test_unavailable_texture_keeps_memory_but_does_not_pass(self):
        rows = [dict(measurement(i, 1500 * 1024), texture={"live": 9}, readings={}, memory_config=dev.BASELINE,
                     provenance={"apk_sha256": "a"}, player_before={}, player_after={}, programs=[0], missing=[], fps=60)
                for i in range(60)]
        rows[10]["texture"] = None
        rows[20]["fps"] = None
        log = "replay up to present 2500: draws 66, skipped (no program 0, no target 0, no pipeline 1),"
        result = report.summary("scan", rows, log)
        self.assertTrue(result["memory_ok"])
        self.assertFalse(result["passed"])
        self.assertEqual(result["missing_textures"], [11])
        self.assertEqual(result["missing_windows"], [21])

    def test_empty_window_is_only_available_for_short_records(self):
        log = ("[dm] 1.0s [vk] replay up to present 60: draws 1; presents shown 60,\n"
               "[dm] 3.0s [nvn] graphics suspended\n[dm] 4.0s [nvn] graphics resumed\n"
               "[dm] 6.0s [vk] replay up to present 320: draws 1; presents shown 320,\n")
        info = play.frame_window(log, 0, 10, allow_empty=True)
        self.assertIsNone(info["fps"])
        self.assertEqual(info["counted_s"], 0)
        with self.assertRaisesRegex(ValueError, "没有完整"):
            play.frame_window(log, 0, 10)

    def test_installed_apk_mismatch_stops_before_reading_runtime_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = SimpleNamespace(build=Path(tmp))
            apk = cfg.build / "android/app/outputs/apk/debug/app-debug.apk"
            apk.parent.mkdir(parents=True)
            apk.write_bytes(b"local trial")
            with patch.object(phone, "connect") as connect:
                connect.return_value.same_apk.return_value = False
                with self.assertRaisesRegex(ValueError, "当前调试包"):
                    play.verified_target(cfg)
                connect.return_value.shell.assert_not_called()

    def test_fps_requires_same_build_and_each_unrounded_average(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            base = Path(tmp)
            profile(base)
            group, folder = base / "repeat", base / "accept"
            (group / "01").mkdir(parents=True)
            folder.mkdir()
            pins = dict(apk_sha256="a" * 64, manifest_sha256="b" * 64)
            play.write_result(group, dict(kind="repeat", provenance=pins, complete=True))
            play.write_result(group / "01", dict(songs=[{"player_before": {"demo": "hash"}}]))
            args = SimpleNamespace(campaign=group, folders=[folder])
            report_data = dict(effective_s=3000, active_raw_s=3000, songs=[])
            with patch.object(play.config, "PROFILE", base):
                for wrong in (None, dict(pins, apk_sha256="c" * 64)):
                    play.write_result(folder, dict(report_data, provenance=wrong))
                    with self.assertRaisesRegex(ValueError, "APK"):
                        report.check_fps(args)
                log = ("[nvn] present tick 60 Hz, interval mode display\n"
                       "[vk] window frame rate 60 fps\n[vk] display timing: refresh 8.336 ms\n"
                       "[dm] 1.000s [play] begin\n"
                       "[dm] 2.000s [vk] replay up to present 10: skipped (no program 0, no target 0); presents shown 10,\n"
                       "[dm] 202.000s [vk] replay up to present 11910: draws 1; presents shown 11910,\n"
                       "[dm] 203.000s [play] result demo\n")
                for index in range(10):
                    location = folder / str(index) / "first"
                    location.mkdir(parents=True)
                    (location / "log.txt").write_text(log, "utf-8")
                    report_data["songs"].append(dict(provenance=pins, pv=135 + index, difficulty="Hard",
                                                     mode="judge", folder=str(index), attempts=["first"], fps=59.5,
                                                     trial=dict(hz=60, meter="frames", asynchronous=False),
                                                     samples=0, peak=None, temperatures=[dict(battery_c=35, thermal=1)],
                                                     player_before={"demo": "hash"}, player_after={"demo": "hash"},
                                                     failure=None, all_cool=True))
                play.write_result(folder, dict(report_data, provenance=pins))
                report.check_fps(args)
                (location / "log.txt").write_text(log.replace("202.000", "202.001"), "utf-8")
                with self.assertRaisesRegex(SystemExit, "59.5"):
                    report.check_fps(args)
                for wrong, reason in [(log.replace("60 Hz", "120 Hz"), "启动节拍"),
                                      (log + "[longframe] frame 88 (3.1 s) whole frame 50.1 ms\n", "50 毫秒"),
                                      (log.replace("no program 0", "no program 1"), "着色器")]:
                    with self.subTest(reason=reason), self.assertRaisesRegex(SystemExit, reason):
                        (location / "log.txt").write_text(wrong, "utf-8")
                        report.check_fps(args)
                (location / "log.txt").write_text(log, "utf-8")
                last = report_data["songs"][-1]
                for change in [dict(trial=None), dict(samples=1), dict(temperatures=[]),
                               dict(trial=dict(last["trial"], hz=120))]:
                    rows = report_data["songs"][:-1] + [dict(last, **change)]
                    play.write_result(folder, dict(report_data, provenance=pins, songs=rows))
                    with self.subTest(change=change), self.assertRaisesRegex(ValueError, "帧率场"):
                        report.check_fps(args)
                for row in report_data["songs"]:
                    row["trial"]["hz"] = 120
                    path = folder / row["folder"] / "first" / "log.txt"
                    path.write_text(log.replace("60 Hz", "120 Hz").replace("60 fps", "120 fps"), "utf-8")
                play.write_result(folder, dict(report_data, provenance=pins))
                with self.assertRaisesRegex(SystemExit, "118"):
                    report.check_fps(args)
