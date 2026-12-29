"""只读本项目调试宿主已命名的三个纹理统计量，校准后按曲目取数。"""

import re
import shlex
import struct
import subprocess
from zipfile import ZIP_STORED, ZipFile

from pjd import play_device as dev
from pjd.apk import ABI

NAMES = ("g_img_n", "g_img_bytes", "g_tex_frame")


def host_layout(cfg, apk):
    """按本地 ZIP 文件头而非中央目录的扩展字段计算未压缩库起点。"""
    with ZipFile(apk) as archive, apk.open("rb") as source:
        info = archive.getinfo(f"lib/{ABI}/libdmhost.so")
        if info.compress_type != ZIP_STORED:
            raise ValueError("调试宿主库没有直接映射 APK")
        source.seek(info.header_offset + 26)
        name_len, extra_len = struct.unpack("<HH", source.read(4))
        offset = source.tell() + name_len + extra_len
        data = archive.read(info)
    if data[:6] != b"\x7fELF\x02\x01" or struct.unpack_from("<HH", data, 16) != (3, 183):
        raise ValueError("调试宿主需要 AArch64 小端 ELF64")
    table, size, count = struct.unpack_from("<Q14xHH", data, 32)
    if size != 56:
        raise ValueError("调试宿主的程序头长度不符")
    segments = list(struct.iter_unpack("<II6Q", data[table:table + size * count]))
    nm = cfg.executable("ndkRuntime").with_name("llvm-nm.exe")
    proc = subprocess.run([nm, "--defined-only", "--print-size", "-"], input=data, capture_output=True, timeout=15)
    if proc.returncode:
        raise ValueError("无法读取调试宿主纹理统计定义，" + proc.stderr.decode("utf-8", "replace").strip())
    return layout(proc.stdout.decode("utf-8", "replace"), segments, offset)


def layout(symbols, segments, offset):
    entries = [line.split() for line in symbols.splitlines() if line.endswith(NAMES)]
    offsets = []
    for key in NAMES:
        matches = [row for row in entries if row[-1] == key]
        if len(matches) != 1 or len(matches[0]) != 4 or int(matches[0][1], 16) != 8 or matches[0][2] not in "bBdD":
            raise ValueError(f"需要唯一的 8 字节纹理统计量 {key}，实际 {len(matches)} 项")
        value = int(matches[0][0], 16)
        if not any(kind == 1 and flags == 6 and start <= value and value + 8 <= start + mem
                   for kind, flags, _, start, _, _, mem, _ in segments):
            raise ValueError(f"{key} 没有落在宿主的可读写 LOAD 段内")
        offsets.append(value)
    code = [(offset + pos, vaddr) for kind, flags, pos, vaddr, _, size, _, _ in segments
            if kind == 1 and flags == 5 and size]
    return code, tuple(offsets)


def counters(host, maps, installed):
    code, offsets = host
    bases = set()
    for row in maps.splitlines():
        fields = row.split(maxsplit=5)
        if len(fields) != 6 or fields[5] != installed or "x" not in fields[1]:
            continue
        start, end = (int(v, 16) for v in fields[0].split("-"))
        for pos, vaddr in code:
            # 映射从页边界开始。该段首字节在这条 APK 映射内的位置决定装载偏移。
            first = start + pos - int(fields[2], 16)
            if start <= first < end:
                bases.add(first - vaddr)
    if len(bases) != 1:
        raise ValueError(f"调试宿主库的 APK 基址不唯一，匹配 {len(bases)} 个")
    base = bases.pop()
    return tuple(base + value for value in offsets)


def decode(lines):
    values = []
    for key, line in zip(NAMES, lines, strict=True):
        if "not readable" in line:
            raise ValueError(f"{key} not readable")
        match = re.search(r"\(([0-9a-f]{8}) ([0-9a-f]{8}) 00000000 00000000\)$", line)
        if not match:
            raise ValueError(f"{key} 需要两个小端字")
        low, high = (int(w, 16) for w in match.groups())
        if high and key != "g_img_bytes":
            raise ValueError(f"{key} 超出本次测试计数范围，检查高低字")
        values.append((high << 32) | low)
    return tuple(values)


def in_song(samples, pid, started, begin, end):
    previous = None
    active = []
    for sample in samples:
        if (sample["pid"], sample["started"]) != (pid, started):
            raise ValueError("纹理读数的测试会话已变")
        if previous is not None and sample["frame"] < previous:
            raise ValueError("纹理帧计数倒退")
        previous = sample["frame"]
        if (sample["label"] in ("首判后10秒", "首判后20秒") and begin <= sample["at_s"] <= end
                and sample.get("first_s", sample["at_s"]) >= begin):
            active.append(sample)
    return dict(texture=active[-1] if active else None, texture_max=max(active, key=lambda r: r["bytes"], default=None))


def brackets(before, mark, after):
    if before["frame"] >= after["frame"]:
        raise ValueError("纹理校准时帧计数没有递增")
    if not before["at_s"] <= mark["at_s"] <= after.get("first_s", after["at_s"]):
        return False
    if after["frame"] // 3000 != 1 + before["frame"] // 3000:
        return False
    if (before["live"], before["bytes"]) != (after["live"], after["bytes"]):
        return False
    if (mark["live"], mark["mib"]) != (before["live"], round(before["bytes"] / 1048576)):
        raise ValueError("纹理校准与 images: 张数或大小不符")
    return True


class Meter:
    """只绑定已核包的隔离测试会话。接续命令重新核包、核会话、计算这三个计数器。"""

    def __init__(self, game, host):
        game.snapshot()
        if not game.owned or not game.started:
            raise ValueError("尚未取得调试会话，不能读纹理统计")
        self.identity = game.pid, game.started
        paths = game.target.shell(f"pm path {dev.PACKAGE}", timeout=5).splitlines()
        base = next((p[8:] for p in paths if p.startswith("package:") and p.endswith("/base.apk")), None)
        if not base:
            raise ValueError("本项目缺少已安装的 base.apk")
        script = f"grep -F {shlex.quote(base)} /proc/{game.pid}/maps"
        maps = game.target.shell(dev.as_app(script), timeout=5)
        self._counters = counters(host, maps, base)
        self.last = None

    def read(self, game, label):
        game.poll()
        if not game.owned or self.identity != (game.pid, game.started):
            raise ValueError("读取前纹理会话已变")
        previous = game.log.count("DM_CTL: peek ")
        # 每个计数器只申请两个 32 位字。调试库固定把后两栏补成零。
        command = "".join(f"peek {offset:x} 2\n" for offset in self._counters)
        game.target.shell(dev.as_app(f"printf '%s' {shlex.quote(command)} >> {dev.CONTROL}"), timeout=4)

        def updated():
            log = game.poll()
            if log.count("DM_CTL: peek ") >= previous + 3:
                return sample(log, previous, self.identity, label, self._counters)

        value = game.wait("纹理统计", 3, updated, retry=True)
        game.event("纹理统计", label=label, index=previous, value=value)
        if value:
            if self.last is not None and value["frame"] < self.last:
                raise ValueError("纹理帧计数倒退")
            self.last = value["frame"]
        return value


def sample(log, index, identity, label, expected=None):
    matches = re.findall(r"([\d.]+)s DM_CTL: peek (0x[0-9a-f]+): ([^\n]+)", log)[index:index + 3]
    if len(matches) != 3:
        raise ValueError("纹理统计日志不完整")
    if expected and tuple(int(r[1], 16) for r in matches) != expected:
        raise ValueError("纹理统计日志顺序不符")
    count, size, frame = decode([r[2] for r in matches])
    return dict(label=label, index=index, first_s=float(matches[0][0]), at_s=float(matches[-1][0]), frame=frame,
                live=count, bytes=size, mib=size / 1048576, pid=identity[0], started=identity[1])


def calibrate(game, meter):
    from pjd.tour_report import textures

    def take(label):
        result = meter.read(game, label)
        if not result:
            raise ValueError("校准未收到纹理统计")
        return result

    after = take("校准定位")
    tick = re.search(r"present tick (60|120) Hz", game.log)
    if not tick:
        raise ValueError("缺少纹理校准所需的上屏节拍")
    hz = int(tick[1])
    sequence = []
    while len(sequence) < 3:
        # 在设备日志时钟上推算下一条标记，预留三秒给轮询和取数。
        due = (sequence[-1]["mark"]["at_s"] + 3000 / hz if sequence
               else after["at_s"] + (3000 - after["frame"] % 3000) / hz)
        when = game.now() + due - after["at_s"] - 3
        game.wait("纹理校准前读", 60, lambda: game.poll() and game.now() >= when, interval=.25)
        before = take("校准前")
        if before["frame"] // 3000 != after["frame"] // 3000:
            # 已经错过一条，不能拿隔条的读数凑齐三次。仍在原来的 420 秒内校准。
            sequence.clear()
            after = before
            continue

        def marker():
            return next((m for m in textures(game.poll()) if m["at_s"] > before["at_s"]), None)

        mark = game.wait("下一条 images:", 65, marker, interval=.2)
        after = take("校准后")
        pair = dict(before=before, mark=mark, after=after)
        valid = brackets(before, mark, after)
        game.event("校准", valid=valid, **pair)
        if valid:
            sequence.append(pair)
        else:
            sequence.clear()
    return sequence
