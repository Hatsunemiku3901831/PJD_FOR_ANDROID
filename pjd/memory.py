"""按 Mate X3 的口径记录游戏进程内存。原始文本留作同一时刻的独立复算。"""

import csv
import json
import re
import shlex
import time

from pjd import config, phone
from pjd.apk import PACKAGE

STATUS = {"VmRSS": "vm_rss", "RssAnon": "rss_anon", "RssFile": "rss_file",
          "RssShmem": "rss_shmem", "VmSwap": "vm_swap"}
REPLAY = re.compile(r"(\d+\.\d+)s \[vk\] replay up to present (\d+): .*?presents shown (\d+),")
FDINFO = "---FDINFO---\n"
GAME = PACKAGE + ":game"
# Mate X3 的完整窗口记录还会列出已经退出的游戏。只取当前各屏的非空焦点。
WINDOW_FOCUS = "dumpsys window displays | grep -F 'mCurrentFocus=Window{'"


class OverBudget(ValueError):
    """已经记录越线的原始样本，本段不能继续。"""


def run(args):
    if args.seconds < 1 or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", args.card):
        raise ValueError("请指定卡号和正整数秒数")
    cfg = config.load(require_inputs=False)
    logs = cfg.logs / args.card / f"mem-{time.time_ns()}"
    probe = Recorder(phone.connect(cfg), logs)
    print(f"采样目录 {logs}", flush=True)
    try:
        probe.sample(args.seconds, args.stage)
    finally:
        if probe.rows:
            peak = probe.finish()
            print(f"第 {peak['second']} 秒峰值 {peak['corrected_kib'] / 1024:.2f} MiB，{peak['stage']}")


class Recorder:
    def __init__(self, target, logs, pid=None):
        self.target = target
        self.logs = logs
        if pid is None:
            pid = target.shell(f"pidof {GAME}", check=False).strip()
        if not str(pid).isdecimal() or int(pid) <= 0:
            raise ValueError(f"{GAME} 没有唯一运行中的 PID")
        self.pid = int(pid)
        self.command = sample_command(self.pid)
        self.rows = []
        self.last_replay = None
        logs.mkdir(parents=True, exist_ok=True)
        self.journal = logs / "samples.jsonl"
        self.journal.touch(exist_ok=False)

    def take(self, second, stage=None):
        """取一份样本。失败的原文也保留，但不作为有效行写入。"""
        stamp = time.time_ns() // 1_000_000
        text = self.target.shell(self.command, timeout=10)
        with (self.logs / f"{second:05d}.log").open("x", encoding="utf-8", newline="") as raw:
            raw.write(text)
        row = parse(text, second, self.pid)
        row.update(timestamp_ms=stamp, stage=stage or row["screen"])
        # 日志按一段帧数更新，未更新时不能把上一段重复算作新的一秒。
        old = self.last_replay
        if old is None or old["present"] != row["present"]:
            if old is not None:
                elapsed = row["replay_s"] - old["replay_s"]
                if elapsed <= 0 or row["shown"] < old["shown"]:
                    raise ValueError(f"第 {second} 秒的帧计数或时间倒退")
                row["fps"] = round((row["shown"] - old["shown"]) / elapsed, 3)
            self.last_replay = row
        with self.journal.open("a", encoding="utf-8", newline="\n") as stream:
            print(json.dumps(row, ensure_ascii=False), file=stream)
        self.rows.append(row)
        if row["corrected_kib"] > 3072 * 1024:
            raise OverBudget(f"超过 3072 MiB，实测 {row['corrected_kib']} KiB")
        return row

    def sample(self, seconds, stage=None):
        """每次对准首个样本加整数秒的时刻。stage 可为字符串或按秒返回当前阶段的函数。"""
        start = time.monotonic()
        for second in range(seconds):
            delay = start + second - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            elif delay <= -1:
                raise ValueError(f"第 {second} 秒已错过，不能补采")
            row = self.take(second, stage(second) if callable(stage) else stage)
            print(f"{second} 秒 PID {self.pid} {row['stage']} {row['screen']}，"
                  f"脏页 {row['private_dirty_kib']} + 交换 {row['swap_pss_kib']} + 硬件 {row['dmabuf_kib']} KiB"
                  f" = {row['corrected_kib'] / 1024:.2f} MiB，文件驻留另计 {row['rss_file_kib']} KiB，"
                  f"电池 {row['battery_c']:.1f} °C，热状态 {row['thermal']}", flush=True)
            if row["battery_c"] >= 42 or row["thermal"] > 3:
                raise ValueError(f"第 {second} 秒达到温度限制，停止采样，请先降温")
        return self.rows

    def finish(self):
        # 分项会随进程变化。缺项留空，不能把没有报告的值当成零。
        fields = dict.fromkeys(key for row in self.rows for key in row)
        with (self.logs / "samples.tsv").open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fields, delimiter="\t", lineterminator="\n")
            writer.writeheader()
            writer.writerows(self.rows)
        return max(self.rows, key=lambda row: row["corrected_kib"])


def sample_command(pid):
    private = (
        f'grep -E "^({"|".join(STATUS)}):" /proc/{pid}/status; echo ---FDINFO---; '
        f'cat /proc/{pid}/fdinfo/* 2>/dev/null | grep -E "^(pos|ino|size|exp_name):"'
    )
    # 一条 adb 命令取完。只留下本应用的窗口名，前后都查游戏 PID。
    return (
        f'p=$(pidof {GAME}); echo "pid-before: $p"; [ "$p" = "{pid}" ] || exit 0; '
        f"dumpsys meminfo --local {pid}; dumpsys battery | grep temperature; "
        "dumpsys thermalservice | grep 'Thermal Status:'; "
        f"w=$({WINDOW_FOCUS}); "
        f"if [ -n \"$w\" ]; then printf '%s\\n' \"$w\" | grep -F ' {PACKAGE}/' || echo mCurrentFocus=background; fi; "
        f"grep -F 'replay up to present' {phone.ROOT}/log.txt | tail -1; "
        f'run-as {PACKAGE} sh -c {shlex.quote(private)}; echo "pid-after: $(pidof {GAME})"'
    )


def parse(text, second, pid):
    try:
        return _game_row(text, second, pid)
    except ValueError as error:
        raise ValueError(f"第 {second} 秒{error}") from error


def _game_row(text, second, pid):
    for marker in ("pid-before", "pid-after"):
        match = re.search(rf"^{marker}:[ \t]*(\d+)[ \t]*$", text, re.M)
        if not match or int(match[1]) != pid:
            raise ValueError(f"游戏 PID 缺失或改变，期望 {pid}，{marker} 实际 {match[1] if match else '无'}")
    info, _, fdinfo = text.partition(FDINFO)
    process = re.search(r"MEMINFO in pid (\d+) \[([^\]]+)\]", info)
    if not process or int(process[1]) != pid or process[2] != GAME:
        raise ValueError(f"MEMINFO 未对应到 {GAME} 的 PID {pid}")
    row = breakdown(info, fdinfo)
    if "exporter_qcom,system_kib" not in row:
        raise ValueError("缺少 qcom,system 硬件缓冲")
    row.update(second=second, pid=pid, uptime_ms=_value(info, "Uptime"),
               battery_c=_value(info, "temperature") / 10, thermal=_value(info, "Thermal Status"))
    for name, key in STATUS.items():
        row[key + "_kib"] = _value(info, name, " kB")
    focus = re.search(rf"mCurrentFocus=.*?{re.escape(PACKAGE)}/([\w.]+)", info)
    if focus:
        row["screen"] = focus[1].split(".")[-1]
    elif "mCurrentFocus=background" in info:
        row["screen"] = "后台"
    else:
        raise ValueError("缺少当前界面")
    replay = REPLAY.search(info)
    if not replay:
        raise ValueError("缺少画面帧计数 replay up to present")
    row.update(replay_s=float(replay[1]), present=int(replay[2]), shown=int(replay[3]), fps="")
    return row


def _value(info, name, suffix=""):
    match = re.search(rf"^[ \t]*{name}:[ \t]*(-?\d+){suffix}\b", info, re.M)
    if not match:
        raise ValueError(f"缺少 {name}")
    return int(match[1])


def breakdown(meminfo, fdinfo):
    """游戏和工作进程共用的 API 31 内存口径。工作进程可能没有硬件缓冲。"""
    lines = [line.split() for line in meminfo.partition("App Summary")[0].splitlines()]
    header = next((i for i, line in enumerate(lines) if line[:5] == ["Pss", "Private", "Private", "SwapPss", "Rss"]), None)
    if header is None or header + 1 >= len(lines) or (
            lines[header + 1][:5] != ["Total", "Dirty", "Clean", "Dirty", "Total"]):
        raise ValueError("缺少 Private Dirty、SwapPss Dirty 或其他内存列")
    categories = {}
    for line in lines[header + 2:]:
        if not line or set(line[0]) == {"-"}:
            continue
        if line[0] == "TOTAL":
            if len(line) != len(lines[header]) + 1 or not all(n.isdecimal() for n in line[1:]):
                raise ValueError("TOTAL 行数字不完整")
            pss, dirty, clean, swap, rss = map(int, line[1:6])
            break
        column = next((i for i, word in enumerate(line) if word.isdecimal()), len(line))
        values = line[column:]
        if not column or len(values) not in (5, len(lines[header])) or not all(n.isdecimal() for n in values):
            raise ValueError(f"内存分项不完整 {' '.join(line)}")
        categories[f"category_{' '.join(line[:column])}_kib"] = int(values[1]) + int(values[3])
    else:
        raise ValueError("缺少 TOTAL 行")
    exporters = _buffers(fdinfo)
    buffers = exporters.get("qcom,system", 0)
    row = dict(private_dirty_kib=dirty, swap_pss_kib=swap, total_kib=dirty + swap, dmabuf_kib=buffers,
               corrected_kib=dirty + swap + buffers, private_clean_kib=clean, pss_kib=pss, rss_kib=rss)
    row.update(categories)
    row.update({f"exporter_{name}_kib": value for name, value in exporters.items()})
    return row


def _buffers(fdinfo):
    # 普通文件也会报告大小。先按描述符分隔，再按缓冲来源和 inode 合并。
    prefix, *files = re.split(r"^pos:", fdinfo, flags=re.M)
    if prefix.strip() or not files:
        raise ValueError("无法读取 fdinfo，请检查调试包的 run-as")
    seen = {}
    for info in files:
        pairs = re.findall(r"^(ino|size|exp_name):[ \t]*(\S+)", info, re.M)
        fields = dict(pairs)
        if len(fields) != len(pairs):
            raise ValueError("fdinfo 缺少描述符边界或字段重复")
        if "exp_name" not in fields:
            continue
        if not all(fields.get(key, "").isdecimal() for key in ("ino", "size")):
            raise ValueError("硬件缓冲缺少 inode 或 size")
        inode, size = int(fields["ino"]), int(fields["size"])
        group = seen.setdefault(fields["exp_name"], {})
        if inode in group and group[inode] != size:
            raise ValueError(f"硬件缓冲 inode {inode} 大小不一致")
        group[inode] = size
    return {name: (sum(group.values()) + 1023) // 1024 for name, group in seen.items()}
