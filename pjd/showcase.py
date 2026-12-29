"""D2 画面验收。prepare 和 check 只用电脑，run 才打开隔离调试入口。"""

import argparse
import json
import time
from pathlib import Path

from pjd import config, library_check, play, play_device, refresh, showcase_lab, sky
from pjd.manager_compare import IMPORTED
from pjd.showcase_cases import BAD, CASES, CORE, DOUBLE, GREEN, X, locate, motion
from pjd.sky_play import LibraryGame
from pjd.work_verify import require

GROUPS = {
    "movie": (30, ("still", "sky", "ex", "uhd", "900", "901", "902")),
    "scene": (45, ("restore", "trio", "screen", "x809", "x829", "core", "without")),
    "costume": (20, ("green",)),
    "frames": (45, DOUBLE),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("prepare")
    check = sub.add_parser("check")
    check.add_argument("summary", type=Path, help="K11 的 summary-*.json")
    run = sub.add_parser("run")
    run.add_argument("group", choices=GROUPS)
    run.add_argument("--sample", type=Path, required=True, help="D1 reference 目录")
    run.add_argument("--bad", type=Path, help="D2 prepare 目录")
    run.add_argument("--case", choices=CASES)
    run.add_argument("--hz", type=int, choices=(60, 120))
    args = parser.parse_args()
    cfg = config.load()
    if args.action == "prepare":
        return showcase_lab.prepare(cfg)
    if args.action == "check":
        return audit(cfg, args.summary)
    minutes, cases = GROUPS[args.group]
    if args.case and args.case not in cases:
        parser.error("指定曲目不在本段中")
    if (args.group == "frames") != bool(args.hz):
        parser.error("仅帧率段必须指定 --hz")
    cases = (args.case,) if args.case else cases
    if any(CASES[k].package == BAD for k in cases) and not args.bad:
        parser.error("坏影片需要 --bad")
    if args.case == "without":
        cases = ("core", "without")
    if args.case in ("sky", "ex", "uhd"):
        cases = tuple(dict.fromkeys(("still", "sky", args.case)))
    doc = json.loads((args.sample / "reference.json").read_bytes())
    logs = cfg.logs / "D2" / f"{args.group}-{time.time_ns()}"
    target = play.verified_target(cfg)
    with sky.isolated(target, logs):
        trial = sky.Trial(target, logs, args.sample, doc, True)
        with target.stage("准备独立底", 1500):
            trial.build()
        with target.stage(args.group, 60 * minutes):
            run_cases(cfg, trial, cases, args.bad, args.hz)
    print(f"证据在 {logs}。人物、舞台大屏、小图与衣装仍需看截图。")


def audit(cfg, summary):
    results = json.loads(summary.read_bytes())
    for run in results["组合"]:
        directory = summary.parent / run["folder"]
        states = {name: json.loads((directory / f"{name}.json").read_bytes())
                  for name in ("all", "swap", "no-core")}
        for label, case in CASES.items():
            if case.package == BAD:
                continue
            identity = library_check._identity(cfg.mods / case.package)
            mode = "swap" if case.package == X else "no-core" if label == "without" else "all"
            print(directory.name, label, case.original, locate(case, identity, states[mode]))
    require(len({x["folder"] for x in results["组合"]}) == 2, "需要两次独立的组合结果")


def run_cases(cfg, trial, cases, bad, hz):
    installed = {}

    def install(name):
        if name in installed:
            return
        source = (bad if name == BAD else cfg.mods) / name
        identity = library_check._identity(source)
        path = trial.probe.upload(source)
        result = trial.call("import", source=path, imported=IMPORTED)
        require(not result["rejected"] and [p["id"] for p in result["packs"]] == [identity],
                f"{name} 导入应答和原包身份不同")
        installed[name] = result["packs"][0]

    for key in cases:
        case = CASES[key]
        install(case.package)
        if key == "core":
            install(CORE)
        if key == "without":
            trial.call("disable", id=installed[CORE]["id"])
        trial.call("apply")
        listing = trial.call("list")
        receipt = installed[case.package]
        slot, shown = locate(case, receipt["id"], listing, receipt)
        if key in ("core", "without"):
            active = {p["id"] for p in listing["packs"] if p["enabled"]}
            require((installed[CORE]["id"] in active) == (key == "core"), "Core 开关与本步不一致")
        folder = trial.logs / key
        folder.mkdir()
        (folder / "listing.json").write_text(json.dumps(listing, ensure_ascii=False), "utf-8")
        capture(trial, folder, key, slot, hz, shown)


class ShowcaseGame(refresh.MeasuredGame, LibraryGame):
    def wear(self, slot, title):
        print(f"请在 60 秒内换上{title}，回到原曲 Hard 选曲页，不要开始演奏。", flush=True)
        until = self.now() + 60
        self.wait("衣装试穿", 65, lambda: self.poll() and self.now() >= until)
        row = play_device.position(self.log)[1]
        require(row["pv"] == slot and play_device.level(row) == play_device.LEVELS.index("Hard"),
                "试穿后选曲或难度改变")

    def pictures(self):
        paths = []
        start = self.now()
        for i in range(6):
            self.wait("画面取样", 12, lambda: self.poll() and self.now() >= start + 3 * (i + 1))
            require("[play] result " not in self.log, "画面取样前已经结算")
            name = f"frame-{i}.png"
            self.screenshot(name)
            paths.append(self.folder / name)
        return paths


def capture(trial, folder, key, slot, hz, shown):
    case = CASES[key]
    data = dict(mode="judge", delay_ms=0, without=False, original=case.original, slot=slot, background=shown)
    meter = refresh.Trial(hz or 60, "frames" if hz else "memory")
    target = trial.target
    game = ShowcaseGame(target, folder, data, target.active_now() + 720, meter)
    try:
        game.launch("judge", 0)
        game.enter()
        game.select(slot, case.difficulty)
        if case.package == GREEN:
            game.wear(slot, "绿牡丹")
        game.screenshot("selection.png")
        game.begin_song()
        frames = [] if hz else game.pictures()
        log = game.wait_result(600)
        data.update(play.result_fields(log, play.Song(slot, case.difficulty, 600)))
        require(data["all_cool"], "自动演奏未全 COOL")
        game.back()
        game.quit()
        if hz:
            data.update(play.frame_metrics(log))
            require(data["fps"] is not None and data["fps"] >= (118 if hz == 120 else 59.5), "平均帧率不足")
        else:
            play.summarize_memory(game)
            require(data.get("samples"), "没有内存采样")
            if key in ("still", "sky", "ex", "uhd"):
                data["motion"] = motion(frames, shown == "movie")
    except play.ERRORS as error:
        data["failure"] = str(error)
        if game.owned:
            game.failure(error)
        raise
    finally:
        play.write_result(folder, data)
        require(play_device.player_hashes(target) == trial.probe.player, "玩家文件发生变化，立即停止")


if __name__ == "__main__":
    main()
