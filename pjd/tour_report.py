"""同一测试会话的短曲巡检与整曲三轮。汇总只取原始峰值及其同秒分项。"""

import csv
import io
import json
import re
from fractions import Fraction

from PIL import Image

from pjd import memory, play, play_device as dev

SHORT = ("six", "restart", "twenty", "vanilla")
ROUNDS = 3
LIMIT = 25 * 60
FIELDS = {"total": "corrected_kib", "buffers": "dmabuf_kib", "gl": "category_GL mtrack_kib",
          "unknown": "category_Unknown_kib", "native": "category_Native Heap_kib"}


def sections(profile, kind):
    rows = play.table(profile / "tour.tsv")
    if len(rows) != 60 or len({int(r["pv"]) for r in rows}) != 60 or any(
            r["difficulty"] != "Hard" or int(r["pv"]) < 1 for r in rows):
        raise ValueError("巡检名单须为 60 首不同的困难曲")
    if kind in ("scan", "warm", *SHORT):
        songs = [play.Song(int(r["pv"]), r["difficulty"], 20, r["reason"]) for r in rows]
        if kind in SHORT:
            if kind == "vanilla":
                return [songs[:10], songs[10:20]]
            by_id = {s.pv: s for s in songs}
            if kind == "restart":
                return [[play.Song(40, "Extreme", 20)] * 11]
            if kind == "six":
                return [[by_id[n] for n in (48, 728, 609, 637, 631, 48)]]
            twenty = songs[:14] + [by_id[n] for n in (609, 637, 631, 268, 266, 48)]
            return [twenty[:10], twenty[10:]]
        if kind == "warm":
            fixed = [s for s, r in zip(songs, rows) if r["round"] == "Hard"]
            if len(fixed) != 2:
                raise ValueError("预热试跑缺少两首固定困难曲")
            return [[songs[0], *fixed]]
        return [songs[i:i + 10] for i in range(0, 60, 10)]
    # 与单曲命令一样，同一曲号的各档共用结束时刻。
    lengths = {int(r["pv"]): float(r["seconds"]) for r in play.table(profile / "accept.tsv")}
    trio = [r for r in rows if r["round"]]
    if [r["round"] for r in trio] != ["Extreme", "Hard", "Hard"] or any(
            int(r["pv"]) not in lengths for r in trio):
        raise ValueError("三首整曲的次序、难度或时长表不完整")
    return [[play.Song(int(r["pv"]), r["round"], lengths[int(r["pv"])], r["reason"])
             for r in trio] for _ in range(ROUNDS)]


def fit(rows, field):
    """等间距最小二乘拟合。保留精确的斜率及均值，比较以后才舍入。"""
    values = [r["peak"][field] for r in rows]
    n = len(values)
    centered = [2 * i - (n - 1) for i in range(n)]
    slope = Fraction(2 * sum(x * y for x, y in zip(centered, values)), sum(x * x for x in centered) * 1024)
    return slope, Fraction(sum(values), n * 1024)


def trend(kind, rows):
    if len(rows) != (60 if kind == "scan" else ROUNDS * 3):
        raise ValueError("缺场次，不能拟合完整巡检或三轮结果")
    if len({(r["pid"], r["started"]) for r in rows}) != 1:
        raise ValueError("会话已更换，不得拼接")
    peak = max(r["peak"]["corrected_kib"] for r in rows)
    result = dict(peak_mib=peak / 1024, memory_ok=peak <= 2560 * 1024, over_3072=peak > 3072 * 1024)
    if kind == "scan":
        points = rows[-20:]
        first = max(row["peak"]["corrected_kib"] for row in rows[:20])
        result.update(first_20_mib=first / 1024, memory_ok=first <= 2560 * 1024 and not result["over_3072"])
        if len({r["pv"] for r in rows}) != 60:
            raise ValueError("巡检曲号重复")
    else:
        groups = [rows[i:i + 3] for i in range(3, 9, 3)]
        points = [max(group, key=lambda r: r["peak"]["corrected_kib"]) for group in groups]
        per_song = {str(s[0]["pv"]): fit(s, FIELDS["total"])[0] for s in zip(*groups)}
        result["per_song"] = {k: float(v) for k, v in per_song.items()}
    values = {name: fit(points, field) for name, field in FIELDS.items()}
    result["slopes"] = {name: float(pair[0]) for name, pair in values.items()}
    slope, mean = values["total"]
    result["investigate"] = slope > 3 or (kind == "repeat" and any(s > 3 for s in per_song.values()))
    if kind == "scan":
        result["forecast_251_mib"] = float(mean + (251 - Fraction(41 + 60, 2)) * slope)
        result["growth"] = [name for name in ("buffers", "gl", "unknown", "native") if values[name][0] > 0]
    if result["over_3072"]:
        result["action"] = "超过 3072 MiB，立即停止并报告用户"
    elif not result["memory_ok"]:
        result["action"] = "首二十场超线，复查分项" if kind == "scan" else "三首整曲超线，留原始分项复查"
    else:
        result["action"] = "另开增长排查，内存通过" if result["investigate"] else "内存通过"
    return result


def textures(log):
    pattern = r"([\d.]+)s [^\n]*?images: (\d+) live, (\d+) MB of textures"
    return [dict(at_s=float(t), live=int(n), mib=int(mib)) for t, n, mib in re.findall(pattern, log)]


def missing_shaders(log):
    pattern = (r"\[RED\] shader ([\da-fA-F]{16})(?:(?: \(stage \d+\))? is not in the bundle"
               r"|: [^\n]*left out as if missing)")
    return sorted({key.lower() for key in re.findall(pattern, log)})


def picture(path):
    with Image.open(path) as image:
        w, h = image.size
        # 不用边框、仪表和系统状态栏的颜色证明曲目已有画面。
        area = image.crop((w // 4, h // 6, 3 * w // 4, 5 * h // 6))
        low, high = area.convert("L").getextrema()
        if low == high:
            raise ValueError(f"{path.name} 演奏区域为纯色")
        return [w, h]


def read(folder):
    return json.loads((folder / "result.json").read_text("utf-8"))


def active_seconds(start, end, pauses):
    cursor, duration = start, 0
    for a, b in sorted(pauses):
        duration += max(0, min(a, end) - cursor)
        cursor = max(cursor, b)
    return round(duration + max(0, end - cursor), 3)


def visit(folder, song, row, short, scores):
    """对新场的实际日志复核选曲、演奏和退出，后续离线复算也走这里。"""
    from pjd import tour_textures as tex

    log = (folder / "log.txt").read_text("utf-8", errors="replace")
    before, entered, body = log.partition("[play] begin")
    played, returned, tail = body.partition("[play] return")
    if not entered or not returned or "[play] begin" in body or "[play] return" in before or "[play] return" in tail:
        raise ValueError("本场缺唯一的开始及回到选曲事件")
    if "[play] controls autoplay=judge delay=0" not in before:
        raise ValueError("首次判定前没有本次判定模式的生效记录")
    _, selected = dev.position(tail)
    if selected["pv"] != song.pv or dev.level(selected) != dev.LEVELS.index(song.difficulty):
        raise ValueError("返回的曲号或难度与本曲不一致")
    markers = re.findall(r"([\d.]+)s \[play\] (begin|return|result)\b", log)
    expected = ["begin", "return"] if short else ["begin", "result", "return"]
    if [name for _, name in markers] != expected:
        raise ValueError(f"本场演奏事件不符，应为 {expected}")
    begin, back = float(markers[0][0]), float(markers[-1][0])
    confirms = re.findall(r"([\d.]+)s DM_CTL: press 0x1 ", before.rpartition("[play] select ")[2] or before)
    if not confirms:
        raise ValueError("本曲没有确认进歌的手柄事件")
    data = dict(begin_s=begin, return_s=back, confirm_s=float(confirms[0]), images=textures(log),
                missing=missing_shaders(log), programs=programs(log))
    if "calibration" in row:
        pairs = row["calibration"]
        marks = [pair["mark"] for pair in pairs]
        if len(marks) != 3 or not any(data["images"][i:i + 3] == marks for i in range(len(data["images"]))):
            raise ValueError("没有连续三条原始 images: 校准记录")
        for pair in pairs:
            for name in ("before", "after"):
                obs = pair[name]
                if tex.sample(log, obs["index"], (row["pid"], row["started"]), obs["label"]) != obs:
                    raise ValueError("纹理校准与本进程的原始回报不一致")
    if short:
        plus = re.findall(r"([\d.]+)s DM_CTL: press 0x400 ", played)
        if len(plus) != 1:
            raise ValueError("短场缺唯一的退歌键事件")
        end = float(plus[0])
        data["exit_s"] = end
        data["screen"] = picture(folder / "play.png")
    else:
        end = float(markers[1][0])
        data["result_s"] = end
        data["screen"] = picture(folder / "result.png")
        data.update(play.result_fields(log, song))
        play.verdict(dict(data, mode="judge"), scores)
    if not data["confirm_s"] <= begin < end < back:
        raise ValueError("进歌、首判、退出和返回事件时间不符")
    data.update(play.frame_window(log, begin, end, exclude=row["exclude"], allow_empty=short))
    data["pauses"] = [list(interval) for interval in data["pauses"]]
    if data["fps"] is None:
        data["fps_note"] = "演奏期内没有完整的未跨暂停上屏窗口，详见本场 log.txt"
    data.update(playing_s=active_seconds(begin, end, data["pauses"]), leaving_s=round(back - end, 3),
                loading_s=round(begin - data["confirm_s"], 3))
    if short and data["playing_s"] < 20:
        raise ValueError(f"本场有效演奏仅 {data['playing_s']} 秒")
    readings = []
    for label, saved in row["readings"].items():
        if saved is None:
            continue
        actual = tex.sample(log, saved["index"], (row["pid"], row["started"]), label)
        if saved != actual:
            raise ValueError(f"{label}的纹理统计与原始日志不一致")
        readings.append(actual)
    data.update(tex.in_song(readings, row["pid"], row["started"], begin, end))
    return data


def programs(log):
    return [int(n) for n in re.findall(r"replay up to present \d+:[^\n]*no program (\d+),", log)]


def components(samples):
    """各项使用总峰值那一秒，不叠加不同秒的分项。"""
    peak = max(samples, key=lambda r: r["corrected_kib"])
    missing = set(FIELDS.values()) - peak.keys()
    if missing:
        raise ValueError("峰值内存缺少分项 " + "、".join(sorted(missing)))
    stages = {}
    for row in samples:
        stage = row["stage"]
        stages[stage] = max(stages.get(stage, 0), row["corrected_kib"])
    return dict(components_mib={name: peak[field] / 1024 for name, field in FIELDS.items()},
                stage_peaks_mib={k: v / 1024 for k, v in stages.items()})


def scores(profile):
    # 单曲 268 的内存上限由 B8 独立验收。巡检另按同一进程的整组峰值查阶梯表。
    return {(int(r["pv"]), r["difficulty"]): play.Benchmark(int(r["notes"]), int(r["score"]))
            for r in play.table(profile / "play-check.tsv")}


def verify_session(rows):
    first = rows[0]
    previous = None
    for row in rows:
        if not first["pid"] or not first["started"] or (row["pid"], row["started"]) != (first["pid"], first["started"]):
            raise ValueError("会话或 PID 变化，整轮作废")
        if row["memory_config"] != dev.BASELINE or row["provenance"] != first["provenance"]:
            raise ValueError("包、清单或内存配置已变，整轮作废")
        if row["player_before"] != first["player_before"] or row["player_after"] != first["player_before"]:
            raise ValueError("玩家区前后或跨段摘要发生变化，整轮作废")
        for reading in row["readings"].values():
            if reading is None:
                continue
            if previous is not None and reading["frame"] < previous:
                raise ValueError("跨曲纹理帧计数倒退")
            previous = reading["frame"]


def shader_check(rows, log):
    counts = programs(log)
    if not counts:
        raise ValueError("整轮日志没有 no program 累计数")
    missing = missing_shaders(log)
    previous, suspects = 0, set()
    for i, row in enumerate(rows, 1):
        if row["missing"]:
            suspects.add(i)
        values = row["programs"]
        if values:
            if values[0] > previous:
                suspects.update((max(1, i - 1), i))
            if max(values) > values[0]:
                suspects.add(i)
            previous = values[-1]
    if max(counts) > previous:
        suspects.add(len(rows))
    return dict(no_program=max(counts), missing=missing, suspect_positions=sorted(suspects),
                shaders_ok=not any(counts) and not missing and not suspects)


def summary(kind, rows, log):
    verify_session(rows)
    missing = [i for i, row in enumerate(rows, 1) if row["texture"] is None]
    result = dict(provenance=rows[0]["provenance"], kind=kind, pid=rows[0]["pid"], started=rows[0]["started"],
                  songs=len(rows), cooling_count=sum(len(row["cooling"]) for row in rows),
                  missing_textures=missing, missing_windows=[i for i, r in enumerate(rows, 1) if r["fps"] is None],
                  **shader_check(rows, log))
    if kind in SHORT:
        peak = max(r["peak"]["corrected_kib"] for r in rows)
        if kind == "vanilla" and (len(rows) != 20 or len({r["pv"] for r in rows}) != 20):
            raise ValueError("原版巡检必须是 20 首不同的歌")
        limit = 2560 if kind == "vanilla" else 3072
        result.update(peak_mib=peak / 1024, memory_ok=peak <= limit * 1024, within_2560=peak <= 2560 * 1024)
        if kind == "restart":
            result["slopes"] = {name: float(fit(rows, field)[0]) for name, field in FIELDS.items()}
    elif kind != "warm":
        result.update(trend(kind, rows))
    if kind == "repeat":
        # 首场只有明确记录为未启动的候温可以排除。已有进程时阶段名也可能是“启动”。
        first = rows[0]
        interrupted = any(wait.get("pid", first["pid"]) is not None for wait in first["cooling"])
        result["first_two_uninterrupted"] = not (
            interrupted or any(r["cooling"] for r in rows[1:6]) or any(r["pauses"] for r in rows[:6]))
    result["passed"] = result.get("memory_ok", True) and not missing and result["shaders_ok"]
    return result


def history(folder, plan, info):
    count = info["segments"]
    if not 1 <= count <= len(plan) or info["failure"]:
        raise ValueError("本轮段数错误或已有失败，不能拼接")
    parts = []
    for index, songs in enumerate(plan[:count], 1):
        name = f"{index:02d}"
        segment = read(folder / name)
        if segment["folder"] != name or segment["failure"] or segment["provenance"] != info["provenance"]:
            raise ValueError(f"第 {index} 段已有失败或包和清单变化")
        if segment["active_raw_s"] > (1200 if info["kind"] in SHORT else LIMIT) or round(segment["active_raw_s"], 3) != segment["effective_s"]:
            raise ValueError(f"第 {index} 段有效时间超限或不符")
        expected = [(s.pv, s.difficulty, s.mode) for s in songs]
        if [(r["pv"], r["difficulty"], r["mode"]) for r in segment["songs"]] != expected:
            raise ValueError(f"第 {index} 段名单与固定次序不符")
        for i, (row, song) in enumerate(zip(segment["songs"], songs), 1):
            expected_folder = f"{i:02d}-{song.pv}-{song.difficulty}"
            if row["folder"] != expected_folder or row != read(folder / name / expected_folder):
                raise ValueError(f"第 {index} 段第 {i} 首原记录不符")
            if row["failure"] or row["provenance"] != info["provenance"]:
                raise ValueError(f"第 {index} 段第 {i} 首失败或包发生变化")
        parts.append(segment)
    verify_session([r for part in parts for r in part["songs"]])
    return parts


def compute(folder, parts, kind):
    rows = [r for part in parts for r in part["songs"]]
    log = (folder / parts[-1]["folder"] / rows[-1]["folder"] / "session.txt").read_text("utf-8", errors="replace")
    result = summary(kind, rows, log)
    result["duration"] = [{k: part[k] for k in ("folder", "effective_s", "wall_s", "cooling_s", "cooling_count")}
                          for part in parts]
    if kind == "warm":
        from pjd.tour_textures import brackets

        checks = rows[0]["calibration"]
        result["calibrated"] = len(checks) == 3 and all(brackets(**pair) for pair in checks)
        result["passed"] &= result["calibrated"] and all(len(r["readings"]) == 4 and all(r["readings"].values())
                                                         for r in rows)
    return result


def raw_samples(folder, row):
    source = folder / "memory"
    saved = [json.loads(line) for line in (source / "samples.jsonl").read_text("utf-8").splitlines()]
    steps = [json.loads(line) for line in (folder / "steps.jsonl").read_text("utf-8").splitlines()]
    count = 0
    due = None
    paused = stopped = False
    for step in steps:
        if step["event"] == "熄屏候温":
            paused = True
        elif step["event"] == "候温结束":
            paused = False
            due = None
        elif step["event"] == "停止取样":
            if step["observed"] - step["next_due"] >= 1 or (due is not None and due != step["next_due"]):
                raise ValueError("返回选曲前漏采末秒")
            stopped = True
        elif step["event"] == "取样开始":
            if paused or stopped or step["second"] != count or not 0 <= step["actual"] - step["due"] < 1:
                raise ValueError(f"第 {count} 秒采样越界")
            if due is not None and step["due"] != due:
                raise ValueError(f"第 {count} 秒采样时钟跳变")
            count += 1
            due = step["due"] + 1
    if not stopped or paused or not saved or count != len(saved) or count != row["samples"]:
        raise ValueError(f"{folder.name} 采样数量或停止位置不符")
    for second, item in enumerate(saved):
        raw = (source / f"{second:05d}.log").read_text("utf-8")
        current = memory.parse(raw, second, row["pid"])
        for key, value in current.items():
            if key != "fps" and item[key] != value:
                raise ValueError(f"{folder.name} 第 {second} 秒 {key} 与原始样本不符")
    return saved


def review(args):
    from pjd import config

    info = read(args.folder)
    if not info["complete"] or not info.get("provenance"):
        raise ValueError("只复算同包、已完成的整轮记录")
    kind = info["kind"]
    plan = sections(config.PROFILE, kind)
    parts = history(args.folder, plan, info)
    if len(parts) != len(plan):
        raise ValueError("整轮尚未结束")
    expected = scores(config.PROFILE)
    for segment, songs in zip(parts, plan):
        for row, song in zip(segment["songs"], songs):
            folder = args.folder / segment["folder"] / row["folder"]
            samples = raw_samples(folder, row)
            actual = visit(folder, song, row, kind != "repeat", expected)
            actual.update(components(samples), peak=max(samples, key=lambda x: x["corrected_kib"]))
            for key, value in actual.items():
                if row[key] != value:
                    raise ValueError(f"{folder.name} 的 {key} 与原文复算不符")
    computed = compute(args.folder, parts, kind)
    if (args.folder / "summary.tsv").read_text("utf-8") != table(parts):
        raise ValueError("逐曲分项表与原文复算不符")
    if any(info[k] != value for k, value in computed.items()):
        raise ValueError("整轮复算与原结果不符")
    show(computed)
    if not computed["passed"]:
        raise SystemExit("原文复算一致，本组未通过")
    print("本组原始样本与复算结果一致")


def table(parts):
    stream = io.StringIO()
    writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
    writer.writerow(("segment", "song", "pv", "difficulty", "pid", "started", "peak_stage", "peak_second",
                     "total_mib", "buffers_mib", "gl_mib", "unknown_mib", "native_mib", "loading_s", "playing_s",
                     "leaving_s", "textures", "texture_mib", "texture_at_s", "texture_max_mib", "fps", "windows",
                     "long_frames", "missing_shaders", "no_program", "cooling_count", "effective_s", "wall_s",
                     "apk_sha256", "manifest_sha256"))
    for part in parts:
        for i, r in enumerate(part["songs"], 1):
            tex = r["texture"] or {}
            writer.writerow((part["folder"], i, r["pv"], r["difficulty"], r["pid"], r["started"], r["peak"]["stage"],
                             r["peak"]["second"], *(r["components_mib"][k] for k in FIELDS),
                             r["loading_s"], r["playing_s"], r["leaving_s"], tex.get("live"), tex.get("mib"),
                             tex.get("at_s"), (r["texture_max"] or {}).get("mib"), r["fps"], r["windows"],
                             r["long_frames"], len(r["missing"]), max(r["programs"], default=None),
                             r["cooling_count"], r["effective_s"], r["wall_s"], r["provenance"]["apk_sha256"],
                             r["provenance"]["manifest_sha256"]))
    return stream.getvalue()


def show(result):
    print(json.dumps(result, ensure_ascii=False, indent=2))


def check_fps(args):
    from pjd import config, refresh

    campaign = read(args.campaign)
    pins = campaign.get("provenance")
    if not pins or campaign["kind"] != "repeat" or not campaign["complete"]:
        raise ValueError("需要三首三轮完整记录和已验证的 APK 摘要")
    player = read(args.campaign / "01")["songs"][0]["player_before"]
    tracks = [s for s in play.table(config.PROFILE / "accept.tsv") if s["stage"] == "1"]
    results, elapsed, trial = [], 0, None
    for folder in args.folders:
        top = read(folder)
        if top.get("provenance") != pins:
            raise ValueError("十场记录缺 APK 摘要或不是本轮同一个包及清单")
        elapsed += top["active_raw_s"]
        for row in top["songs"]:
            i = len(results)
            if i >= len(tracks):
                raise ValueError("阶段一多于十场")
            song = tracks[i]
            if (row["pv"], row["difficulty"], row["mode"]) != (int(song["pv"]), song["difficulty"], "judge"):
                raise ValueError(f"第 {i + 1} 首曲号、难度或模式不符")
            if row.get("provenance") != pins or row["failure"] or not row["all_cool"]:
                raise ValueError(f"第 {i + 1} 首包、清单或结算不符")
            if not row["player_before"] == player == row["player_after"]:
                raise ValueError(f"第 {i + 1} 首玩家区摘要变化")
            settings = row.get("trial") or {}
            if trial is None and settings.get("hz") in (60, 120):
                trial = refresh.Trial(settings["hz"])
            if (trial is None or settings != vars(trial) or row.get("samples") != 0
                    or row.get("peak") is not None or not row.get("temperatures")):
                raise ValueError(f"第 {i + 1} 首须为同档、只采温度的帧率场")
            path = folder / row["folder"] / row["attempts"][-1] / "log.txt"
            log = path.read_text("utf-8", errors="replace")
            values = play.frame_metrics(log)
            try:
                refresh.startup(log, trial)
                refresh.check_song(log, values, trial)
            except dev.StopSegment as error:
                raise SystemExit(f"第 {i + 1} 首{error}") from error
            if values["fps"] != row["fps"]:
                raise ValueError(f"第 {i + 1} 首帧率与原文不符")
            results.append(dict(pv=row["pv"], difficulty=row["difficulty"], **values))
    if len(results) != 10 or elapsed > 4500:
        raise ValueError("要求按序完成十场，合计有效时间不超过 4500 秒")
    show(dict(provenance=pins, hz=trial.hz, songs=results, effective_s=elapsed, passed=True))
