"""只读输入与最终可见结果，不从 Swift 的选择或分号计划推导期望。"""

import csv
import hashlib
import json
from collections import defaultdict

from pjd import scene_model as m, scene_verify
from pjd.scene_model import check

# 对照 mod_pv_db.txt 行号。裸件没有 mod_* 登记，PC 整库中的同名行不参与 G01。
ABSENT = {
    1158: [(536, "STGNS096")],
    1228: [(2876, "STGD2NS056")],
    1250: [(3422, "STGD2NS081"), (3423, "SPR_EDIT_D2PVBACK131")],
    1556: [(4114, "STGNS096")],
    1202: [(1431, "STGNS096")],
    1204: [(1777, "STGD2NS047")],
}


def modes(cfg, facts, title, locked):
    folder = cfg.mods / title
    core = cfg.mods / "EdenProject_Core"
    ordinary = m.cases(cfg.root, "SceneSamples.tsv")[title]
    shared = m.cases(cfg.root, "CoreSamples.tsv")[title]
    off = m.original_modes(folder, facts, ordinary)
    pools = facts | m.originals(core, facts)
    on = m.original_modes(folder, pools, shared)
    check(list(on) == list(off) and len(on) + len(m.ids(shared["removed"])) == 12, "Core 改变了收歌结果")
    lines = (folder / "rom/mod_pv_db.txt").read_text("utf-8-sig").splitlines()
    available = m.originals(folder, pools)
    for pv, row in on.items():
        check(row["revision"] == off[pv]["revision"] and row["charts"] == off[pv]["charts"], f"{pv} 修订改变")
        missing = {n for k, names in row["refs"].items() for n in names if n not in available[k]}
        expected = ABSENT.get(pv, [])
        check(missing == {n for _, n in expected}, f"{pv} 两边主素材缺项改变 {missing}")
        for number, name in expected:
            line = lines[number - 1]
            check(line.startswith(f"pv_{pv}.") and line.endswith("=" + name), f"{pv} 第 {number} 行引用改变")
            path = ("rom/2d/" if name.startswith("SPR_") else "rom/objset/") + name.lower() + ".farc"
            encrypted = name in {"STGNS096", "STGD2NS081", "STGD2NS047"}
            check((core / path).is_file() and (path in locked) == encrypted, f"{pv} 裸件或加密标志改变 {path}")
    return on, off


def scene_result(folder, facts, expected, locked):
    report, layer, _ = scene_verify.declarations(folder, facts, expected)
    for row in report["songs"]:
        pv = row["original"]
        state = report["after"][row["id"]]
        notes = "；".join(state["notes"])
        for _, name in ABSENT.get(pv, []):
            check(name in notes, f"{pv} 没有说明缺 {name}")
        print(f"{pv} {row['slot']} {state['shown']} {notes}", flush=True)
    forbidden = {name.removeprefix("rom/").lower() for name in locked}
    check(forbidden.isdisjoint(name.lower() for name in layer), "场景映射到了加密归档")
    return report


def official_database(original, rows, pins):
    """原表保留注释、空行、行尾和未改的原字节。只把另唱键插到对应曲号内。"""
    stock = m.songs(m.properties(original, sorted_keys=False))
    groups = defaultdict(list)
    for pin in pins:
        groups[int(pin["pv"])].append(pin)
    changes = {}
    extra = {}
    for pv, group in groups.items():
        prefix = f"pv_{pv:03}."
        before = stock[pv]
        length = int(before.get("another_song.length", 0))
        changes[prefix + "date"] = str(int(before["date"]) + 1)
        incoming = [(int(p["index"]), i) for i, p in enumerate(group, max(length, 1))]
        if not length:
            incoming.insert(0, (0, 0))
        for source, dest in incoming:
            old = f"another_song.{source}."
            for key, value in rows[pv].items():
                if key.startswith(old):
                    extra[f"{prefix}another_song.{dest}." + key[len(old):]] = value
        values = changes if length else extra
        values[prefix + "another_song.length"] = str(max(length, 1) + len(group))
    result = bytearray()
    additions = sorted(extra, reverse=True)
    for line in original.splitlines(keepends=True):
        key = line.partition(b"=")[0].decode()
        if key.startswith("pv_"):
            while additions and additions[-1] < key:
                new = additions.pop()
                result.extend(f"{new}={extra[new]}\n".encode())
        result.extend(f"{key}={changes.pop(key)}\n".encode() if key in changes else line)
    check(not additions and not changes, "另唱目标不在日版歌表中")
    return bytes(result)


def official_result(folder, wanted, locked, pins):
    doc = json.loads((folder / "official.json").read_bytes())
    pack, = doc["packs"]
    check(pack["enabled"] and pack["kind"] == "素材库" and not pack["songs"], "Core 没有作为一份素材库启用")
    check([n for n in pack["notes"] if "自带谱" in n] == ["Core 里有 9 首自带谱面的歌，没有列出"], "自带谱提示不符")
    check("为 7 首原版歌增加了 10 条另唱" in pack["notes"], "缺官方另唱的实际汇总")
    check(not doc["pv"] and not doc["pending"], "Core 占用了歌曲位置或未完成应用")
    check((folder / "pv_db.txt").read_bytes() == wanted, "日版歌表有额外改动或另唱未按表序追加")
    files = {}
    for line in (folder / "files.map").read_text("utf-8").splitlines():
        key, path, _ = line.split("\t")
        check(key not in files, f"映射重复 {key}")
        files[key] = path
        check(not any(key.lower().endswith("/" + name.lower()) or path.lower().endswith("/" + name.lower()) for name in locked), f"挂了加密归档 {path}")
        check(not any(x in key.lower() for x in ("/lang", "/font", "pv_field.txt", "/script/", ".dll", "/mod_", "_db.bin", "stage_data.bin")), f"挂了整库文件 {key}")
    audio = {"/" + m.SONGS + "sound/song/" + p["file"]: f"../../files/{pack['input']}/data/rom/sound/song/" + p["file"]
             for p in pins}
    check({k: v for k, v in files.items() if k.endswith(".ogg")} == audio, "另唱没有直接映射到库内原件")
    check("/" + m.SONGS + "pv_db.txt" in files, "没有挂官方歌表")


def paired_result(cfg, folder, wanted, original, locked):
    # 从原包与固定表取成绩身份，其余曲号按实际发号结果逐次核对。
    path = cfg.root / "profiles" / cfg.profile.name / "eden144.tsv"
    with path.open(encoding="utf-8-sig") as stream:
        fixed = {int(r["id"].rsplit("-", 1)[1]): r["id"] for r in csv.DictReader(stream, delimiter="\t")}
    official = json.loads((folder / "official.json").read_bytes())["packs"][0]
    first = None
    for state in ("on", "off"):
        directory = folder / state
        doc = json.loads((directory / "state.json").read_bytes())
        check([p["id"] for p in doc["packs"]] == [official["id"], *[r["pack"] for r in wanted.values()]],
              "两包同开时的次序或素材库身份错误")
        check([p["enabled"] for p in doc["packs"]] == [state == "on", True, True], "两包开关位置不符")
        message = "已使用 Core 的场景素材" if state == "on" else "已恢复原版另唱列表"
        check(message in doc["packs"][0]["notes"], f"开关后缺少提示 {message}")
        slots = {}
        for pack, sample in zip(doc["packs"][1:], wanted.values()):
            expected = sample[state]
            rows = [r for r in pack["songs"] if r["status"] == "ok"]
            check(len(pack["songs"]) == 12 and {r["original"] for r in rows} == expected.keys(), "实际收歌不符")
            for row in rows:
                pv, key = row["original"], row["id"]
                target = expected[pv]
                check(key == fixed.get(pv, f"{sample['pack']}-{pv}") and row["revision"] == target["revision"], f"{pv} 身份或修订不符")
                check(doc["pv"][key]["shown"] == target["mode"], f"{pv} 同开时场景不符 {doc['pv'][key]}")
                mask = sum(1 << int(k[-1]) for k in target["charts"] if k.startswith("extreme."))
                slots[row["slot"]] = [f"{key}/pv-{pv}", target["revision"], str(mask)]
        actual = {}
        for line in (directory / "tables/roster.tsv").read_text("utf-8").splitlines():
            slot, *entry = line.split("\t")
            check(int(slot) not in actual, "成绩表的槽位重复")
            actual[int(slot)] = entry
        check(len(slots) == 21 and actual == slots and len(doc["pv"]) == 21, "成绩表与入选 21 首不同")
        if first is not None:
            check(first == slots, "开关 Core 后成绩、修订、槽位改变")
        first = slots
        additions = tuple(f"pv_{slot:03}.".encode() for slot in slots)
        lines = (directory / "pv_db.txt").read_bytes().splitlines(keepends=True)
        stock = b"".join(line for line in lines if not line.startswith(additions))
        expected_stock = (folder / "pv_db.txt").read_bytes() if state == "on" else original
        check(stock == expected_stock, "两包同开时日版歌曲有额外改动")
        table = (directory / "files.map").read_text("utf-8")
        for line in table.splitlines():
            key, path, _ = line.split("\t")
            check(not any(key.lower().endswith("/" + name.lower()) or path.lower().endswith("/" + name.lower()) for name in locked), f"两包同开挂了加密件 {key}")
        if state == "off":
            check(official["input"] not in table, "关闭 Core 后仍引用素材库原件")
            check_fallback(slots, lines, table)
    print("两包同开，开关 Core 一轮，21 首的成绩键、修订、掩码和运行号一致", flush=True)


def check_fallback(slots, lines, table):
    rows = m.songs(m.properties(b"".join(lines), sorted_keys=False))
    paths = {line.split("\t")[0].removeprefix("/") for line in table.splitlines()}
    check(not any(path.startswith(m.LAYER + "script/") or path == m.LAYER + m.DB for path in paths),
          "关闭 Core 后仍有 3D 场景歌表或谱面")
    films, stills = set(), set()
    for slot, (key, _, _) in slots.items():
        name, number = key.split("/pv-")
        row = rows[slot]
        if int(number) == 1213:
            movie = f"movie/pv_{slot:03}.mp4"
            check(row.get("movie_file_name") == "rom/" + movie and m.SONGS + movie in paths, "1213 影片声明或映射不符")
            films.add(number)
        else:
            group = "SPR_EDIT_JK_" + hashlib.sha256(name.encode()).hexdigest()[:16].upper()
            image = m.SONGS + "2d/" + group.lower() + ".farc"
            check(row.get("field.01.spr_set_back") == group and image in paths and "movie_file_name" not in row,
                  f"{number} 静态背景声明或图集映射不符")
            stills.add(number)
    check(films == {"1213"} and len(stills) == 20, "停用后应有一首影片和二十首静态")
