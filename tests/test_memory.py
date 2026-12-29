"""自制进程和文件描述符样本，不访问手机。"""

import csv
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from pjd import memory, work_verify
from pjd.apk import PACKAGE
from tools import build

MEMINFO = f"""Uptime: 42001 Realtime: 42113
** MEMINFO in pid 17 [{PACKAGE}:game] **
                  Pss Private Private SwapPss Rss Heap Heap Heap
                Total Dirty Clean Dirty Total Size Alloc Free
     Native Heap  990   800  150  15  1030  1024  910 114
       .apk mmap  129    12   11   0   214
       GL mtrack  210   210    0   0   210
      EGL mtrack   40    40    0   0    40
           TOTAL 1369  1062  161  15  1494  1024  910 114
 App Summary
       TOTAL PSS: 1369 TOTAL RSS: 1494 TOTAL SWAP PSS: 15
"""
BUFFER = "pos:\t0\nino:\t51\nsize:\t65536\nexp_name:\tqcom,system\n"
FDINFO = ("pos:\t0\nino:\t45\nsize:\t131072\n" + BUFFER * 2 + BUFFER.replace("51", "52")
          + "pos:\t0\nino:\t53\nsize:\t8192\nexp_name:\tother\n")
SAMPLE = f"""pid-before: 17
{MEMINFO}  temperature: 376
Thermal Status: 1
mCurrentFocus=Window{{b123 u0 {PACKAGE}/{PACKAGE}.GameActivity}}
[dm] 12.120s [vk] replay up to present 600: draws 9; presents shown 595, no image 5
VmRSS: 1244 kB
RssAnon: 820 kB
RssFile: 420 kB
RssShmem: 4 kB
VmSwap: 80 kB
---FDINFO---
{FDINFO}pid-after: 17
"""


class MemoryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.logs = Path(tmp.name)
        self.target = Mock()

    def test_categories_and_single_charge_per_inode(self):
        row = memory.parse(SAMPLE, 4, 17)
        self.assertEqual((row["second"], row["pid"], row["uptime_ms"]), (4, 17, 42001))
        self.assertEqual((row["private_dirty_kib"], row["swap_pss_kib"], row["total_kib"]), (1062, 15, 1077))
        self.assertEqual(row["category_Native Heap_kib"], 815)
        self.assertEqual(row["category_GL mtrack_kib"], 210)
        self.assertEqual(row["category_EGL mtrack_kib"], 40)
        self.assertEqual(row["category_.apk mmap_kib"], 12)
        self.assertEqual(row["rss_file_kib"], 420)
        self.assertEqual((row["dmabuf_kib"], row["corrected_kib"]), (128, 1205))
        self.assertEqual(row["exporter_other_kib"], 8)
        self.assertEqual((row["battery_c"], row["thermal"], row["screen"]), (37.6, 1, "GameActivity"))
        self.assertEqual(work_verify.memory(MEMINFO, FDINFO), dict(dirty=1062, clean=161, swap=15,
                                                                  buffers=128, total=1205))

    def test_missing_and_inconsistent_values(self):
        for name in ("TOTAL 1369", "SwapPss", "Clean Dirty", "Uptime:", "MEMINFO", "VmRSS:", "RssAnon:",
                     "RssFile:", "RssShmem:", "VmSwap:", "temperature:", "Thermal Status:", "mCurrentFocus=",
                     "presents shown", "---FDINFO---", "qcom,system", "size:\t65536", "ino:\t51", "pid-after:"):
            with self.subTest(field=name), self.assertRaisesRegex(ValueError, "第 13 秒"):
                memory.parse(SAMPLE.replace(name, "?"), 13, 17)
        for raw in [SAMPLE.replace("1062", ""), SAMPLE.replace("65536", "131072", 1),
                    SAMPLE.replace(FDINFO, "cat: permission denied\n")]:
            with self.assertRaisesRegex(ValueError, "第 3 秒"):
                memory.parse(raw, 3, 17)

    def test_system_only_query_keeps_total_and_breakdown(self):
        # --local 仍报告全部分项，只有应用回填的堆容量三列为零。
        local = SAMPLE.replace("1024  910 114", "0  0 0")
        self.assertNotEqual(local, SAMPLE)
        self.assertEqual(memory.parse(local, 0, 17), memory.parse(SAMPLE, 0, 17))

    def test_game_pid_at_both_boundaries(self):
        for token in ["pid-before: 17", "pid-after: 17", "in pid 17"]:
            with self.subTest(token=token), self.assertRaisesRegex(ValueError, "PID"):
                memory.parse(SAMPLE.replace(token, token.replace("17", "21")), 3, 17)
        with self.assertRaises(ValueError):
            memory.parse(SAMPLE.replace(":game", ":work"), 0, 17)
        self.target.shell.side_effect = ["17\n", SAMPLE, SAMPLE.replace("pid-after: 17", "pid-after: 35")]
        probe = memory.Recorder(self.target, self.logs)
        probe.take(0, "加载")
        with self.assertRaisesRegex(ValueError, "第 1 秒.*PID"):
            probe.take(1, "演奏")
        self.assertIn("pid-after: 35", (self.logs / "00001.log").read_text("utf-8"))
        self.assertEqual(len((self.logs / "samples.jsonl").read_text("utf-8").splitlines()), 1)

    def test_fixed_ticks_and_archives(self):
        latest = SAMPLE.replace("12.120", "22.120").replace("600:", "1200:").replace("595,", "1192,")
        latest = latest.replace("1062", "2086").replace("Native Heap", "Unknown")
        now, starts = [100.0], []

        def read(command, **kwargs):
            starts.append(round(now[0], 3))
            now[0] += 0.37
            return latest if len(starts) == 3 else SAMPLE

        self.target.shell.side_effect = read
        probe = memory.Recorder(self.target, self.logs, 17)
        with patch.object(memory.time, "monotonic", side_effect=lambda: now[0]), \
                patch.object(memory.time, "sleep", side_effect=lambda delay: now.__setitem__(0, now[0] + delay)), \
                redirect_stdout(io.StringIO()):
            probe.sample(3, lambda i: ["选曲", "加载", "演奏"][i])
            peak = probe.finish()
        self.assertEqual(starts, [100.0, 101.0, 102.0])
        self.assertEqual((peak["second"], peak["corrected_kib"]), (2, 2229))
        records = [json.loads(line) for line in (self.logs / "samples.jsonl").read_text("utf-8").splitlines()]
        self.assertEqual([r["stage"] for r in records], ["选曲", "加载", "演奏"])
        self.assertTrue(all(r["timestamp_ms"] > 0 for r in records))
        self.assertEqual([r["fps"] for r in records], ["", "", 59.7])
        self.assertEqual((self.logs / "00002.log").read_text("utf-8"), latest)
        with (self.logs / "samples.tsv").open(encoding="utf-8", newline="") as file:
            rows = list(csv.DictReader(file, delimiter="\t"))
        self.assertEqual([r["category_Unknown_kib"] for r in rows], ["", "", "815"])

    def test_game_paused_in_manager(self):
        display = SAMPLE.replace(".GameActivity}", ".MainActivity}")
        self.assertEqual(memory.parse(display, 0, 17)["screen"], "MainActivity")

    def test_background_and_buffer_boundaries(self):
        text = SAMPLE.replace(f"Window{{b123 u0 {PACKAGE}/{PACKAGE}.GameActivity}}", "background")
        self.assertEqual(memory.parse(text, 0, 17)["screen"], "后台")
        for text in (SAMPLE.replace("  910 114", "  910", 1),
                     SAMPLE.replace("pos:\t0\nino:\t52", "ino:\t52"),
                     SAMPLE.replace("pos:\t0\nino:\t45", "ino:\t45")):
            with self.assertRaisesRegex(ValueError, "第 9 秒"):
                memory.parse(text, 9, 17)
        # 按字节去重后再一次换成 KiB，不能逐个缓冲截掉余数。
        small = SAMPLE.replace("65536", "512")
        self.assertEqual(memory.parse(small, 1, 17)["dmabuf_kib"], 1)

    def test_heat_limit_preserves_last_real_sample(self):
        for index, reading in enumerate([SAMPLE.replace("376", "420"), SAMPLE.replace("Status: 1", "Status: 4")]):
            target = Mock()
            target.shell.return_value = reading
            probe = memory.Recorder(target, self.logs / str(index), 17)
            with redirect_stdout(io.StringIO()), self.assertRaisesRegex(ValueError, "温度"):
                probe.sample(2)
            self.assertEqual(target.shell.call_count, 1)
            self.assertEqual(probe.finish()["corrected_kib"], 1205)

    def test_memory_boundary_at_thermal_three(self):
        probe = memory.Recorder(self.target, self.logs, 17)
        sample = SAMPLE.replace("Status: 1", "Status: 3")
        self.target.shell.return_value = sample.replace("1062", str(3072 * 1024 - 143))
        with redirect_stdout(io.StringIO()):
            probe.sample(1)
        self.target.shell.return_value = sample.replace("1062", str(3072 * 1024 - 142))
        with self.assertRaisesRegex(memory.OverBudget, "3072 MiB"):
            probe.take(1)
        self.assertEqual(probe.finish()["corrected_kib"], 3072 * 1024 + 1)

    def test_missed_tick_is_not_backfilled(self):
        probe = memory.Recorder(self.target, self.logs, 17)
        self.target.shell.return_value = SAMPLE
        with patch.object(memory.time, "monotonic", side_effect=[1, 1, 3.1]), \
                redirect_stdout(io.StringIO()), self.assertRaisesRegex(ValueError, "第 1 秒"):
            probe.sample(2)
        self.assertEqual(self.target.shell.call_count, 1)
        with self.assertRaises(FileExistsError):
            memory.Recorder(self.target, self.logs, 17)
        self.assertEqual((self.logs / "00000.log").read_text("utf-8"), SAMPLE)

    def test_invalid_cli_never_connects(self):
        for card, seconds in [("../B4", "1"), ("B4", "0")]:
            with patch.object(memory.phone, "connect") as connect, self.assertRaises(SystemExit), \
                    patch.object(sys, "argv", ["build.py", "mem", "--card", card, "--seconds", seconds]):
                build.main()
            connect.assert_not_called()

    def test_mem_command(self):
        self.target.shell.side_effect = ["17\n", SAMPLE]
        with patch.object(memory.config, "load", return_value=Mock(logs=self.logs)), \
                patch.object(memory.phone, "connect", return_value=self.target), redirect_stdout(io.StringIO()), \
                patch.object(sys, "argv", ["build.py", "mem", "--card", "B4", "--seconds", "1"]):
            build.main()
        paths = list((self.logs / "B4").glob("mem-*/samples.tsv"))
        self.assertEqual(len(paths), 1)
        command = self.target.shell.call_args.args[0]
        self.assertIn(f"run-as {PACKAGE}", command)
        self.assertIn("/proc/17/fdinfo", command)
        self.assertIn("dumpsys meminfo --local 17", command)
        self.assertGreaterEqual(command.count(f"pidof {PACKAGE}:game"), 2)
        # 折叠屏第一条焦点可能为空。先排除空行，再只输出本应用的焦点或后台标记。
        self.assertIn("dumpsys window displays |", command)
        self.assertIn("mCurrentFocus=Window{", command)
        self.assertIn(f"grep -F ' {PACKAGE}/'", command)
        self.assertNotIn("| head -1", command)
