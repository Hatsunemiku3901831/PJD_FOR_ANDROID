"""一首歌或一段验收歌单。仅使用目标调试包的独立测试区。"""

import csv
import json
import math
import re
import time
from dataclasses import dataclass, replace

from pjd import config, manifest, memory, phone, refresh
from pjd.play_device import ERRORS, LEVELS, Game, InterruptedByHeat, Locked, StopSegment, fields, level, player_hashes

JUDGMENTS = ("cool", "fine", "safe", "sad", "worst")
RESULT = ("pv", "difficulty", "edition", "grade", "notes", *JUDGMENTS, "combo", "score", "achievement", "kinds")


@dataclass(frozen=True)
class Song:
    pv: int
    difficulty: str
    seconds: float
    reason: str = ""
    mode: str = "judge"
    delay_ms: int = 0
    trial: refresh.Trial | None = None


@dataclass
class Group:
    previous: Game | None = None
    last: bool = False


@dataclass(frozen=True)
class Benchmark:
    notes: int
    score: int
    max_mib: int | None = None


def commands(sub):
    single = sub.add_parser("play", help="在独立测试区演奏一首歌")
    single.add_argument("pv", type=int)
    single.add_argument("difficulty", choices=LEVELS)
    single.add_argument("--seconds", type=float, help="歌单以外的曲长，单位秒")
    single.add_argument("--mode", choices=("judge", "input", "off"), required=True, help="判定、输入或两种都关")
    single.add_argument("--delay-ms", type=int, choices=(0, 60), default=0, help="输入模式统一延迟")
    single.set_defaults(stage=None, inputs=False)
    batch = sub.add_parser("accept", help="按顺序用判定模式跑阶段歌单")
    batch.add_argument("stage", type=int)
    batch.add_argument("--first", type=int, default=1, help="从第几首开始，含该首")
    batch.add_argument("--last", type=int, help="在第几首停止，含该首")
    batch.add_argument("--inputs", action="store_true", help="另跑输入、延迟对照和关闭两种模式的四场测试")
    for command in (single, batch):
        command.add_argument("--frames", type=int, choices=(60, 120), help="帧率验收，只查温度、不采内存")
        command.add_argument("--card", required=True, help="本次日志所属卡号")
        command.set_defaults(run=run)


def table(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream, delimiter="\t"))


def playlist(args, profile):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", args.card):
        raise ValueError("无效的卡号")
    rows = table(profile / ("play-input.tsv" if args.inputs else "accept.tsv"))
    if args.stage is None:
        if args.pv < 1 or (args.delay_ms and args.mode != "input"):
            raise ValueError("曲号必须为正数，只有输入模式可以调整延迟")
        seconds = args.seconds
        if seconds is None:
            seconds = next((float(r["seconds"]) for r in rows if int(r["pv"]) == args.pv), None)
        if seconds is None or not math.isfinite(seconds) or seconds <= 0:
            raise ValueError("请用 --seconds 指定该曲目的实际时长")
        return [(1, Song(args.pv, args.difficulty, seconds, mode=args.mode, delay_ms=args.delay_ms))]
    if not any(int(r["stage"]) == args.stage for r in rows):
        raise ValueError(f"没有阶段 {args.stage} 的歌单")
    if args.inputs and (args.first != 1 or args.last is not None):
        raise ValueError("输入与延迟对照必须整组运行")
    songs = [Song(int(r["pv"]), r["difficulty"], float(r["seconds"]), r["reason"],
                  r.get("mode", "judge"), int(r.get("delay_ms", 0)))
             for r in rows if int(r["stage"]) <= args.stage]
    last = len(songs) if args.last is None else args.last
    if not 1 <= args.first <= last <= len(songs):
        raise ValueError(f"阶段歌单范围应在 1 到 {len(songs)} 之间")
    return list(enumerate(songs[args.first - 1:last], args.first))


def result_fields(log, song):
    _, found, text = log.rpartition("[play] result ")
    row = fields(text.split("\n", 1)[0])
    if not found or not set(RESULT) <= row.keys():
        raise ValueError("游戏结算字段不完整")
    if row["pv"] != song.pv or level(row) != LEVELS.index(song.difficulty):
        raise ValueError(f"结算曲号或难度不符，实际 {row['pv']}，难度 {level(row)}")
    row["difficulty"] = song.difficulty
    row["all_cool"] = (row["notes"] > 0 and row["notes"] == row["cool"] == row["combo"]
                       and not any(row[k] for k in JUDGMENTS[1:]))
    return row


def frame_metrics(log):
    begins = re.findall(r"([\d.]+)s \[play\] begin\b", log)
    results = re.findall(r"([\d.]+)s \[play\] result\b", log)
    if len(begins) != 1 or len(results) != 1:
        raise ValueError("本次进程缺少唯一开始或结算事件")
    start, end = float(begins[0]), float(results[0])
    return dict(begin_s=start, result_s=end, **frame_window(log, start, end))


def frame_window(log, start, end, *, exclude=(), allow_empty=False):
    """整首及同一进程的短场共用。每两次上屏累计数之间必须没有暂停。"""
    pauses = []
    pattern = r"([\d.]+)s [^\n]*?(?:audio|graphics) (suspended|resumed)"
    for stamp, event in re.findall(pattern, log):
        if event == "suspended":
            if not pauses or pauses[-1][1] is not None:
                pauses.append([float(stamp), None])
        elif pauses:
            pauses[-1][1] = float(stamp)
    if any(b is None and a <= end for a, b in pauses):
        raise ValueError("上屏计数区间含未恢复的挂起")
    periods = [(a, b) for a, b in pauses if b is not None and a <= end and b >= start]
    periods.extend((a, b) for a, b in exclude if a <= end and b >= start)

    def active(a, b):
        return not any(a < resume and b >= stop for stop, resume in periods)

    points = [(float(t), int(shown)) for t, _, shown in memory.REPLAY.findall(log) if start <= float(t) <= end]
    frames = duration = windows = 0
    for (a, before), (b, after) in zip(points, points[1:]):
        if active(a, b):
            if b <= a or after < before:
                raise ValueError("上屏计数或时间倒退")
            frames += after - before
            duration += b - a
            windows += 1
    if not duration and not allow_empty:
        raise ValueError("演奏中没有完整的上屏计数区间")
    # 长帧诊断会晚八帧写出，括号内才是帧发生的时刻。
    pattern = r"\[longframe\] frame \d+ \(([\d.]+) s\) whole frame ([\d.]+) ms"
    slow = [float(ms) for t, ms in re.findall(pattern, log) if start <= float(t) <= end
            and active(float(t), float(t))]
    return dict(fps=round(frames / duration, 3) if duration else None, counted_s=round(duration, 3),
                frames=frames, windows=windows, counted_ms=round(duration * 1000), long_frames=len(slow),
                longest_ms=max(slow, default=None), pauses=periods)


def verdict(data, scores):
    known = scores.get((data["pv"], data["difficulty"]))
    if data["notes"] <= 0:
        raise ValueError("结算没有音符")
    if data["mode"] == "off":
        if data["all_cool"]:
            raise ValueError("关闭自动演奏后仍是全 COOL")
        return
    if known and data["notes"] != known.notes:
        raise ValueError(f"音符数 {data['notes']} 与基准 {known.notes} 不符")
    if data["mode"] == "judge":
        if not data["all_cool"]:
            raise ValueError("判定模式未达成全 COOL 与满连击")
        if known and data["score"] != known.score:
            raise ValueError(f"分数 {data['score']} 与基准 {known.score} 不符")
        if known and known.max_mib and data["peak"]["corrected_kib"] >= known.max_mib * 1024:
            raise ValueError(f"全程内存峰值未低于 {known.max_mib} MiB")
    elif data["delay_ms"] == 0:
        if data["sad"] or data["worst"] or data["cool"] * 100 < data["notes"] * 95:
            raise ValueError("输入模式出现 SAD、WORST 或 COOL 不足 95%")


def summarize_memory(game):
    recorder, data = game.recorder, game.data
    if not recorder or not recorder.rows:
        return
    peak = recorder.finish()
    data.update(peak=peak, peak_mib=round(peak["corrected_kib"] / 1024, 2), samples=len(recorder.rows),
                battery_c=max(row["battery_c"] for row in recorder.rows),
                thermal=max(row["thermal"] for row in recorder.rows))


def write_result(folder, data):
    path = folder / "result.json"
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", "utf-8", newline="\n")


def timings(target, start, wall, *, measured=None):
    active = (target.active_now() if measured is None else measured) - start
    total = time.monotonic() - wall
    return dict(effective_s=round(active, 3), wall_s=round(total, 3), cooling_s=round(total - active, 3))


def attempt(target, folder, song, scores, end, group, *, allow_unlock=False):
    folder.mkdir(parents=True)
    data = dict.fromkeys((*RESULT, "fps", "long_frames", "peak_mib", "peak", "battery_c", "thermal", "failure"))
    data.update(pv=song.pv, difficulty=song.difficulty, seconds=song.seconds, reason=song.reason, mode=song.mode,
                delay_ms=song.delay_ms, folder=folder.name, limit_s=song.seconds + 120,
                provenance=getattr(target, "provenance", None))
    start, wall = target.active_now(), time.monotonic()
    deadline = min(end, start + data["limit_s"])
    game = (refresh.MeasuredGame(target, folder, data, deadline, song.trial) if song.trial
            else Game(target, folder, data, deadline))
    try:
        if start >= end:
            raise StopSegment("阶段有效时限已到")
        with target.stage("整首", game.deadline - start):
            data["player_before"] = player_hashes(target)
            if group and group.previous:
                last, group.previous = group.previous, None
                game.continue_from(last, song.mode, song.delay_ms)
            else:
                game.launch(song.mode, song.delay_ms)
                game.enter()
            try:
                game.select(song.pv, song.difficulty)
            except Locked:
                if not allow_unlock:
                    raise
                data["locked"] = True
                game.sampling = False
            else:
                data.update(result_fields(game.perform(song.seconds), song))
                game.back()
                log = game.read_log()
                data.update(frame_metrics(log))
                if song.trial:
                    refresh.check_song(log, data, song.trial)
                    if song.trial.meter == "timing":
                        game.read_capture(log)
            if group and not group.last and not data.get("locked"):
                group.previous = game
            else:
                game.quit()
    except ERRORS as error:
        if group and group.previous is game:
            group.previous = None
        if isinstance(error, InterruptedByHeat):
            data["heat_interrupted"] = True
        if isinstance(error, (StopSegment, memory.OverBudget)):
            data["stop_segment"] = True
        game.failure(error)
    except KeyboardInterrupt:
        game.failure(ValueError("用户中断本次测试"))
        raise
    finally:
        try:
            if isinstance(game.recorder, refresh.Temperature):
                data.update(samples=0, temperatures=game.recorder.rows)
                if game.recorder.rows:
                    data.update(battery_c=max(r["battery_c"] for r in game.recorder.rows),
                                thermal=max(r["thermal"] for r in game.recorder.rows))
            else:
                summarize_memory(game)
            if "player_before" in data:
                data["player_after"] = player_hashes(target)
                if data["player_after"] != data["player_before"]:
                    data["stop_segment"] = True
                    raise ValueError("玩家存档、成绩或会话摘要发生变化")
            if not data["failure"] and not data.get("locked"):
                if isinstance(game.recorder, refresh.Temperature):
                    if not data["temperatures"]:
                        raise ValueError("帧率场缺少温度样本")
                elif not data["peak"]:
                    raise ValueError("整场缺少内存样本")
                verdict(data, scores)
        except ERRORS as error:
            data["failure"] = "，".join(filter(None, [data["failure"], str(error)]))
        # 玩家区后验必须做完。用记录有效时间的同一次读数判超时，不能先四舍五入。
        measured = target.active_now()
        data.update(timings(target, start, wall, measured=measured), cooling_count=len(data["cooling"]))
        if measured > end:
            data["stop_segment"] = True
        if measured > game.deadline and not data["failure"]:
            if group and group.previous is game:
                group.previous = None
            game.failure(TimeoutError("阶段有效时间超时" if measured > end else "整首有效时间超时"))
        write_result(folder, data)
    return data


def play_one(target, folder, song, scores, end, group=None):
    start, wall = target.active_now(), time.monotonic()
    first = attempt(target, folder / "first", song, scores, end, group, allow_unlock=song.difficulty == "Extreme")
    row, attempts = first, ["first"]
    cooling_count = first["cooling_count"]
    if not row["failure"] and row.get("locked"):
        # 解锁和正式场单独计时、单独保存，困难结算后必须再读极限列表。
        hard = replace(song, difficulty="Hard", mode="judge", delay_ms=0, reason="先通关困难解锁极限")
        setup = play_one(target, folder / "unlock", hard, scores, end)
        attempts.append("unlock")
        cooling_count += setup["total"]["cooling_count"]
        if setup["failure"]:
            row["failure"] = "解锁困难失败，" + setup["failure"]
            row["stop_segment"] = setup.get("stop_segment", False)
        else:
            row = attempt(target, folder / "unlocked", song, scores, end, group)
            attempts.append("unlocked")
            cooling_count += row["cooling_count"]
    if row.get("heat_interrupted") and not row.get("stop_segment"):
        # 热中断的游戏已经停止。只重打一场，第二次中断保留未过结果。
        row = attempt(target, folder / "retry", song, scores, end, group)
        attempts.append("retry")
        cooling_count += row["cooling_count"]
    row.update(folder=folder.name, attempts=attempts,
               total=dict(cooling_count=cooling_count, **timings(target, start, wall)))
    write_result(folder, row)
    return row


def verified_target(cfg):
    target = phone.connect(cfg, log_card=None)
    package = cfg.build / "android/app/outputs/apk/debug/app-debug.apk"
    if not package.is_file() or not target.same_apk(package):
        raise ValueError("测试机需要当前调试包，请先执行 run --no-launch")
    expected = manifest.digest(cfg.build / "generated/manifest.json")
    result = target.shell(f"sha256sum {phone.ROOT}/generated/manifest.json", timeout=5).split()
    if not result or result[0] != expected:
        raise ValueError("设备清单与本机不符，请先执行 run --no-launch")
    target.provenance = dict(apk_sha256=manifest.digest(package), manifest_sha256=expected)
    return target


def run(args):
    cfg = config.load(require_inputs=False)
    songs = playlist(args, cfg.profile)
    scores = {(int(r["pv"]), r["difficulty"]): Benchmark(int(r["notes"]), int(r["score"]),
                                                          int(r["max_mib"]) if r["max_mib"] != "-" else None)
              for r in table(cfg.profile / "play-check.tsv")}
    if args.frames:
        if args.inputs or any(song.mode != "judge" for _, song in songs):
            raise ValueError("帧率验收只接受判定模式")
        songs = [(i, replace(song, trial=refresh.Trial(args.frames))) for i, song in songs]
        scores = {key: replace(item, max_mib=None) for key, item in scores.items()}
    prefix = "play" if args.stage is None else f"accept-{args.stage}"
    if args.inputs:
        prefix += "-inputs"
    root = cfg.logs / args.card / f"{prefix}-{time.time_ns()}"
    root.mkdir(parents=True)
    print(f"演奏记录 {root}", flush=True)
    try:
        target = verified_target(cfg)
    except ERRORS as error:
        write_result(root, {"failure": str(error), "stop_segment": True})
        raise
    group = Group() if args.inputs else None
    start, wall = target.active_now(), time.monotonic()
    end = start + (900 if args.inputs else 4500) if args.stage is not None else math.inf
    rows = []
    try:
        for index, song in songs:
            if group:
                group.last = index == songs[-1][0]
            folder = root / f"{index:02d}-{song.pv}-{song.difficulty}"
            row = play_one(target, folder, song, scores, end, group)
            if group and song.delay_ms and not row["failure"]:
                compare_delay(row, rows)
                write_result(folder, row)
            rows.append(row)
            if args.stage is None:
                write_result(root, row)
            else:
                sessions = {(r.get("pid"), r.get("started")) for r in rows}
                same = (len(sessions) == 1 and None not in next(iter(sessions))
                        and all(len(r["attempts"]) == 1 for r in rows))
                # 分段汇总还要计入写单场记录和比较延迟的用时。
                measured = target.active_now()
                elapsed = timings(target, start, wall, measured=measured)
                if measured > end and not row.get("stop_segment"):
                    row["stop_segment"] = True
                    row["failure"] = row["failure"] or "阶段有效时间超时"
                    write_result(folder, row)
                result = dict(songs=rows, same_process=same, provenance=row["provenance"], active_raw_s=measured - start,
                              cooling_count=sum(r["total"]["cooling_count"] for r in rows), **elapsed)
                write_result(root, result)
            outcome = row["failure"] or f"COOL {row['cool']}/{row['notes']}，分数 {row['score']}"
            print(f"{index} 曲号 {song.pv} {song.difficulty}，{song.mode} 延迟 {song.delay_ms} 毫秒，{outcome}", flush=True)
            if row.get("stop_segment") or (args.frames and row["failure"]):
                break
    finally:
        if group and group.previous and group.previous.owned:
            group.previous.stop()
    if any(item["failure"] for item in rows):
        raise SystemExit(1)


def compare_delay(late, rows):
    normal = next((r for r in rows if r["pv"] == late["pv"] and r["difficulty"] == late["difficulty"]
                   and r["mode"] == "input" and r["delay_ms"] == 0 and not r["failure"]), None)
    if not normal or normal["notes"] != late["notes"]:
        late["failure"] = "没有同曲同谱且音符数一致的准时输入记录"
        return
    late["cool_reduction"] = normal["cool"] - late["cool"]
    late["cool_drop_percent"] = round(100 * late["cool_reduction"] / normal["notes"], 2)
    if late["cool_reduction"] <= 0:
        late["failure"] = "晚 60 毫秒后 COOL 未减少"
