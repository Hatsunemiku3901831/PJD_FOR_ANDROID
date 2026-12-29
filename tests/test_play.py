"""假 adb 只在内存中响应命令。虚拟时间推进到各个看门狗的期限。"""

import argparse
import io
import json
import math
import re
import shlex
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from pjd import phone, play, play_device
from pjd.play_device import GAME, PACKAGE
from tests.test_memory import SAMPLE

SONG = play.Song(135, "Hard", 30)
RESULT = ("[dm] 45.0s [play] result pv=135 difficulty=2 edition=0 grade=0 notes=5 "
          "cool=5 fine=0 safe=0 sad=0 worst=0 combo=5 score=900 achievement=555 kinds=10f")
SELECT = "[play] order 135,-2\n[play] select pv=135 difficulty=2 edition=0 index=0 total=2 sort=0\n"
FRAMES = ("[dm] 21.0s [vk] replay up to present 1200: draws 9; presents shown 1195, no image 5\n"
          "[dm] 31.0s [vk] replay up to present 1800: draws 9; presents shown 1795, no image 5\n"
          "[dm] 31.2s [longframe] frame 1800 (31.0 s) whole frame 21.5 ms, GPU 10.5 ms\n"
          "[dm] 45.2s [longframe] frame 2600 (44.9 s) whole frame 22.5 ms, GPU 10.5 ms\n"
          "[dm] 45.3s [longframe] frame 2601 (45.1 s) whole frame 51.5 ms, GPU 10.5 ms\n")


class FakeAdb:
    def __init__(self, fault):
        self.fault = fault
        self.now = 0.
        self.running = False
        self.calls = []
        self.presses = []
        self.samples = []
        self.log = ""
        self.disconnect = False
        self.finished = False
        self.read_hashes = 0
        self.launches = 0
        self.hot_until = -1
        self.sleep_at = None
        self.started = 123
        self.extreme = False
        self.offset = 0
        self.open_at = None

    def run(self, command, *, capture_output, timeout):
        assert command[:3] == ["fake-adb", "-s", "test-serial"]
        kind, cmd = command[3:]
        assert capture_output and timeout > 0 and kind in ("shell", "exec-out")
        self.calls.append(cmd)
        if self.disconnect:
            self.now += timeout
            raise subprocess.TimeoutExpired(command, timeout)
        value = self.answer(cmd)
        data = value if isinstance(value, bytes) else value.encode()
        return subprocess.CompletedProcess(command, 0, data, b"")

    def sleep(self, step):
        assert 0 < step <= 15
        self.now += step

    def answer(self, cmd):
        if cmd.startswith(f"run-as {PACKAGE} sh -c ") and "play.ctl" in cmd:
            cmd = shlex.split(cmd)[-1]
            assert cmd.endswith(" >> files/test/play.ctl")
        if cmd == play_device.THERMAL:
            if self.open_at is not None and 18 <= self.now < 39:
                if self.fault == "boot-battery":
                    return "temperature: 420\nThermal Status: 1"
                return "temperature: 370\nThermal Status: 3"
            if self.fault == "warm":
                return "temperature: 380\nThermal Status: 2"
            if self.fault == "warm-battery":
                return "temperature: 381\nThermal Status: 1"
            return "temperature: 350\nThermal Status: " + ("3" if self.fault == "hot" or self.now < self.hot_until else "0")
        if cmd.startswith("input keyevent "):
            if "KEYCODE_SLEEP" in cmd:
                self.sleep_at = self.now
            if "KEYCODE_WAKEUP" in cmd and self.sleep_at is not None:
                if self.open_at is not None:
                    self.open_at += self.now - self.sleep_at
                if self.running and self.phase == "演奏":
                    self.begin += self.now - self.sleep_at
                self.sleep_at = None
                if self.fault in ("new-start", "boot-restarted"):
                    self.started += 1
                if self.fault == "new-pid":
                    self.running = False
            return ""
        if cmd.startswith("dumpsys power"):
            return "mWakefulness=Awake\nshowing=false\n"
        if "sha256sum" in cmd:
            self.read_hashes += 1
            value = "0" if self.fault == "changed" and self.read_hashes == 2 else "1"
            return value * 64 + "  save/synthetic.bin\ncomplete\n"
        if cmd == f"pidof {PACKAGE}:work":
            return ""
        if cmd == f"pidof {GAME}":
            return "17\n" if self.running else ""
        if cmd.startswith("am start "):
            token = re.search(r"--el id (\d+)", cmd)[1]
            if "--es op exit" in cmd:
                assert "--el started 123" in cmd
                self.running = False
                self.reply = token + "\n退出测试"
            else:
                assert "--es op play" in cmd
                self.launches += 1
                mode = re.search("--es autoplay (\\w+)", cmd)[1]
                delay = re.search("--ei delay_ms (\\d+)", cmd)[1]
                self.mode, self.delay = mode, delay
                self.offset = 0
                self.running = True
                self.reply = token + "\n启动测试"
                self.phase = "开场"
                self.state = "starting"
                self.log = (f"[play] session autoplay={mode} delay={delay} test=1 isolated=1 pid=17\n"
                            "[vk] [memory] lazy=2 image_blocks=0 compact=1 sets=512\n"
                            "fs mount savedata: /data/files/test/save.work (transactional)\n"
                            "[movie] Stop\n[movie] AVC: output active\n")
                if self.fault == "wrong-memory":
                    self.log = self.log.replace("lazy=2", "lazy=0")
                if self.fault.startswith("boot-"):
                    self.open_at = self.now + 20
                    marker = "[vk] [memory]" if self.fault == "boot-memory" else "[movie] Stop"
                    self.log, _, tail = self.log.partition(marker)
                    self.boot_events = marker + tail
            return "Starting: Intent\n"
        if "files/test/probe" in cmd:
            return self.reply
        if cmd == "stat -c %s " + play_device.LOG:
            self.offset = len(self.log)
            return str(self.offset)
        if cmd.startswith("printf ") and cmd.endswith("play.ctl"):
            self.mode = re.search(r"PJD_AUTOPLAY=(\w+)", cmd)[1]
            self.delay = re.search(r"PJD_DELAY_MS=(\d+)", cmd)[1]
            self.log += f"DM_CTL: env PJD_AUTOPLAY={self.mode}\nDM_CTL: env PJD_DELAY_MS={self.delay}\n"
            return ""
        if cmd.startswith("echo pid="):
            if self.open_at is not None and self.now >= self.open_at:
                self.log += self.boot_events
                self.open_at = None
            if self.fault == "gone":
                self.running = False
                return "pid=\n"
            if self.fault == "disconnect":
                self.disconnect = True
                return "pid=17\nstarting\t17\t123\ttest\n"
            if self.phase == "教学加载" and self.now >= self.begin:
                self.phase, self.state = "教学", "playing"
                self.log += "[play] controls autoplay=judge delay=0\n[dm] 9.0s [play] begin\n"
            if self.phase == "前奏" and self.now >= self.begin:
                self.phase, self.state = "演奏", "playing"
                self.log += "[play] controls autoplay=judge delay=0\n[dm] 20.0s [play] begin\n"
            if self.phase == "演奏" and self.now >= self.begin + 4 and self.fault != "never-finish":
                result = RESULT.replace("difficulty=2", "difficulty=3") if self.extreme else RESULT
                if self.mode == "off" or self.delay == "60":
                    result = result.replace("cool=5 fine=0", "cool=1 fine=4")
                self.log += FRAMES + result + "\n[dm] 47.0s [nvn] on-screen up to frame 3000: measured\n"
                self.phase = "结算"
                self.pages = 0
                if self.fault == "hot-result":
                    self.hot_until = self.now + 20
                if self.fault == "miss-result":
                    self.now += 1.2
            return f"pid={17 if self.running else 19}\n{self.state}\t17\t{self.started}\ttest\n{self.log[self.offset:]}"
        if cmd.startswith("echo '") and cmd.endswith("play.ctl"):
            key = cmd.split("'")[1].split("~")[0]
            self.presses.append(key)
            self.log += "DM_CTL: press key\n[input] sample ns=123 buttons=0x0 axes=0,0,0,0\n"
            if self.fault == "missing":
                return ""
            if self.phase == "开场":
                assert key == "Plus"
                self.log += "[movie] Stop\n"
                self.phase = "标题"
            elif self.phase == "标题":
                assert key == "A"
                self.state = "menu"
                self.log += "save commit #1: /data/files/test/save.work swapped atomically\n"
                self.phase = "菜单"
                if self.fault.startswith("fresh-"):
                    self.log += "save commit #2: test\nsave commit #3: test\n"
                    self.confirmed = 0
            elif self.phase == "菜单":
                if self.fault == "tutorial" and key != "Plus":
                    return ""
                if self.fault.startswith("fresh-") and self.fault != "fresh-direct":
                    self.confirmed += key == "A"
                    if self.confirmed == 5 and self.fault != "fresh-no-event":
                        self.phase, self.begin = "教学加载", self.now + 18
                    return ""
                self.phase = "选曲"
                self.log += SELECT
            elif self.phase == "教学":
                if key == "Plus" and self.fault != "fresh-stuck":
                    self.log += "[scores] commit official=12345678\n[play] return\n" + SELECT
                    self.phase, self.state = "选曲", "menu"
            elif self.phase == "选曲":
                if key == "Right":
                    if self.fault == "wrap" and not self.finished:
                        self.log += SELECT.replace("difficulty=2", "difficulty=0")
                        return ""
                    self.log += SELECT.replace("difficulty=2", "difficulty=3").replace(
                        "135", "135" if self.finished else "90")
                    self.extreme = self.finished
                else:
                    assert key == "A"
                    if self.fault in ("late-begin", "no-begin", "fresh-no-begin"):
                        self.phase = "前奏"
                        self.begin = self.now + (25 if self.fault == "late-begin" else 300)
                        self.at_loading = len(self.presses)
                        return ""
                    self.phase = "演奏"
                    self.begin = self.now
                    self.state = "playing"
                    mode = "off" if self.fault == "fresh-wrong-mode" else self.mode
                    self.log += f"[play] controls autoplay={mode} delay={self.delay}\n"
                    self.log += "[dm] 20.0s [play] begin\n"
            elif self.phase == "结算":
                if self.fault in ("result-menu", "rewards"):
                    if self.fault == "rewards" and self.pages < 2:
                        if key == "A":
                            self.pages += 1
                        return ""
                    if self.fault == "rewards" and key == "Down":
                        return ""
                    assert key == "A"
                    self.phase = "重开"
                    return ""
                self.log += "[play] return\n" + SELECT
                self.phase = "选曲"
                self.state = "menu"
                self.finished = True
            elif self.phase == "重开":
                if key == "A":
                    self.log += "[play] begin\n"
                    self.phase = "误重开"
                else:
                    assert key == "Down"
                    self.phase = "返回项"
            elif self.phase == "返回项":
                assert key == "A"
                self.log += "[play] return\n" + SELECT
                self.phase = "选曲"
                self.state = "menu"
                self.finished = True
            return ""
        if cmd.startswith("p=$(pidof "):
            self.samples.append(self.now)
            if self.phase == "演奏" and (self.fault == "heat-twice" or (
                    self.fault == "heat-once" and self.launches == 1)):
                self.hot_until = self.now + 21
                return SAMPLE.replace("Thermal Status: 1", "Thermal Status: 3").replace("1062", "5062")
            return SAMPLE
        if cmd == play_device.FOCUS:
            return "test/.GameActivity" if self.running else ""
        if cmd == "screencap -p":
            return b"\x89PNG\r\n\x1a\nfake"
        if cmd == "cat " + play_device.LOG or cmd.startswith("tail -c +"):
            return self.log[self.offset:]
        if "/proc/17/task/*/stat" in cmd:
            return "17 (game) S 1\n"
        if cmd == f"am force-stop {PACKAGE}":
            self.running = False
            return ""
        if cmd == f"run-as {PACKAGE} cat files/test/session":
            return "clean\t17\t123\ttest\n"
        raise AssertionError(cmd)


class Watchdog(unittest.TestCase):
    def execute(self, fault="", *, initial=False, end=math.inf, song=SONG):
        fake = self.fake = FakeAdb(fault)
        fake.running = initial
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name) / "case"
        target = phone.Phone("fake-adb", "test-serial", None)
        with patch("subprocess.run", fake.run), patch("time.sleep", fake.sleep), patch(
                "time.monotonic", lambda: fake.now):
            result = play.play_one(target, self.folder, song, {}, end)
        self.assertEqual(result, json.loads((self.folder / "result.json").read_text("utf-8")))
        self.folder = self.folder / "first"
        self.assertFalse(any("input tap" in cmd or "[movie] Start" in cmd for cmd in fake.calls))
        self.assertFalse(any("/ctl.txt" in cmd or "env.txt" in cmd or "ctl-memory" in cmd for cmd in fake.calls))
        return result

    def test_event_never_comes(self):
        data = self.execute("missing")
        self.assertIn("5 次", data["failure"])
        self.assertEqual(len(self.fake.presses), 5)
        self.assertLess(self.fake.now, 15)
        self.assertIsNone(data["score"])
        self.assertIsNone(data["peak_mib"])
        for name in ("log.txt", "failure.png", "threads.txt"):
            self.assertTrue((self.folder / name).is_file())
        calls = self.fake.calls
        proof = [next(i for i, cmd in enumerate(calls) if phrase in cmd)
                 for phrase in ("cat " + play_device.LOG, "screencap -p", "/proc/17/task", "am force-stop")]
        self.assertEqual(proof, sorted(proof))

    def test_game_disappears(self):
        data = self.execute("gone")
        self.assertIn("进程中途退出", data["failure"])
        self.assertTrue((self.folder / "log.txt").exists())
        self.assertTrue(any("线程状态" in x for x in data["evidence_errors"]))
        self.assertLess(self.fake.now, 20)

    def test_adb_disconnect_has_independent_evidence_deadlines(self):
        data = self.execute("disconnect")
        self.assertIn("超时", data["failure"])
        for item in ("日志", "截图", "线程状态", "停止测试"):
            self.assertTrue(any(item in x for x in data["evidence_errors"]))
        self.assertLess(self.fake.now, 40)

    def test_overheated_for_thirty_minutes(self):
        data = self.execute("hot")
        self.assertIn("散热", data["failure"])
        self.assertEqual(self.fake.now, 1800)
        self.assertIn("input keyevent KEYCODE_SLEEP", self.fake.calls)
        self.assertTrue(any("KEYCODE_WAKEUP" in cmd for cmd in self.fake.calls))
        self.assertEqual(data["thermal"], 3)
        self.assertFalse(any(cmd.startswith("am start ") for cmd in self.fake.calls))
        self.assertIn("熄屏候温", (self.folder / "steps.jsonl").read_text("utf-8"))

    def test_cool_down_allows_level_two_only_after_full_wait(self):
        data = self.execute("warm", end=8)
        self.assertIsNone(data["failure"])
        self.assertEqual((data["wall_s"], data["effective_s"], data["cooling_s"]), (1804, 4, 1800))
        self.assertEqual((data["start_battery_c"], data["start_thermal"]), (38, 2))
        self.assertEqual(data["cooling_count"], 1)
        self.assertEqual(self.fake.samples, [1800, 1801, 1802, 1803])
        too_hot = self.execute("warm-battery", end=8)
        self.assertTrue(too_hot["stop_segment"])
        self.assertEqual(self.fake.launches, 0)
        self.assertEqual(self.fake.now, 1800)

    def test_wrong_memory_baseline_stops_before_press(self):
        data = self.execute("wrong-memory")
        self.assertTrue(data["stop_segment"])
        self.assertIn("lazy=0", data["failure"])
        self.assertFalse(self.fake.presses)
        self.assertFalse(self.fake.running)

    def test_boot_heat_before_first_selection_resumes_the_original_session(self):
        for fault in ("boot-hot", "boot-battery", "boot-memory"):
            with self.subTest(fault=fault):
                data = self.execute(fault, end=26)
                self.assertIsNone(data["failure"])
                self.assertEqual((data["pid"], data["started"], self.fake.launches), (17, 123, 1))
                self.assertEqual((data["cooling_s"], data["cooling_count"]), (30, 1))
                self.assertEqual(data["cooling"][0]["phase"], "启动")
                self.assertAlmostEqual(data["effective_s"], 24, delta=.25)
                calls = self.fake.calls
                self.assertLess(calls.index("input keyevent KEYCODE_SLEEP"),
                                next(i for i, command in enumerate(calls) if "Plus~" in command))
                self.assertEqual(calls.count("input keyevent KEYCODE_SLEEP"), 1)
                self.assertFalse(data.get("heat_interrupted"))

    def test_boot_heat_does_not_attach_to_a_restarted_session(self):
        data = self.execute("boot-restarted")
        self.assertTrue(data["stop_segment"])
        self.assertIn("会话已切换", data["failure"])
        self.assertFalse(self.fake.presses)
        self.assertEqual(self.fake.launches, 1)

    def test_replaced_session_is_not_stopped(self):
        self.execute("boot-restarted")
        self.assertEqual(self.fake.started, 124)
        self.assertNotIn(f"am force-stop {PACKAGE}", self.fake.calls)
        self.assertTrue(self.fake.running)

    def test_heat_interruption_restarts_once_without_merging(self):
        data = self.execute("heat-once")
        self.assertIsNone(data["failure"])
        self.assertEqual(data["attempts"], ["first", "retry"])
        self.assertEqual(self.fake.launches, 2)
        interrupted = json.loads((self.folder / "result.json").read_text("utf-8"))
        self.assertTrue(interrupted["heat_interrupted"])
        self.assertIn("热中断", interrupted["failure"])
        self.assertGreater(interrupted["peak_mib"], data["peak_mib"])
        self.assertEqual(data["samples"], 4)
        self.assertEqual(data["cooling_s"], 30)
        self.assertEqual(data["total"]["effective_s"], 5)
        self.assertEqual(data["total"]["wall_s"], 35)
        self.assertTrue((self.folder / "failure.png").exists())
        self.assertTrue((self.folder.parent / "retry/result.png").exists())
        twice = self.execute("heat-twice")
        self.assertEqual(self.fake.launches, 2)
        self.assertTrue(twice["heat_interrupted"])
        self.assertFalse(twice.get("stop_segment"))
        self.assertIn("热中断", twice["failure"])

    def test_retained_process_cooling_checks_pid_and_launch_time(self):
        for fault in ("new-pid", "new-start", ""):
            with self.subTest(fault=fault), tempfile.TemporaryDirectory() as folder:
                fake = FakeAdb(fault)
                target = phone.Phone("fake-adb", "test-serial", None)
                game = play_device.Game(target, Path(folder), {}, 8, keep_process=True)
                with patch("subprocess.run", fake.run), patch("time.sleep", fake.sleep), patch(
                        "time.monotonic", lambda: fake.now), target.stage("外层", 10), target.stage("本段", 6):
                    game.launch("judge", 0)
                    game.enter()
                    fake.hot_until = 21
                    if fault:
                        with self.assertRaisesRegex(play_device.StopSegment, "本轮作废"):
                            game.cool()
                    else:
                        game.cool()
                        self.assertEqual((game.pid, game.started), (17, 123))
                        self.assertEqual(game.now(), 0)
                        self.assertEqual(target._budget(30), 6)
                        self.assertEqual(len(game.data["cooling"]), 1)
                    self.assertEqual(fake.now, 30)

    def test_unlock_first_then_read_new_extreme_page(self):
        row = self.execute(song=play.Song(135, "Extreme", 30))
        self.assertIsNone(row["failure"])
        self.assertEqual(row["attempts"], ["first", "unlock", "unlocked"])
        self.assertEqual(self.fake.launches, 3)
        self.assertEqual(row["difficulty"], "Extreme")
        unlock = json.loads((self.folder.parent / "unlock/result.json").read_text("utf-8"))
        self.assertEqual((unlock["difficulty"], unlock["mode"]), ("Hard", "judge"))
        wrap = self.execute("wrap", song=play.Song(135, "Extreme", 30))
        self.assertEqual(wrap["attempts"], ["first", "unlock", "unlocked"])
        self.assertIsNone(wrap["failure"])

    def test_new_save_tutorial_is_skipped_only_when_selection_missing(self):
        data = self.execute("tutorial")
        self.assertIsNone(data["failure"])
        self.assertTrue(any("Plus~1.40" in cmd for cmd in self.fake.calls))

    def test_first_play_excludes_tutorial_but_preserves_source(self):
        data = self.execute("fresh-tutorial")
        self.assertIsNone(data["failure"])
        self.assertEqual((self.fake.confirmed, data["begin_s"], data["score"]), (5, 20, 900))
        self.assertEqual(self.fake.presses, ["Plus", "A"] + ["A"] * 5 + ["Plus", "A", "A"])
        raw = (self.folder / "log.txt").read_text("utf-8")
        self.assertEqual(raw.count("[play] begin"), 2)
        self.assertIn("[scores] commit official=12345678", raw)

    def test_first_menu_can_skip_tutorial_or_run_out_of_events(self):
        data = self.execute("fresh-direct")
        self.assertIsNone(data["failure"])
        self.assertEqual(self.fake.presses.count("Plus"), 1)
        for case in ("fresh-no-event", "fresh-stuck"):
            with self.subTest(case):
                data = self.execute(case)
                self.assertIn("5 次", data["failure"])
                self.assertEqual(self.fake.confirmed, 5)
                self.assertLessEqual(self.fake.presses.count("Plus"), 6)
                self.assertFalse(self.fake.samples)

    def test_tutorial_cannot_supply_missing_begin_or_control_mode(self):
        self.assertIn("首次判定", self.execute("fresh-no-begin")["failure"])
        self.assertIn("模式或延迟不符", self.execute("fresh-wrong-mode")["failure"])

    def test_total_deadline_stops_sample_loop(self):
        data = self.execute("never-finish", end=8)
        self.assertIn("超时", data["failure"])
        self.assertEqual(self.fake.now, 8)
        self.assertGreater(data["samples"], 0)
        self.assertFalse(self.fake.running)
        self.assertTrue((self.folder / "threads.txt").exists())

    def test_intro_can_outlast_the_last_key_without_an_extra_press(self):
        data = self.execute("late-begin")
        self.assertIsNone(data["failure"])
        self.assertEqual(len(self.fake.presses) - self.fake.at_loading, 5)  # 余四次确认和一次结算
        self.assertEqual(self.fake.samples, list(range(29)))
        missing = self.execute("no-begin")
        self.assertIn("首次判定", missing["failure"])
        self.assertEqual(len(self.fake.presses) - self.fake.at_loading, 4)
        self.assertLess(self.fake.now, 50)
        self.assertTrue((self.folder / "threads.txt").exists())

    def test_result_does_not_hide_a_missing_second(self):
        data = self.execute("miss-result")
        self.assertIn("错过第 4 秒", data["failure"] or "")
        self.assertEqual(self.fake.samples, [0, 1, 2, 3])
        self.assertTrue((self.folder / "threads.txt").is_file())

    def test_cool_after_result_before_pressing_return(self):
        data = self.execute("hot-result")
        self.assertIsNone(data["failure"])
        self.assertEqual((data["cooling_count"], data["cooling_s"]), (1, 30))
        self.assertEqual(data["cooling"][0]["phase"], "结算")
        self.assertEqual(self.fake.launches, 1)
        self.assertEqual(self.fake.samples, [0, 1, 2, 3])
        self.assertLess(self.fake.calls.index("input keyevent KEYCODE_SLEEP"), self.fake.calls.index("screencap -p"))

    def test_result_menu_defaults_to_restart(self):
        data = self.execute("result-menu")
        self.assertIsNone(data["failure"])
        self.assertEqual(self.fake.presses[-3:], ["A", "Down", "A"])
        self.assertEqual(self.fake.log.count("[play] begin"), 1)
        self.assertEqual(self.fake.log.count("[play] return"), 1)

    def test_result_with_two_reward_pages(self):
        data = self.execute("rewards")
        self.assertIsNone(data["failure"])
        self.assertEqual(self.fake.presses[-7:], ["A", "Down", "A", "Down", "A", "Down", "A"])
        self.assertEqual(self.fake.log.count("[play] return"), 1)
        self.assertEqual(self.fake.log.count("[play] begin"), 1)

    def test_complete_run(self):
        data = self.execute()
        self.assertIsNone(data["failure"])
        self.assertEqual((data["notes"], data["score"], data["combo"]), (5, 900, 5))
        self.assertEqual((data["fps"], data["long_frames"], data["longest_ms"]), (60, 2, 22.5))
        self.assertEqual(self.fake.samples, [0, 1, 2, 3])
        self.assertEqual(data["peak"]["dmabuf_kib"], 128)
        self.assertEqual(data["samples"], 4)
        self.assertEqual(data["player_before"], data["player_after"])
        self.assertFalse(any("force-stop" in cmd for cmd in self.fake.calls))
        self.assertTrue((self.folder / "result.png").exists())
        self.assertFalse(self.fake.running)

    def test_preexisting_session_untouched(self):
        data = self.execute(initial=True)
        self.assertIn("已有游戏", data["failure"])
        self.assertFalse(any(cmd.startswith(("am ", "input ")) for cmd in self.fake.calls))
        self.assertTrue(self.fake.running)

    def test_input_group_keeps_session_but_not_previous_events(self):
        self.input_group(warm=False)

    def test_next_input_song_starts_only_after_cooling(self):
        self.input_group(warm=True)

    def input_group(self, *, warm):
        with tempfile.TemporaryDirectory() as tmp:
            fake, group = FakeAdb(""), play.Group()
            target = phone.Phone("fake-adb", "test-serial", None)
            rows = []
            with patch("subprocess.run", fake.run), patch("time.sleep", fake.sleep), patch(
                    "time.monotonic", lambda: fake.now):
                for n, (mode, delay) in enumerate((("input", 0), ("input", 60), ("input", 0), ("off", 0))):
                    group.last = n == 3
                    fake.fault = "warm" if warm and n == 1 else ""
                    song = play.Song(135, "Hard", 30, mode=mode, delay_ms=delay)
                    folder = Path(tmp) / str(n)
                    data = play.play_one(target, folder, song, {}, 900, group)
                    self.assertIsNone(data["failure"])
                    self.assertEqual((data["pid"], data["started"]), (17, 123))
                    log = (folder / "first/log.txt").read_text("utf-8")
                    self.assertEqual(log.count("[play] begin"), 1)
                    self.assertEqual(log.count("[play] result "), 1)
                    if delay:
                        if warm:
                            self.assertEqual((data["cooling_count"], data["cooling_s"]), (1, 1800))
                            self.assertEqual((data["start_battery_c"], data["start_thermal"]), (38, 2))
                            self.assertEqual(data["cooling"][0]["phase"], "选曲")
                        play.compare_delay(data, rows)
                        self.assertEqual(data["cool_reduction"], 4)
                    if mode == "off":
                        self.assertFalse(data["all_cool"])
                    rows.append(data)
            self.assertEqual(fake.launches, 1)
            self.assertFalse(fake.running)

    def batch(self, fake, seconds=30):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = argparse.Namespace(profile=root, logs=root)
            modes = (("input", 0), ("input", 60), ("input", 0), ("off", 0))
            rows = [f"1\t135\tHard\t{mode}\t{delay}\t{seconds}\t自制\n" for mode, delay in modes]
            (root / "play-input.tsv").write_text("stage\tpv\tdifficulty\tmode\tdelay_ms\tseconds\treason\n" + "".join(rows),
                                                encoding="utf-8")
            (root / "play-check.tsv").write_text("pv\tdifficulty\tnotes\tscore\tmax_mib\n", encoding="utf-8")
            args = argparse.Namespace(card="B8", stage=1, inputs=True, first=1, last=None, frames=None)
            target = phone.Phone("fake-adb", "test-serial", None)
            with (patch.object(play.config, "load", return_value=cfg), patch.object(play, "verified_target", return_value=target),
                  patch("subprocess.run", fake.run), patch("time.sleep", fake.sleep), patch("time.monotonic", lambda: fake.now),
                  redirect_stdout(io.StringIO())):
                try:
                    play.run(args)
                    status = 0
                except SystemExit as error:
                    status = error.code
            summary, = root.glob("B8/*/result.json")
            return status, json.loads(summary.read_text("utf-8"))

    def test_stage_counts_each_cooling_and_restart(self):
        class Restart(FakeAdb):
            def answer(self, cmd):
                if "--es op play" in cmd:
                    self.started = 122 + self.launches  # 重启仍报告 PID 17，第二次启动时间为 123。
                return super().answer(cmd)

        fake = Restart("heat-once")
        fake.hot_until = 21
        status, result = self.batch(fake)
        self.assertEqual((status, fake.launches, result["cooling_s"]), (0, 2, 60))
        first = result["songs"][0]
        self.assertEqual((first["attempts"], first["cooling_count"], first["samples"]), (["first", "retry"], 1, 4))
        self.assertEqual((result["cooling_count"], result["same_process"]), (2, False))
        unlocked = self.execute("hot-result", song=play.Song(135, "Extreme", 30))
        self.assertEqual((unlocked["cooling_count"], unlocked["total"]["cooling_count"]), (1, 2))

    def test_final_player_check_cannot_pass_after_the_deadline(self):
        class LastCheck(FakeAdb):
            def answer(self, cmd):
                if cmd == f"run-as {PACKAGE} cat files/test/session":
                    self.now += 3.9
                if "sha256sum" in cmd and self.read_hashes == 7:
                    self.now += .1004
                was = getattr(self, "phase", "")
                result = super().answer(cmd)
                if was == "选曲" and self.phase == "演奏":
                    self.begin += 220  # 假设备再过 4 秒给结算，四场共 896 秒。
                return result

        fake = LastCheck("")
        status, result = self.batch(fake, 224)
        self.assertAlmostEqual(fake.now, 900.0004)
        self.assertEqual((result["effective_s"], fake.read_hashes), (900, 8))
        self.assertEqual(status, 1)
        self.assertIn("超时", result["songs"][-1]["failure"])
        self.assertTrue(result["songs"][-1]["stop_segment"])

    def test_player_hash_difference_cannot_pass(self):
        data = self.execute("changed")
        self.assertTrue(data["stop_segment"])
        self.assertIn("摘要发生变化", data["failure"])


class PlayRules(unittest.TestCase):
    def test_parse_result_only_for_the_selected_song(self):
        row = play.result_fields(RESULT, SONG)
        self.assertEqual(row["kinds"], 0x10f)
        self.assertTrue(row["all_cool"])
        for bad in (RESULT.replace("score=", "x="), RESULT.replace("135", "136"), RESULT.replace("difficulty=2",
                                                                                                 "difficulty=3")):
            with self.assertRaises(ValueError):
                play.result_fields(bad, SONG)

    def test_modes_have_different_requirements(self):
        data = dict(play.result_fields(RESULT, SONG), mode="judge", delay_ms=0)
        play.verdict(data, {(135, "Hard"): play.Benchmark(5, 900)})
        with self.assertRaisesRegex(ValueError, "分数"):
            play.verdict(data, {(135, "Hard"): play.Benchmark(5, 901)})
        data["mode"] = "off"
        with self.assertRaisesRegex(ValueError, "仍是全"):
            play.verdict(data, {})
        data.update(mode="input", notes=100, cool=95, fine=5, all_cool=False)
        play.verdict(data, {})
        with self.assertRaisesRegex(ValueError, "输入模式"):
            play.verdict(dict(data, cool=94), {})
        with self.assertRaisesRegex(ValueError, "输入模式"):
            play.verdict(dict(data, worst=1), {})
        play.verdict(dict(data, delay_ms=60, cool=3), {})

    def test_peak_limit_is_strict_and_checked_before_rounding(self):
        data = dict(play.result_fields(RESULT, SONG), mode="judge", delay_ms=0)
        score = {(135, "Hard"): play.Benchmark(5, 900, 2560)}
        play.verdict(dict(data, peak={"corrected_kib": 2560 * 1024 - 1}), score)
        with self.assertRaisesRegex(ValueError, "全程内存峰值"):
            play.verdict(dict(data, peak={"corrected_kib": 2560 * 1024}), score)

    def test_frame_windows_crossing_pause_do_not_count(self):
        log = (FRAMES + "[dm] 33.0s graphics suspended\n[dm] 33.2s audio suspended\n"
               "[dm] 132.7s audio resumed\n[dm] 133.0s graphics resumed\n"
               "[dm] 140.0s [vk] replay up to present 2400: draws 9; presents shown 2395, no image 5\n"
               "[dm] 150.0s [vk] replay up to present 3000: draws 9; presents shown 2995, no image 5\n")
        data = play.frame_window(log, 20., 160.)
        self.assertEqual((data["fps"], data["counted_s"], data["long_frames"]), (60., 20., 1))
        self.assertEqual(data["pauses"], [(33., 133.)])

    def test_selection_order_and_direction(self):
        self.assertEqual(play_device.position(SELECT)[1]["pv"], 135)
        self.assertEqual(play_device.distance([7, 2, 1, 3], 0, 3), -1)
        self.assertEqual(play_device.distance([7, 2, 1, 3], 3, 2), 2)
        for broken in ("", SELECT.replace("total=2", "total=1"), SELECT.replace("pv=135", "pv=5")):
            with self.assertRaises(ValueError):
                play_device.position(broken)

    def test_playlist_range_and_single_duration(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "accept.tsv").write_text("stage\tpv\tdifficulty\treason\tseconds\n1\t135\tHard\t自制\t30\n"
                                            "1\t136\tNormal\t自制\t22.4\n", "utf-8")
            parser = argparse.ArgumentParser()
            play.commands(parser.add_subparsers())
            args = parser.parse_args(["accept", "1", "--card", "B8", "--first", "2"])
            self.assertEqual(play.playlist(args, root)[0], (2, play.Song(136, "Normal", 22.4, "自制")))
            args = parser.parse_args(["play", "135", "Extreme", "--card", "B8", "--mode", "judge"])
            self.assertEqual(play.playlist(args, root)[0][1].seconds, 30)
            args.card = "../work"
            with self.assertRaisesRegex(ValueError, "卡号"):
                play.playlist(args, root)
