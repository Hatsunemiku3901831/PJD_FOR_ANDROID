"""D4 全开、同进程长场与独立帧率场。plan 仅在电脑执行。"""

import argparse
import json
import time
from pathlib import Path

from pjd import config, eden_play, eden_roster, play, play_device as dev, refresh, sky
from pjd.showcase import ShowcaseGame
from pjd.work_verify import require
from tools import pack_expect, pack_verify, packs

OFFICIAL = {40: ("Extreme", 60.000), 266: ("Hard", 59.995), 268: ("Hard", 59.993)}
HEAVY = (701, 721, 829)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("plan", "install", "memory", "frames", "manager", "off"))
    parser.add_argument("--summary", required=True, type=Path)
    parser.add_argument("--sample", type=Path)
    parser.add_argument("--resume", type=Path)
    parser.add_argument("--hz", type=int, choices=(60, 120), default=60)
    args = parser.parse_args()
    cfg = config.load()
    summary = args.summary.resolve()
    expected = pack_expect.expectations(cfg)
    route = plan(summary, expected)
    if args.stage == "plan":
        packs.store(summary.parent / "stress-route.json", route)
        print("原件、引用实物、层内、最大单包、总需求", *(route[k] for k in
              ("source", "output", "published", "largest", "needed")))
        return
    if not args.sample or (args.stage == "install") == bool(args.resume):
        parser.error("各段需要 --sample，除 install 外还需 --resume")
    doc = json.loads((args.sample / "reference.json").read_bytes())
    logs = cfg.logs / "D4" / f"{args.stage}-{time.time_ns()}"
    print(logs, flush=True)
    target = play.verified_target(cfg)
    with sky.isolated(target, logs):
        trial = eden_play.Trial(target, logs, args.sample, doc, True)
        if args.resume:
            eden_play.resume(trial, args.resume)
        else:
            with target.stage("独立底", 1500):
                trial.build()
            with target.stage("导入与应用", 3600):
                install(cfg, trial, expected, route)
        verify(trial, expected, route)
        if args.stage == "memory":
            eden_play.sequence(trial, route["rows"], False, 6000)
        elif args.stage == "frames":
            with target.stage("独立帧率", 3600):
                for pv in OFFICIAL:
                    frames(trial, pv, args.hz)
        elif args.stage == "manager":
            manager(trial)
        elif args.stage == "off":
            with target.stage("停用对照", 1200):
                for row in expected.values():
                    trial.call("disable", id=row["id"])
                trial.call("apply")
                path = eden_play.current(trial)
                require(not trial.call("list")["pv"], "全停用后还显示导入曲")
                target.shell(dev.as_app(f"test ! -e {path}/files.map && test ! -s {path}/tables/roster.tsv"))
                boot(trial)


def plan(summary, expected):
    rounds = json.loads(summary.read_bytes())["组合"]
    require(len({r["folder"] for r in rounds}) == len(rounds) == 2, "需要两轮回归")
    current = rounds[0]
    first, second = [r["modes"]["all"] for r in rounds]
    require(first["signature"] == second["signature"], "两次全开结果不同")
    lab = summary.parent / current["folder"]
    listing = json.loads((lab / "all.json").read_bytes())
    roster = (lab / "all.tsv").read_bytes()
    pack_verify.verify(expected, listing, roster, "all")
    rows = selection(listing)
    sizes = [spec["bytes"] for spec in expected.values()]
    needed = sum(sizes) + first["bytes"] + max(sizes) + (2 << 30)
    return dict(source=sum(sizes), output=first["bytes"], published=first["published_bytes"],
                largest=max(sizes), needed=needed, rows=rows, roster=roster.decode())


def selection(listing):
    def official(pv):
        return dict(original=pv, slot=pv, key="official", highest=OFFICIAL[pv][0], brief=False)

    rows = [official(pv) for pv in OFFICIAL] + [official(268)]
    active = {}
    for pack in listing["packs"]:
        for s in pack["songs"]:
            if s["status"] != "ok":
                continue
            levels = {f"{c['difficulty']}.{c['edition']}" for c in s["charts"].values()}
            choices = [label for name, label in zip(eden_roster.LEVELS, eden_roster.LABELS) if name in levels]
            level = next((v for v in ("Hard", "Normal", "Easy") if v in choices), choices[-1])
            active[s["original"]] = dict(original=s["original"], slot=s["slot"], key=s["id"], short=level,
                                         highest="Extreme" if "Extreme" in choices else choices[-1], brief=True)
    require(len(active) == 211, "全开应有 211 首导入曲")
    for pv in HEAVY:
        song = active.pop(pv)
        require(song["highest"] == "Extreme", f"{pv} 缺指定档")
        rows.append(dict(song, brief=False))
    rows.extend(sorted(active.values(), key=lambda v: (v["short"] != "Hard", v["slot"]))[:60])
    return [dict(row, folder=f"{i:02}-pv-{row['original']}") for i, row in enumerate(rows, 1)]


def install(cfg, trial, expected, route):
    eden_play.space(trial.target, route["needed"])
    for name, spec in expected.items():
        eden_play.receive(trial, cfg.mods / name, spec["id"])
    trial.call("order", order=[p["id"] for p in expected.values()])
    trial.call("apply")
    verify(trial, expected, route)
    boot(trial)


def verify(trial, expected, route):
    listing = trial.call("list")
    require(not listing["pending"] and not listing["bootError"] and
            [p["id"] for p in listing["packs"] if p["enabled"]] == [p["id"] for p in expected.values()],
            "不是预定全开方案")
    root = eden_play.current(trial)
    roster = trial.target.exec_out(dev.as_app(f"cat {root}/tables/roster.tsv"))
    require(roster == route["roster"].encode(), "设备全开歌单与 K11 不同")


def boot(trial):
    folder = trial.logs / "boot"
    folder.mkdir()
    data = dict(mode="judge", delay_ms=0, without=False)
    game = eden_play.Game(trial.target, folder, data, trial.target.active_now() + 180)
    game.launch("judge", 0)
    game.enter()
    game.screenshot("menu.png")
    game.quit()
    game.read_log()
    play.write_result(folder, data)


def frames(trial, pv, hz):
    level, base = OFFICIAL[pv]
    folder = trial.logs / str(pv)
    folder.mkdir()
    data = dict(mode="judge", delay_ms=0, without=False)
    target = trial.target
    game = ShowcaseGame(target, folder, data, target.active_now() + 620, refresh.Trial(hz))
    try:
        game.launch("judge", 0)
        game.enter()
        game.select(pv, level)
        log = game.perform(480)
        data.update(play.result_fields(log, play.Song(pv, level, 480)), **play.frame_metrics(log))
        game.back()
        game.quit()
        require(data["all_cool"] and data["fps"] >= (base - .5 if hz == 60 else 118), "帧率或判定不合格")
    finally:
        play.write_result(folder, data)
        require(dev.player_hashes(target) == trial.probe.player, "玩家文件变化，立即停下")


def manager(trial):
    from concurrent.futures import ThreadPoolExecutor
    from pjd import work_probe

    target = trial.target
    folder = trial.logs / "management"
    folder.mkdir()
    data = dict(mode="judge", delay_ms=0, without=False)
    meter = work_probe.Probe(target, folder / "processes", "")
    game = eden_play.Game(target, folder, data, target.active_now() + 300)
    try:
        game.launch("judge", 0)
        game.enter()
        game.select(266, "Hard")
        game.begin_song()
        print("请从游戏菜单打开管理器，拖动列表，等记录完成再回游戏。", flush=True)
        game.wait("进入管理器", 60, lambda: game.poll() and not target.shell(dev.FOCUS, check=False).strip()
                  and meter.pid("") and meter.pid(":work"))
        with ThreadPoolExecutor(1) as pool:
            for name, suffix in (("manager", ""), ("worker", ":work")):
                pid = meter.pid(suffix)
                require(pid, f"{name} 已退出")
                result = pool.submit(meter.sample, pid, name)
                game.wait("取进程样本", 12, lambda: game.poll() and result.done())
                data[name + "_kib"] = result.result()
        print("请返回原游戏。", flush=True)
        game.wait("回到原游戏", 60, lambda: game.poll() and target.shell(dev.FOCUS, check=False).strip())
        require(game.alive() == str(game.pid), "切换前后台后游戏进程变化")
        play.summarize_memory(game)
        game.quit()
    finally:
        play.write_result(folder, data)
        require(dev.player_hashes(target) == trial.probe.player, "玩家文件变化，立即停止")


if __name__ == "__main__":
    main()
