"""先读原件与身份表，再核对电脑或设备歌单。"""

import argparse
import json
import subprocess
import time
from pathlib import Path

from pjd import config, core_inputs, core_verify, scenes, showcase_lab, song_model
from pjd.toolchain import wsl_command
from pjd.work_verify import require
from tools import pack_expect, pack_verify, packs

FULL = (1369, 1286, 1340, 1213, 1201, 701, 719, 721, 803, 1275)
REJECT = {1206, 1224, 1312, 1375}
LEVELS = ["easy.0", "normal.0", "hard.0", "extreme.0", "extreme.1"]
LABELS = ["Easy", "Normal", "Hard", "Extreme", "ExExtreme"]


def prepare(cfg, expected, lab):
    executable, stock = showcase_lab.original(cfg)
    scratch = packs.workspace(cfg)
    staged = {n: packs.stage(cfg, cfg.mods / n, scratch, cfg.logs / "K11")[1] for n in expected}
    work = scratch.rsplit("/", 1)[0] + "/D3/" + lab.name
    request = dict(executable=executable, base=scenes.stage_base(cfg, stock, work), sources=staged,
                   work=work + "/empty", logs=lab.relative_to(cfg.root).as_posix())
    packs.store(lab / "input.json", request)
    subprocess.run(wsl_command(cfg.tools, "python3", "-B", "-m", "pjd.eden_library"), cwd=cfg.root,
                   input=json.dumps(request).encode(), check=True, timeout=1500)


def source_rows(cfg, lab):
    all_packs = pack_expect.expectations(cfg)
    expected = {n: spec for n, spec in all_packs.items() if n.startswith("Eden")}
    require(len(expected) == 15 and song_model.CORE in expected, "Eden 包数量不符")
    rows = ["目录\t包身份\t原号\t分号\t收否\t固定号\t歌曲身份\t成绩键\t整曲修订\t档位\t拒收"]
    rejected = set()
    for name, spec in expected.items():
        for pv, song in sorted(spec["songs"].items()):
            if song["reason"]:
                rejected.add(pv)
            row = [name, spec["id"], pv, "固定" if song["slot"] else "普通", "否" if song["reason"] else "是",
                   song["slot"] or "", song["id"], song["key"], song["revision"] or "",
                   ",".join(sorted(song["charts"])), song["reason"] or ""]
            rows.append("\t".join(map(str, row)))
    require(len(rows) == 183 and rejected == REJECT, f"歌表或拒收清单异常 {len(rows)-1} 首，{rejected}")
    path = lab / "expected.tsv"
    table = ("\n".join(rows) + "\n").encode()
    if path.exists():
        require(path.read_bytes() == table, "原件、规则或期望发生变化，请另建一轮")
    else:
        path.write_bytes(table)
    return expected


def verify(expected, listing, roster, *, compact):
    require(not listing["pending"] and not listing["bootError"], "歌单尚未应用或有启动错误")
    require([p["id"] for p in listing["packs"]] == [spec["id"] for spec in expected.values()],
            "必须按独立表次序单独列出十四包和 Core")
    ordinary = pack_verify.ordinary_slots()
    lines, choices = {}, []
    for (name, spec), pack in zip(expected.items(), listing["packs"]):
        require(pack["enabled"], f"{name} 未启用")
        if not compact:
            pack_verify.check_pack(name, spec, pack, True)
        if name == song_model.CORE:
            require(not pack["songs"] and "Core 里有 9 首自带谱面的歌，没有列出" in pack["notes"],
                    "Core 自带谱误列入歌单或缺说明")
            continue
        rows = {r["original"]: r for r in pack["songs"]}
        require(len(rows) == len(pack["songs"]) and rows.keys() == spec["songs"].keys(), f"{name} 有重号或漏歌")
        for pv, want in spec["songs"].items():
            row = rows[pv]
            if not compact:
                pack_verify.check_song(str(pv), want, row, None)
            if want["reason"]:
                require(row["status"] == "rejected" and row["slot"] is None and row["reason"],
                        f"{pv} 未拒收或缺原因")
                continue
            require(row["status"] == "ok", f"{pv} 没进歌单")
            if compact and want["discarded"]:
                require(row["notice"], f"{pv} 缺弃谱说明")
            pack_verify.add_line(str(pv), row["slot"], want, ordinary, lines)
            levels = [LABELS[i] for i, key in enumerate(LEVELS) if key in want["charts"]]
            short = next((level for level in ["Hard", "Normal", "Easy"] if level in levels), levels[-1])
            choices.append(dict(pack=name, original=pv, slot=row["slot"], key=want["key"],
                                revision=want["revision"], short=short, highest=levels[-1]))
    require(len(lines) == 178 and len(set(lines) & ordinary) == 34, "未得到 144 个固定号和 34 个普通号")
    require(roster == b"".join(lines[k] for k in sorted(lines)), "歌单的身份、运行号、修订、掩码或次序不同")
    return choices


def partition(choices):
    parties = [[], [], []]
    packs_by_name = {}
    for row in choices:
        packs_by_name.setdefault(row["pack"], []).append(row)
    for rows in sorted(packs_by_name.values(), key=len, reverse=True):
        min(parties, key=len).extend(sorted(rows, key=lambda item: item["slot"]))
    return parties


def official(stock, merged, slots, voices):
    extra = tuple(f"pv_{n:03}.".encode() for n in slots)
    lines = merged.splitlines(keepends=True)
    kept = b"".join(line for line in lines if not line.startswith(extra))
    target = core_verify.official_database(stock, *voices) if voices else stock
    require(kept == target, "去掉新增行后，官方歌表与独立期望不符")
    require(not {700, 701}.intersection(slots), "占用了教学曲号")


def check(cfg, expected, lab):
    def load(name):
        return json.loads((lab / name).read_bytes())

    roster = (lab / "eden.tsv").read_bytes()
    doc = load("eden.json")
    choices = verify(expected, doc, roster, compact=False)
    require(choices == verify(expected, load("manager.json"), roster, compact=True), "管理器与内核选曲不同")
    by_pv = {r["original"]: r for r in choices}
    require(by_pv[1369]["slot"] == 900 and by_pv[1201]["slot"] == 878 and by_pv[701]["slot"] != 701,
            "固定号或 F 2nd 教学同号发错")
    _, rows, pins = core_inputs.inspect_core(cfg)
    official((lab / "stock.txt").read_bytes(), (lab / "merged.txt").read_bytes(),
             [r["slot"] for r in choices], (rows, pins))
    for path in (lab / "paths.txt").read_text("utf-8").splitlines():
        if any(f"pv_{n}." in path.lower() or f"pv_{n}_" in path.lower() for n in (700, 701)):
            raise ValueError(f"教学路径被覆盖 {path}")
    groups = partition(choices)
    sources = sum(v["bytes"] for v in expected.values())
    staged = max(v["bytes"] for v in expected.values())
    output = load("closure.json")
    budget = sources + output["bytes"] + staged + (2 << 30)
    voices = voice_paths(cfg, lab, by_pv[1138])
    result = dict(groups=groups, full=[by_pv[n] for n in FULL], voices=voices, sources=sources, largest=staged,
                  output=output, available=budget)
    packs.store(lab / "route.json", result)
    print("Eden 182 首核对通过，固定 144，普通 34，拒收 4。巡检分组", list(map(len, groups)))
    print("原件、成品、最大单包、含 2 GiB 余量的总需求", sources, output["bytes"], staged, budget)
    return result


def voice_paths(cfg, lab, row):
    fields = song_model.read_songs(cfg.mods / row["pack"])[1138]
    keys = ["song_file_name"] + [f"another_song.{i}.song_file_name" for i in range(1, 7)]
    require(fields["another_song.length"] == "7" and len({fields[k] for k in keys}) == 7, "1138 原件试听数不符")
    prefix = f"pv_{row['slot']:03}."
    lines = (lab / "merged.txt").read_text("utf-8-sig").splitlines()
    merged = dict(s[len(prefix):].split("=", 1) for s in lines if s.startswith(prefix))
    files = [merged[k] for k in keys]
    require(len(set(files)) == 7 and merged["another_song.length"] == "7", "1138 合表试听数不符")
    return dict(slot=row["slot"], files=files)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("prepare", "check"))
    parser.add_argument("--lab", type=Path)
    args = parser.parse_args()
    cfg = config.load()
    if args.mode == "prepare":
        lab = cfg.root / "private/lab/D3" / str(time.time_ns())
        lab.mkdir(parents=True)
        print(lab, flush=True)
    elif args.lab:
        lab = args.lab.resolve()
    else:
        parser.error("check 需要 --lab")
    expected = source_rows(cfg, lab)
    if args.mode == "prepare":
        prepare(cfg, expected, lab)
    check(cfg, expected, lab)


if __name__ == "__main__":
    main()
