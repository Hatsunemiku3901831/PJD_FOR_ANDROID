"""调试包同一进程巡检。保留每一段的原始证据，在边界恢复原菜单。"""

import re
import time
from pathlib import Path

from pjd import config, play, play_device as dev, tour_report as report, tour_textures as tex
from pjd.tour_game import TourGame


def commands(sub):
    task = sub.add_parser("tour", help="同一进程巡检六十首，或将三首整曲循环三轮")
    task.add_argument("kind", choices=("warm", "scan", "repeat", *report.SHORT),
                      help="warm 校准，six 六首，restart 同曲重开十次，twenty 首尾同曲二十场，"
                           "vanilla 原版二十首不同曲，scan 六十首，repeat 整曲循环")
    task.add_argument("--card", required=True, help="日志所属卡号")
    history = task.add_mutually_exclusive_group()
    history.add_argument("--resume", help="上次打印的本组目录名，从同一会话接续下一段")
    history.add_argument("--warm", help="同包校准与试跑通过的目录名")
    task.add_argument("--all", action="store_true", help="自动续完剩余各段")
    task.set_defaults(run=run)
    review = sub.add_parser("tour-report", help="从巡检原文复算，不连接设备")
    review.add_argument("folder", type=Path)
    review.set_defaults(run=report.review)
    fps = sub.add_parser("tour-fps", help="单独复核阶段一十场的帧率，不连接设备")
    fps.add_argument("campaign", type=Path, help="本轮已完成的三首三轮目录，用于核对包和原玩家区")
    fps.add_argument("folders", type=Path, nargs="+", help="按次序给出已完成的 accept-1 目录")
    fps.set_defaults(run=report.check_fps)


def run(args):
    cfg = config.load(require_inputs=False)
    sections = report.sections(cfg.profile, args.kind)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", args.card):
        raise ValueError("无效的卡号")
    if bool(args.warm or args.resume) != (args.kind != "warm"):
        raise ValueError("首次正式巡检请用 --warm 指定校准记录，预热本身不接续旧记录")
    target = play.verified_target(cfg)
    host = tex.host_layout(cfg, cfg.build / "android/app/outputs/apk/debug/app-debug.apk")
    folder, history, warm = campaign(cfg.logs / args.card, args, target.provenance, sections)
    print(f"巡检记录 {folder}", flush=True)
    scores = report.scores(cfg.profile)
    start = len(history)
    stop = len(sections) if args.all else max(start + 1, 2 if args.kind == "repeat" else 1)
    meter = None
    for index in range(start, stop):
        keep_awake = args.kind == "repeat" and index == 0
        section, meter = measure(target, host, meter, folder, history, sections[index], scores,
                                 args.kind, index + 1 == len(sections), keep_awake)
        history.append(section)
        result = dict(kind=args.kind, provenance=target.provenance, warm=warm, segments=len(history), last=section["folder"],
                      failure=section["failure"], complete=len(history) == len(sections) and not section["failure"])
        play.write_result(folder, result)
        if result["failure"]:
            raise SystemExit("巡检失败，本组不得接续，" + result["failure"])
        print(f"第 {index + 1} 段，有效 {section['effective_s']} 秒，候温 {section['cooling_count']} 次", flush=True)
        if section["sleeping"] and index + 1 < stop:
            # 外屏刚进入 Dozing 时立即唤醒会卡在锁屏。与逐段实测采用相同的熄屏间隔。
            time.sleep(15)
    if len(history) < len(sections):
        print(f"已熄屏，后续使用 tour {args.kind} --card {args.card} --resume {folder.name}", flush=True)
        return
    result.update(report.compute(folder, history, args.kind))
    (folder / "summary.tsv").write_text(report.table(history), "utf-8", newline="\n")
    play.write_result(folder, result)
    report.show(result)
    if not result["passed"]:
        raise SystemExit("巡检未通过，详见 result.json")


def campaign(base, args, provenance, sections):
    prior = args.resume or args.warm
    if prior:
        kind = args.kind if args.resume else "warm"
        if not re.fullmatch(fr"tour-{kind}-\d+", prior):
            raise ValueError("请给出相应巡检的目录名")
        folder = base / prior
        info = report.read(folder)
        if info["kind"] != kind or info["provenance"] != provenance:
            raise ValueError("当前 APK 或生成清单与原会话不同，须重新校准")
        if args.resume:
            if info["failure"] or info["complete"]:
                raise ValueError("失败或已结束的整轮不得接续")
            history = report.history(folder, sections, info)
            if not history[-1]["sleeping"]:
                raise ValueError("上一段没有在选曲页熄屏，不得接续")
            return folder, history, info["warm"]
        if not info.get("passed") or not info["complete"] or not info.get("calibrated"):
            raise ValueError("预热校准与试跑未通过")
    folder = base / f"tour-{args.kind}-{time.time_ns()}"
    folder.mkdir(parents=True)
    print(f"新建 {folder.name}，预热记录 {args.warm or '本次校准'}", flush=True)
    return folder, [], args.warm


def measure(target, host, meter, root, history, songs, scores, kind, last, keep_awake):
    number = len(history) + 1
    folder = root / f"{number:02d}"
    folder.mkdir()
    start, wall = target.active_now(), time.monotonic()
    previous = history[-1]["songs"][-1] if history else None
    old = [r for section in history for r in section["songs"]]
    section = dict(folder=folder.name, provenance=target.provenance, songs=[], failure=None, sleeping=False,
                   start_ms=time.time_ns() // 1_000_000)
    limit = 1200 if kind in report.SHORT else report.LIMIT
    for i, song in enumerate(songs):
        final = i + 1 == len(songs)
        sleep = final and not keep_awake and not last
        resume = history[-1]["sleeping"] if not i and history else None
        data = dict(folder=f"{i + 1:02d}-{song.pv}-{song.difficulty}", pv=song.pv, difficulty=song.difficulty,
                    seconds=song.seconds, mode=song.mode, delay_ms=song.delay_ms, provenance=target.provenance,
                    failure=None, peak=None)
        game = TourGame(target, folder / data["folder"], data, start + limit)
        game.folder.mkdir()
        meter = visit(game, song, scores, meter, host, previous, kind, resume, sleep, last and final)
        section["songs"].append(data)
        play.write_result(game.folder, data)
        try:
            if not data["failure"]:
                report.verify_session(old + section["songs"])
            elapsed = target.active_now()
            if elapsed > start + limit:
                raise TimeoutError(f"本段有效时间超过 {limit} 秒")
        except dev.ERRORS as error:
            if not data["failure"]:
                game.failure(error)
                play.write_result(game.folder, data)
            elapsed = target.active_now()
        section.update(play.timings(target, start, wall, measured=elapsed), active_raw_s=elapsed - start,
                       cooling_count=sum(len(item["cooling"]) for item in section["songs"]),
                       failure=data["failure"], sleeping=sleep and not data["failure"], end_ms=time.time_ns() // 1_000_000)
        play.write_result(folder, section)
        print(f"段 {number} 曲 {i + 1}，{song.pv} {song.difficulty}，{data['failure'] or '已回选曲'}", flush=True)
        if data["failure"]:
            break
        previous = data
    return section, meter


def visit(game, song, scores, meter, host, previous, kind, resume, sleep, finish):
    target, row = game.target, game.data
    start, wall = target.active_now(), time.monotonic()
    calibrating = kind == "warm" and previous is None
    row["limit_s"] = song.seconds + 120 + (420 if calibrating else 0)
    game.deadline = min(game.deadline, start + row["limit_s"])
    try:
        if start >= game.deadline:
            raise TimeoutError("本段有效时间已到")
        with target.stage("巡检场次", game.deadline - start):
            row["player_before"] = dev.player_hashes(target)
            if previous:
                if row["player_before"] != previous["player_after"]:
                    raise dev.StopSegment("接续前玩家区摘要已经改变")
                game.attach(previous, resume)
            else:
                game.launch(song.mode, song.delay_ms)
                game.enter()
            if not meter:
                meter = tex.Meter(game, host)
            if calibrating:
                with target.stage("纹理校准", 420):
                    row["calibration"] = tex.calibrate(game, meter)
                game.event("校准通过")
            game.inspect(song, kind != "repeat", meter)
            game.read_log()
            row.update(report.visit(game.folder, song, row, kind != "repeat", scores))
            if kind == "warm" and (not row["texture"] or not all(row["readings"].values())):
                raise ValueError("预热试跑必须核齐四次纹理读数")
            if finish:
                game.quit()
                query = f"grep -E 'no program |\\[RED\\] shader |images: [0-9]+ live,' {dev.LOG}"
                game.save_log("session.txt", query, 10)
            elif sleep:
                game.park()
    except dev.ERRORS as error:
        game.failure(error)
    except KeyboardInterrupt:
        game.failure(ValueError("用户中断本次测试"))
        raise
    finally:
        try:
            if "player_before" in row:
                row["player_after"] = dev.player_hashes(target)
                if row["player_before"] != row["player_after"]:
                    raise dev.StopSegment("玩家区前后摘要发生变化")
        except dev.ERRORS as error:
            if not row["failure"]:
                game.failure(error)
            else:
                row["failure"] += "，" + str(error)
        try:
            play.summarize_memory(game)
            if not row["failure"]:
                row.update(report.components(game.recorder.rows))
        except dev.ERRORS as error:
            if not row["failure"]:
                game.failure(error)
        measured = target.active_now()
        row.update(play.timings(target, start, wall, measured=measured), cooling_count=len(row["cooling"]))
        if measured > game.deadline and not row["failure"]:
            game.failure(TimeoutError("巡检场次或本段有效时间超时"))
    return meter
