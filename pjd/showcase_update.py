"""D2 乙，四层同一库的六种操作。"""

import argparse
import json
import subprocess
import time
from pathlib import Path

from pjd import config, library_check, modules, scenes, showcase_lab
from pjd.showcase_packs import HYPER, IDS, LOGO, make
from pjd.toolchain import wsl_command
from pjd.work_verify import require
from tools.packs import workspace


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("prepare", "check", "run"))
    parser.add_argument("--lab", type=Path)
    parser.add_argument("--sample", type=Path)
    args = parser.parse_args()
    cfg = config.load()
    lab = args.lab
    if args.mode == "prepare":
        lab = cfg.root / "private/lab/D2" / ("beta-" + str(time.time_ns()))
        lab.mkdir(parents=True)
        print(lab, flush=True)
        make(cfg, lab)
        prepare(cfg, lab)
    elif lab is None:
        parser.error("需要 --lab")
    check(lab)
    if args.mode == "run":
        if not args.sample:
            parser.error("run 需要 D1 的 --sample")
        from pjd.showcase_device import run
        run(cfg, lab, args.sample, samples(lab))


def samples(lab):
    entries = []
    for i, (name, identity) in enumerate(IDS.items(), 1):
        source = {key: f"{key}-{i}" for key in ("old", "new", "other")}
        other = library_check._identity(lab / source["other"])
        entries.append(dict(source, id=identity, other_id=other, rule="U04" if name == HYPER else None))
    return entries


def prepare(cfg, lab):
    executable, stock = showcase_lab.original(cfg)
    scratch = workspace(cfg).rsplit("/", 1)[0] + "/D2/" + lab.name
    entries = samples(lab)
    for entry in entries:
        for key in ("old", "new", "other"):
            modules.transfer(cfg, lab / entry[key], scratch + "/input")
            entry[key] = scratch + "/input/" + entry[key]
    request = dict(work=scratch + "/run", logs=lab.relative_to(cfg.root).as_posix(), inputs=entries,
                   executable=executable, base=scenes.stage_base(cfg, stock, scratch))
    subprocess.run(wsl_command(cfg.tools, "python3", "-B", "-m", "pjd.showcase_changes"),
                   cwd=cfg.root, input=json.dumps(request).encode(), check=True, timeout=1500)


STAGES = ("old", "off", "on", "other", "back", "new", "deleted")


def check(lab):
    from pjd.showcase_device import compare

    entries = samples(lab)
    original, other = [e["id"] for e in entries], [e["other_id"] for e in entries]
    numbers, costumes = {}, {}
    for stage in STAGES:
        doc = json.loads((lab / (stage + ".json")).read_bytes())
        compare(stage, doc, json.loads((lab / (stage + "-manager.json")).read_bytes()))
        actual = json.loads((lab / (stage + "-files.json")).read_bytes())
        order = {"other": other + original, "back": original + other, "deleted": []}.get(stage, original)
        require([p["id"] for p in doc["packs"]] == order and not doc["pending"], f"{stage} 次序或应用状态不符")
        require(all(p["enabled"] == (stage != "off") for p in doc["packs"]), f"{stage} 开关不符")
        if stage in ("off", "deleted"):
            require(not doc["pv"] and actual == dict(logo={}, roster="", paths=0), f"{stage} 没回到原版底")
            continue
        songs = {s["original"]: (p["id"], s) for p in doc["packs"] for s in p["songs"] if s["status"] == "ok"}
        wanted = {133, 136, 145, 146, 148, 19, 27}
        if stage in ("other", "back", "new"):
            wanted.update([914, 207])
        roster = {int(n): (key, rev, mask) for n, key, rev, mask in
                  (line.split("\t") for line in actual["roster"].splitlines())}
        require(songs.keys() == wanted and len(roster) == len(wanted), f"{stage} 生效歌单不同")
        for pv in wanted:
            pack, row = songs[pv]
            rival = stage == "other" or (stage == "back" and pv in (914, 207))
            owner = (other if rival else original)[1 if pv in (19, 27, 207) else 0]
            key = f"{owner}-{pv}/pv-{pv}"
            require(pack == owner and row["title"].endswith("乙") == rival, f"{stage} 原号 {pv} 不是期望版本")
            slot = row["slot"]
            require(roster[slot][0] == key, f"{stage} {pv} 成绩键不同")
            same = numbers.setdefault(key, (slot, *roster[slot]))
            require(same == (slot, *roster[slot]), f"{stage} {pv} 号或修订改变")
            detail = doc["pv"][row["id"]]
            if pv in (27, 207):
                require(detail["shown"] == "cover" and any("缺动作" in n or "缺舞台" in n for n in detail["notes"]),
                        f"{stage} {pv} 缺少动作或舞台说明")
        verify_costumes(doc, stage, costumes)
        variant = {"other": "other", "new": "new"}.get(stage, "old")
        expected = library_check._digest(lab / (variant + "-4") / LOGO)
        require(list(actual["logo"].values()) == [expected], f"{stage} 开场声音不符")
        print(stage, len(songs), "首，133 和 27 的运行号", songs[133][1]["slot"], songs[27][1]["slot"])
    print("四层六种操作通过。27 和 207 实际为静态，不能记 3D 通过。")


def verify_costumes(doc, stage, known):
    items = [p for p in doc["packs"] if p["costumes"]]
    expected = 2 if stage in ("other", "back") else 1
    require(len(items) == expected, f"{stage} 衣装数量不符")
    selected = []
    for p in items:
        costume, = p["costumes"]
        hair, = p["items"]
        pair = (costume["id"], hair["id"])
        require(hair["bind"] == pair[0] and None not in pair and known.setdefault(p["id"], pair) == pair,
                f"{stage} 衣装、发型错绑或改号")
        selected.append(pair)
        if stage in ("old", "on", "new"):
            require(costume["title"] == ("绿牡丹" if stage == "new" else "緑牡丹"), f"{stage} 衣装名称不符")
    require(all(len(set(column)) == expected for column in zip(*selected)), f"{stage} 两份衣装或发型共号")


if __name__ == "__main__":
    main()
