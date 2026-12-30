"""刷新率对照。帧率和速度场只读温度，内存场单独运行。"""

import argparse
import json
import re
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from pjd import config, manifest, play_device as dev


@dataclass(frozen=True)
class Trial:
    hz: int
    meter: str = "frames"
    asynchronous: bool = False


class Temperature:
    """复用演奏脚本的每秒时钟和热停，不查询进程内存。"""

    def __init__(self, game):
        self.game = game
        self.rows = []

    def take(self, second, stage):
        battery, thermal = self.game.reading()
        row = dict(second=second, stage=stage, battery_c=battery, thermal=thermal)
        self.rows.append(row)
        return row


class MeasuredGame(dev.Game):
    def __init__(self, target, folder, data, deadline, trial):
        super().__init__(target, folder, data, deadline)
        self.trial = trial
        self.functional = trial.meter == "memory"
        self.data["trial"] = asdict(trial)

    def rpc(self, operation, args):
        if operation == "play":
            args += " --ez cap60 true" if self.trial.hz == 60 else " --ez compare120 true"
            if self.trial.asynchronous:
                args += " --ez async true"
            if self.trial.meter == "timing":
                args += " --ez timing true"
        super().rpc(operation, args)

    def enter(self):
        super().enter()
        self.data["startup"] = startup(self.read_log(), self.trial)

    def new_recorder(self):
        return super().new_recorder() if self.functional else Temperature(self)

    def read_capture(self, log):
        request = re.findall(r"([\d.]+)s \[vk\] frame shots: presents (\d+) to (\d+)", log)
        written = re.findall(r"\[vk\] frame (\d+) written to [^\n]+/files/test/(frames-\d+/frame_(\d+)\.ppm) "
                             r"\(1280x720\)", log)
        if len(request) != 1 or len(written) != 1:
            raise dev.StopSegment("缺少唯一的 720p 速度对照截图")
        (stamp, first, last), (actual, path, name) = request[0], written[0]
        if first != last or first != actual or int(name) != int(actual):
            raise dev.StopSegment("截图请求、上屏与文件名的帧号不符")
        frame = self.target.exec_out(f"run-as {dev.PACKAGE} cat files/test/{path}", timeout=8)
        header = b"P6\n1280 720\n255\n"
        if not frame.startswith(header) or len(frame) != len(header) + 1280 * 720 * 3:
            raise dev.StopSegment("速度对照截图尺寸或长度不符")
        (self.folder / "timing.ppm").write_bytes(frame)
        self.data.update(shot_frame=int(actual), shot_ms=round(1000 * (float(stamp) - self.data["begin_s"])))


def startup(log, trial):
    ticks = re.findall(r"present tick (\d+) Hz, interval mode display", log)
    votes = re.findall(r"window frame rate (\d+) fps", log)
    refresh = re.findall(r"display timing: refresh ([\d.]+) ms", log)
    if not ticks or not votes or not refresh or int(ticks[-1]) != trial.hz or int(votes[-1]) != trial.hz:
        raise dev.StopSegment(f"启动节拍、窗口投票或刷新周期不符，{ticks}、{votes}、{refresh}")
    if trial.hz == 120 and not re.fullmatch(r"8\.3\d\d", refresh[-1]):
        raise dev.StopSegment(f"120 Hz 实际刷新周期不符，{refresh[-1]} 毫秒")
    asynchronous = "[nvn] asynchronous replay:" in log
    if asynchronous != trial.asynchronous:
        raise dev.StopSegment("异步回放与本次要求不符")
    return dict(tick=int(ticks[-1]), vote=int(votes[-1]), refresh_ms=float(refresh[-1]), asynchronous=asynchronous)


def check_song(log, data, trial):
    programs = re.findall(r"replay up to present \d+:[^\n]*no program (\d+),", log)
    if not programs or any(map(int, programs)) or "[RED] shader " in log:
        raise dev.StopSegment("缺少 no program 统计，或本局有缺失着色器")
    data["no_program"] = 0
    if trial.meter == "timing":
        notes = [(int(kind), float(value)) for kind, value in re.findall(
            r"\[timing\] kind=(\d+) remaining=(-?[\d.]+)", log)]
        if len(notes) < data["notes"]:
            raise dev.StopSegment("逐音符记录少于游戏结算音符数")
        data["judgments"] = notes
    if trial.meter not in ("frames", "smoke"):
        return
    if data["pauses"]:
        raise dev.StopSegment("演奏中途挂起，不能证明整首帧率")
    pattern = r"\[longframe\] frame (\d+) \(([\d.]+) s\) whole frame ([\d.]+) ms"
    data["over_50"] = [dict(frame=int(n), at_s=float(t), ms=float(ms))
                       for n, t, ms in re.findall(pattern, log)
                       if data["begin_s"] + 2 <= float(t) <= data["result_s"] and float(ms) > 50]
    target = 118 if trial.hz == 120 else 59.5
    data["rate_ok"] = data["frames"] * 1000 >= target * data["counted_ms"]
    if trial.meter == "smoke":
        start, end = data["begin_s"], data["result_s"]
        # 每满 600 个有效显示反馈才记一次 latency。只计首判与结算之间的完整区间。
        stamps = [float(t) for t in re.findall(r"([\d.]+)s \[vk\] \[perf\] latency \(last 600 frames\b", log)
                  if start <= float(t) <= end]
        shown = 600 * (len(stamps) - 1) / (stamps[-1] - stamps[0]) if len(stamps) >= 2 else None
        gpu = [float(ms) for t, ms in re.findall(r"([\d.]+)s \[vk\] [^\n]*GPU busy ([\d.]+) ms", log)
               if start <= float(t) <= end]
        data["shown_fps"] = round(shown, 3) if shown is not None else None
        data["gpu_ms"] = round(sum(gpu) / len(gpu), 3) if gpu else None
        if trial.hz == 120 and (shown is None or shown < target):
            data["rate_ok"] = False
            raise dev.StopSegment(f"平均交帧 {data['fps']}，实际显示 {data['shown_fps']}，目标 {target}")
    if data["over_50"] or not data["rate_ok"]:
        raise dev.StopSegment(f"平均 {data['fps']} 帧，目标 {target}，开头两秒后超过 50 毫秒 {len(data['over_50'])} 帧")


def compare(left, right):
    a, b = [json.loads((folder / "result.json").read_text("utf-8")) for folder in (left, right)]
    if (a["trial"]["hz"], b["trial"]["hz"]) != (60, 120) or a["trial"]["meter"] != b["trial"]["meter"]:
        raise ValueError("依次提供同类 60、120 对照目录")
    if not a["complete"] or not b["complete"] or a["provenance"] != b["provenance"]:
        raise ValueError("对照必须是同一包和清单的完整记录")
    for x, y in zip(a["songs"], b["songs"], strict=True):
        if (x["pv"], x["difficulty"], x["player_before"]) != (y["pv"], y["difficulty"], y["player_before"]):
            raise ValueError("对照场曲号、难度或玩家区不一致")
        if a["trial"]["meter"] == "timing":
            count, worst = note_drift(x["judgments"], y["judgments"])
            if any(abs(row["shot_ms"] - 30000) > 16.7 for row in (x, y)) or abs(x["shot_ms"] - y["shot_ms"]) > 16.7:
                raise ValueError(f"{x['pv']} 截图时刻超过一帧，分别为 {x['shot_ms']}、{y['shot_ms']} 毫秒")
            print(f"{x['pv']} 共 {count} 次判定，最大相差 {worst:.4f} 毫秒，动作、影片、歌词另核 timing.ppm")
        elif a["trial"]["meter"] == "memory":
            diff = (y["peak"]["corrected_kib"] - x["peak"]["corrected_kib"]) / 1024
            print(f"{x['pv']} 峰值差 {diff:+.2f} MiB")
        else:
            print(f"{x['pv']} 平均 {x['fps']}、{y['fps']} 帧")


def note_drift(a, b):
    # 同谱同一目标时刻，实际给出判定的游戏时刻差等于剩余时间差的相反数。
    if not a or len(a) != len(b):
        raise ValueError("判定序列缺失或长度不同")
    worst = 0
    for i, ((kind, x), (other, y)) in enumerate(zip(a, b), 1):
        if kind != other:
            raise ValueError(f"第 {i} 次判定类型不同")
        diff = abs(round(x * 1e9) - round(y * 1e9))
        if diff > 16700000:
            raise ValueError(f"第 {i} 次判定相差 {diff / 1e6:.6f} 毫秒")
        worst = max(diff, worst)
    return len(a), worst / 1e6


def run(args):
    from pjd import play

    cfg = config.load(require_inputs=False)
    trial = Trial(int(args.hz), args.meter, args.asynchronous)
    target = play.verified_target(cfg)
    pins = dict(apk_sha256=manifest.digest(cfg.build / "android/app/outputs/apk/debug/app-debug.apk"),
                manifest_sha256=manifest.digest(cfg.build / "generated/manifest.json"))
    folder = cfg.logs / "C3" / f"{trial.meter}-{trial.hz}-{time.time_ns()}"
    print(folder, flush=True)
    tracks = {(int(r["pv"]), r["difficulty"]): play.Benchmark(int(r["notes"]), int(r["score"]))
              for r in play.table(cfg.profile / "play-check.tsv")}
    seconds = {int(r["pv"]): float(r["seconds"]) for r in play.table(cfg.profile / "accept.tsv")}
    songs = [(40, "Extreme"), (266, "Hard"), (268, "Hard")]
    rows = []
    start, wall = target.active_now(), time.monotonic()
    group = play.Group()
    try:
        for i, (pv, level) in enumerate(songs, 1):
            group.last = i == len(songs)
            song = play.Song(pv, level, seconds[pv], trial=trial)
            row = play.play_one(target, folder / f"{i:02d}-{pv}-{level}", song, tracks, start + 1200, group)
            if rows and row.get("player_before") != rows[0].get("player_before"):
                row["failure"] = "跨场玩家区摘要发生变化"
            if trial.meter == "memory" and not row["failure"] and row["peak"]["corrected_kib"] > 2560 * 1024:
                row["failure"] = "三首峰值超过 2560 MiB"
            rows.append(row)
            result = dict(provenance=pins, trial=asdict(trial), songs=rows, complete=group.last and not row["failure"],
                          **play.timings(target, start, wall))
            play.write_result(folder, result)
            if row["failure"]:
                raise SystemExit(row["failure"])
            print(f"{pv} {level} 全 COOL {row['cool']}，平均 {row['fps']}，峰值 {row['peak_mib']}", flush=True)
    finally:
        if group.previous and group.previous.owned:
            group.previous.stop()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("hz", choices=["60", "120", "compare"])
    parser.add_argument("folders", nargs="*", type=Path)
    parser.add_argument("--meter", choices=["frames", "memory", "timing"], default="frames")
    parser.add_argument("--async", dest="asynchronous", action="store_true", help="另测异步回放")
    args = parser.parse_args()
    try:
        if args.hz == "compare" and len(args.folders) == 2:
            return compare(*args.folders)
        if args.hz == "compare" or args.folders:
            parser.error("compare 需要两个对照目录，真机命令不带目录")
        run(args)
    except dev.ERRORS as error:
        raise SystemExit(str(error)) from error


if __name__ == "__main__":
    main()
