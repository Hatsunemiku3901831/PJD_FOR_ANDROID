"""隔离库的导入、接续和同进程巡检。仅供持有设备的验收线。"""

import argparse
import json
import re
import shlex
import time
from pathlib import Path

from pjd import config, eden_roster, play, play_device as dev, sky
from pjd.manager_compare import IMPORTED
from pjd.manager_probe import MODS
from pjd.sky_play import LibraryGame
from pjd.tour_game import TourGame
from pjd.work_verify import require


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("install", "1", "2", "3", "full", "core", "swap", "controls"))
    parser.add_argument("--lab", type=Path, required=True)
    parser.add_argument("--sample", type=Path, required=True)
    parser.add_argument("--resume", type=Path)
    args = parser.parse_args()
    if (args.stage == "install") == bool(args.resume):
        parser.error("仅首次 install 不传 --resume，其他段传上一段的证据目录")
    cfg = config.load()
    expected = eden_roster.source_rows(cfg, args.lab)
    route = eden_roster.check(cfg, expected, args.lab)
    doc = json.loads((args.sample / "reference.json").read_bytes())
    logs = cfg.logs / "D3" / f"{args.stage}-{time.time_ns()}"
    print(logs, flush=True)
    target = play.verified_target(cfg)
    with sky.isolated(target, logs):
        trial = Trial(target, logs, args.sample, doc, True)
        if args.resume:
            resume(trial, args.resume)
        else:
            with target.stage("独立底", 1500):
                trial.build()
            with target.stage("安装十四包和 Core", 2400):
                space(target, route["available"])
                for name, spec in expected.items():
                    receive(trial, cfg.mods / name, spec["id"])
                trial.call("order", order=[v["id"] for v in expected.values()])
                trial.call("apply")
        baseline = verify(trial, expected, args.lab)
        if args.stage.isdigit():
            sequence(trial, route["groups"][int(args.stage)-1], True, 3900)
        elif args.stage == "full":
            sequence(trial, route["full"], False, 3600)
        elif args.stage == "controls":
            controls(trial, route)
        elif args.stage in ("core", "swap"):
            from pjd.eden_switch import exercise
            exercise(cfg, trial, expected, baseline, args.stage, args.lab)


class Trial(sky.Trial):
    def call(self, operation, **params):
        # 全量应用受整段时限约束，不能套用 D1 单曲的三分钟。
        job = self.probe.send("device-" + operation, **params)
        reply = self.probe.result(job, timeout=1200 if operation == "apply" else 300)
        require("ok" in reply, f"{operation} 失败，{reply.get('error')}")
        return reply["ok"]


def resume(trial, prior):
    state = json.loads((prior / "result.json").read_bytes())
    name = state["after"]
    require(re.fullmatch(r"files/test\.sky-[0-9]+", name), "非本脚本收起的目录")
    require(state["player"] == trial.probe.player and
            all(state[k] == v for k, v in trial.target.provenance.items()), "包、清单或玩家文件已变")
    area = sky.AREA
    trial.target.shell(dev.as_app(f"set -e; test -f {name}/entry/test/mods/current; "
                                  f"mv {area} {area}.empty; mv {name}/entry/test {area}"))


def space(target, needed):
    report = target.shell("df -k /data").splitlines()[-1].split()
    free = int(report[3]) * 1024
    require(free >= needed, f"含系统余量需 {needed} 字节，现有 {free}，差 {needed-free}")


def receive(trial, source, identity):
    path = trial.probe.upload(source)
    result = trial.call("import", source=path, imported=IMPORTED)
    require(not result["rejected"] and [(p["id"], p["result"]) for p in result["packs"]] ==
            [(identity, "imported")], f"{path} 没有单独收下")
    # 仅收回本次会话刚刚上传且已被成功导入的这一份临时副本。
    uploaded = shlex.quote(trial.probe.inbox + "/input/" + source.name)
    trial.target.shell(f"rm -rf -- {uploaded} && test ! -e {uploaded}", timeout=90)


def current(trial):
    path = json.loads(trial.target.shell(dev.as_app(f"cat {MODS}/current")))["result"]
    require(re.fullmatch(r"applied/[0-9]+/result\.json", path), "当前挂载编号无效")
    return MODS + "/" + path.removesuffix("/result.json")


def verify(trial, expected, lab):
    listing = trial.call("list")
    path = current(trial)
    roster = trial.target.exec_out(dev.as_app(f"cat {path}/tables/roster.tsv"))
    (trial.logs / "roster.tsv").write_bytes(roster)
    eden_roster.verify(expected, listing, roster, compact=True)
    require(roster == (lab / "eden.tsv").read_bytes(), "手机与电脑歌单不一致")
    table = trial.target.exec_out(dev.as_app(f"cat {path}/files.map"))
    (trial.logs / "files.map").write_bytes(table)
    game = b"".join(x.partition(b"\t")[0] + b"\n" for x in table.splitlines())
    require(game == (lab / "paths.txt").read_bytes() + b"\n", "与电脑游戏路径表不同")
    return roster


class Game(TourGame, LibraryGame):
    def rpc(self, operation, args):
        if operation == "play":
            args += " --ez fs true"
        super().rpc(operation, args)


class Samples:
    def read(self, game, label):
        return len(game.recorder.rows)


def controls(trial, route):
    """试听和教学由验收员操作。只在游戏前台定时截图，不把打开日志当成有声音。"""
    target = trial.target
    with target.stage("教学和试听", 600):
        for label in ("stock", "mods", "voices"):
            folder = trial.logs / label
            folder.mkdir()
            data = dict(without=label == "stock", mode="off", delay_ms=0)
            game = Game(target, folder, data, target.active_now() + 180)
            try:
                game.launch("off", 0)
                if label == "voices":
                    game.enter()
                    game.select(route["voices"]["slot"], "Hard")
                    print("每 12 秒切换一次，依次选 1138 的原唱及另唱 1 至 6，听清后记录。", flush=True)
                    count, step = 7, 12
                else:
                    print(f"{label} 请进入 Mix Mode 教学，按同一节奏操作。", flush=True)
                    count, step = 24, 5
                start = game.now()
                for i in range(count):
                    game.wait("手动取证", step + 5, lambda: game.poll() and game.now() >= start + (i+1)*step)
                    game.screenshot(f"{i:02}.png")
                    print(label, i, "已留图", flush=True)
                game.quit()
                log = game.read_log()
                if label == "voices":
                    require(all(path in log for path in route["voices"]["files"]), "试听日志未见全部七份音频")
            finally:
                play.write_result(folder, data)
                require(dev.player_hashes(target) == trial.probe.player, "玩家文件发生变化，立即停止")


def sequence(trial, rows, short, limit):
    target = trial.target
    previous = None
    with target.stage("巡检" if short else "整曲", limit):
        deadline = target.active_now() + limit
        for row in rows:
            brief = row.get("brief", short)
            level = row["short" if brief else "highest"]
            song = play.Song(row["slot"], level, 120 if brief else 600)
            folder = trial.logs / row.get("folder", f"pv-{row['original']}")
            folder.mkdir()
            data = dict(mode="judge", delay_ms=0, without=False, original=row["original"],
                        pv=song.pv, difficulty=level, key=row["key"])
            game = Game(target, folder, data, min(deadline, target.active_now() + song.seconds + 120))
            try:
                if previous:
                    game.attach(previous, None)
                else:
                    game.launch("judge", 0)
                    game.enter()
                game.inspect(song, brief, Samples())
                log = game.read_log()
                require("CRASH" not in log and "FATAL " not in log, "游戏异常")
                if brief:
                    require((folder / "play.png").is_file() and "[play] begin" in log and "[play] return" in log,
                            "没有进歌、截图或退歌证据")
                else:
                    data.update(play.result_fields(log, song))
                    require(data["all_cool"], "整曲未全 COOL")
                play.summarize_memory(game)
                require(data.get("samples"), "本场未采到内存")
                require(dev.player_hashes(target) == trial.probe.player, "玩家文件发生变化，立即停止")
                if row is rows[-1]:
                    game.quit()
                previous = data
            except play.ERRORS as error:
                data["failure"] = str(error)
                if game.owned:
                    game.failure(error)
                raise
            finally:
                play.write_result(folder, data)


if __name__ == "__main__":
    main()
