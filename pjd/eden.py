"""只读本机曲包。独立从配置、歌表和谱面算期望，再与内核对读。"""

import csv
import hashlib
import json
import re
import struct
import subprocess
import sys
import tempfile
import tomllib
import unicodedata
from pathlib import Path

from pjd import config, modkit
from pjd.toolchain import wsl_command

DOUBLE = {(3319, "hard"), (3328, "extreme"), (3332, "hard"), (3336, "extreme"),
          (3337, "extreme"), (3347, "hard"), (3347, "extreme")}
TRIM = {(3358, "hard"), (3358, "extreme")}


def main():
    cfg = config.load()
    cfg.build.mkdir(parents=True, exist_ok=True)
    logs = cfg.logs / "K4"
    logs.mkdir(parents=True, exist_ok=True)
    expected = expectation(cfg)
    (logs / "eden-expected.json").write_text(json.dumps(expected, indent=2), encoding="utf-8")
    with tempfile.TemporaryDirectory(dir=cfg.build) as temporary:
        actual = kernel(cfg, Path(temporary))
    (logs / "eden-actual.json").write_text(json.dumps(actual, indent=2), encoding="utf-8")
    compare(expected, actual)
    print("14 个 Eden 曲包共 182 首，固定身份和锁 144 行、普通身份 38 行，成绩键与运行号逐行一致")
    print("Doatz 的 7 首共 12 张谱，7 张保留双 PV_END、2 张修尾，逐谱摘要与整曲修订一致")


def expectation(cfg):
    table = cfg.root / "profiles" / cfg.profile.name
    with (table / "eden144.tsv").open(encoding="utf-8-sig") as file:
        selected = list(csv.DictReader(file, delimiter="\t"))
    fixed = {int(r["id"].rsplit("-", 1)[1]): (r["id"], r["lock"]) for r in selected}
    if len(selected) != 144 or len(fixed) != 144:
        raise ValueError("eden144.tsv 应有 144 行，且原号不重复")
    pool = json.loads((cfg.profile / "modkit.json").read_bytes())["pools"]["SONG"]
    used = set(pool["reserved"])
    for low, high in pool["occupied"]:
        used.update(range(low, high + 1))
    rows = songs(cfg.mods, fixed, used, pool["max"])
    with (table / "held-songs.tsv").open(encoding="utf-8-sig") as file:
        held = [(row["pack"], int(row["pv"])) for row in csv.DictReader(file, delimiter="\t")]
    matched = {(r["id"], r["lock"]) for r in rows} & set(fixed.values())
    ordinary = {(r["folder"], r["original"]) for r in rows if (r["id"], r["lock"]) not in matched}
    if len(matched) != 144 or matched != set(fixed.values()):
        raise ValueError(f"Eden 固定表只命中 {len(matched)} 首，缺少 {sorted(set(fixed.values()) - matched)}")
    if len(held) != 38 or ordinary != set(held):
        raise ValueError(f"其余 {len(ordinary)} 首与 held-songs.tsv 差异 {sorted(ordinary ^ set(held))}")
    if len({r["folder"] for r in rows}) != 14 or len(rows) != 182 or len({r["slot"] for r in rows}) != 182:
        raise ValueError("应有 14 个 Eden 包，182 个互不重复的运行号")
    return {"songs": rows, "doatz": doatz(cfg.mods / "Doatz Song Pack")}


def songs(mods, fixed, used, maximum):
    # 约定测试时包的次序为目录名的字节序，不能由固定表或 held 表给出名单。
    rows = []
    for folder in sorted(mods.glob("Eden*Pack"), key=lambda p: p.name.encode()):
        data = tomllib.loads((folder / "config.toml").read_text("utf-8-sig"))
        if data.get("version") != "1.0.0":
            print(f"{folder.name} 配置版本是 {data.get('version')}")
        author = data.get("author") or ""
        name = data.get("name") or unicodedata.normalize("NFC", folder.name)
        source = str(data.get("id") or f"{name}\0{author}")
        short = "-".join(re.findall("[a-z0-9]+", source.lower()))[:32] or "pack"
        pack = f"mods-{short}-{hashlib.sha256(source.encode()).hexdigest()[:8]}"
        table = (folder / "rom/mod_pv_db.txt").read_text("utf-8-sig")
        for number in sorted({int(n) for n in re.findall(r"^pv_(\d+)\.", table, re.M)}):
            if author == "Eden Project Team" and number in fixed:
                name, lock = fixed[number]
            else:
                name, lock = f"{pack}-{number}", None
            rows.append(dict(folder=folder.name, pack=pack, original=number, id=name, lock=lock,
                             key=f"{name}/pv-{number}"))
    unavailable = used | {r["original"] for r in rows}
    free = (n for n in range(maximum, 0, -1) if n not in unavailable)
    seen = set()
    for row in rows:
        pv = row["original"]
        if pv in seen:
            row["slot"] = None
        else:
            row["slot"] = next(free) if pv in used or pv > maximum else pv
            seen.add(pv)
    return rows


def doatz(folder):
    table = (folder / "rom/mod_pv_db.txt").read_text("utf-8-sig")
    result, double, trim = {}, set(), set()
    for number in sorted({n for n, _ in DOUBLE | TRIM}):
        fields = dict(re.findall(rf"^pv_{number}\.difficulty\.([^=\n]+)=(.*)$", table, re.M))
        charts = []
        for level in ("easy", "normal", "hard", "extreme"):
            for index in range(int(fields.get(level + ".length", 0))):
                key = f"{level}.{index}."
                ref = fields[key + "script_file_name"]
                if not re.fullmatch(r"rom/script/[^/\\:]+\.dsc", ref):
                    raise ValueError(f"Doatz {number} 谱面路径异常 {ref}")
                try:
                    form, digest = chart((folder / ref).read_bytes())
                except ValueError as error:
                    raise ValueError(f"{ref}：{error}") from error
                if form == "double":
                    double.add((number, level))
                if form == "trim":
                    trim.add((number, level))
                charts.append((level, int(fields[key + "edition"]), digest))
        result[str(number)] = dict(revision=revision(charts),
                                   charts={f"{level}.{edition}": digest for level, edition, digest in charts})
    if double != DOUBLE or trim != TRIM or sum(len(r["charts"]) for r in result.values()) != 12:
        raise ValueError(f"Doatz 谱面集合不同，双结束差异 {double ^ DOUBLE}，修尾差异 {trim ^ TRIM}")
    return result


def chart(data):
    # docs/formats/dsc.md 中本组样本用到的指令。逐条跳过参数，不能搜索数值 32。
    args = {0: 0, 1: 1, 4: 2, 6: 7, 14: 1, 24: 2, 25: 0, 32: 0, 58: 1, 65: 1, 67: 1, 68: 1}
    words = struct.unpack(f"<{len(data) // 4}I", data)
    offset, commands = 1, []
    while offset < len(words):
        op = words[offset]
        if op not in args:
            raise ValueError(f"Doatz 谱面 +0x{offset * 4:x} 出现样本外指令 {op}")
        commands.append(op)
        offset += args[op] + 1
    if 32 not in commands or commands.count(0) != 1:
        raise ValueError("Doatz 谱面缺少 PV_END 或 END 不唯一")
    tail = commands[commands.index(32) + 1:]
    if tail == [0]:
        form = "normal"
    elif tail in ([32, 0], [1, 32, 0]):
        form = "double"
    elif tail == [1, 6] * 8 + [0]:
        form = "trim"
        data = data[:-324] + data[-4:]
    else:
        raise ValueError("Doatz 谱面的曲终部分不符合样本")
    return form, hashlib.sha256(data).hexdigest()


def revision(charts):
    return hashlib.sha256(json.dumps(sorted(charts), separators=(",", ":")).encode()).hexdigest()


def kernel(cfg, folder):
    def linux(path):
        return subprocess.check_output(wsl_command(cfg.tools, "wslpath", "-a", path.as_posix()),
                                       timeout=8, encoding="utf-8").strip()

    request = dict(mods=linux(cfg.mods), rules=linux(cfg.profile / "modkit.json"))
    (folder / "locations.json").write_text(json.dumps(request), encoding="utf-8")
    modkit.swift(cfg, "test", "--filter", "AndroidEdenTests", eden=linux(folder))
    return json.loads((folder / "result.json").read_bytes())


def compare(expected, actual):
    if len(actual["songs"]) != len(expected["songs"]):
        raise ValueError(f"Swift 返回 {len(actual['songs'])} 首，预期 {len(expected['songs'])} 首")
    for row, found in zip(expected["songs"], actual["songs"]):
        if row != found:
            raise ValueError(f"{row['folder']} 原号 {row['original']} 期望 {row}，Swift 返回 {found}")
    for number in expected["doatz"].keys() | actual["doatz"].keys():
        if expected["doatz"].get(number) != actual["doatz"].get(number):
            raise ValueError(f"Doatz 原号 {number} 的谱面摘要或整曲修订不同，详见 K4 本机日志")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
