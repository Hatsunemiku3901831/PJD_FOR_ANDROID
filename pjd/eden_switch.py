"""在 Eden 的隔离库里复核 Core 停启和两份 X 的胜负、成绩。"""

import json
import shlex

from pjd import core_inputs, eden_roster, library_check, play_device as dev, score_check, song_model
from pjd.eden_play import current, receive, space
from pjd.score_phone import DATABASE
from pjd.showcase_cases import X
from pjd.showcase_device import Session
from pjd.work_verify import require
from tools.pack_files import MAIN
from tools.pack_verify import CONFLICTS

KEYS = ("edenxpack-803/pv-803", "mods-project-diva-x-song-pack-coolcha-e51d6d80-803/pv-803")


def snapshot(trial, label):
    path = current(trial)
    target = trial.target
    data = target.exec_out(dev.as_app(f"cat {path}/tables/roster.tsv"))
    (trial.logs / (label + ".tsv")).write_bytes(data)
    return data


def exercise(cfg, trial, expected, baseline, stage, lab):
    with trial.target.stage("Core 或次序对照", 1800):
        if stage == "core":
            toggle(cfg, trial, expected, baseline, lab)
        else:
            swap(cfg, trial, expected, baseline, lab)


def toggle(cfg, trial, expected, baseline, lab):
    core = expected[song_model.CORE]["id"]
    _, rows, pins = core_inputs.inspect_core(cfg)
    before = trial.target.exec_out(dev.as_app(f"cat {DATABASE}"))
    for op in ("disable", "enable"):
        trial.call(op, id=core)
        trial.call("apply")
        require(snapshot(trial, op) == baseline, f"{op} 以后成绩歌单变化")
        listing = trial.call("list")
        enabled = op == "enable"
        for spec in expected.values():
            for pv, song in spec["songs"].items():
                if song["reason"]:
                    continue
                mode = song["with_core" if enabled else "background"]
                require(listing["pv"][song["id"]]["shown"] == mode, f"原号 {pv} 的背景与预期不同")
        path = current(trial)
        mapping = trial.target.exec_out(dev.as_app(f"cat {path}/files.map"))
        name, = [line.split("\t")[1] for line in mapping.decode().splitlines() if line.startswith(MAIN + "\t")]
        table = trial.target.exec_out(dev.as_app(f"cd {path} && cat {shlex.quote('./' + name)}"))
        (trial.logs / (op + "-pv_db.txt")).write_bytes(table)
        slots = [int(line.split(b"\t")[0]) for line in baseline.splitlines()]
        eden_roster.official((lab / "stock.txt").read_bytes(), table, slots, (rows, pins) if enabled else None)
        require(trial.target.exec_out(dev.as_app(f"cat {DATABASE}")) == before, "切换 Core 时改动了成绩库")


def swap(cfg, trial, expected, baseline, lab):
    source = cfg.mods / X
    size = sum(p.stat().st_size for p in source.rglob("*") if p.is_file())
    space(trial.target, 3 * size + (2 << 30))
    identity = library_check._identity(source)
    receive(trial, source, identity)
    initial = [v["id"] for v in expected.values()]
    order = initial + [identity]
    index = order.index(expected["EdenXPack"]["id"])
    session = Session(lab, trial)
    for i, label in enumerate(("eden", "x", "again")):
        trial.call("order", order=order)
        trial.call("apply")
        listing = trial.call("list")
        roster = snapshot(trial, label).decode().splitlines()
        slot, revision = winner(listing, roster, KEYS[i % 2], order)
        folder = trial.logs / label
        (trial.logs / (label + ".json")).write_text(json.dumps(listing, ensure_ascii=False), "utf-8")
        level = "ExExtreme" if i == 1 else "Extreme"
        session.visit(folder, slot, level, (KEYS[i % 2], revision, score_check.RULES, 0), i < 2, len(roster))
        order[index], order[-1] = order[-1], order[index]
    trial.call("delete", id=identity)
    trial.call("apply")
    require(snapshot(trial, "restored") == baseline, "移除 X 后没有恢复原歌单")


def winner(listing, roster, key, order):
    require([p["id"] for p in listing["packs"]] == order, "次序未应用")
    for pv in CONFLICTS:
        rows = [s for p in listing["packs"] for s in p["songs"] if s["original"] == pv]
        require([r["status"] for r in rows] == ["ok", "covered"], f"{pv} 没有随次序切换")
        if pv == 803:
            slot = rows[0]["slot"]
    matches = [line.split("\t") for line in roster if line.split("\t")[1] in KEYS]
    require(len(matches) == 1 and matches[0][:2] == [str(slot), key], "803 的成绩键和选曲不一致")
    return slot, matches[0][2]
