"""K11。从独立期望逐包核对应用后的列表，再逐字节核对成绩歌单。"""

import csv
import json
from itertools import zip_longest

from pjd import config, song_model, songs

CONFLICTS = {803, 805, 816, 818, 819, 820, 827}
COUNTS = {"all": (144, 67), "no-core": (144, 67), "swap": (137, 74), "off": (0, 0)}


def verify(expected, listing, roster, mode):
    try:
        order = plan(expected, listing, mode)
        ordinary = ordinary_slots()
        winners, covered, active, lines, reports = {}, {}, set(), {}, {}
        fixed = 0
        for name, pack in zip(order, listing["packs"]):
            spec = expected[name]
            enabled = mode != "off" and (mode in ("single", "all") or name != song_model.CORE)
            reports[name] = check_pack(name, spec, pack, enabled)
            for row in pack["songs"]:
                pv = row["original"]
                want = spec["songs"][pv]
                label = f"{name} 原号 {pv}"
                winner = winners.get(pv) if enabled and not want["reason"] else None
                check_song(label, want, row, winner)
                if winner:
                    covered[pv] = dict(visible=winner["key"], hidden=want["key"])
                if not enabled or winner or want["reason"]:
                    if row["slot"] is not None:
                        raise ValueError(f"{label} 未生效却占了运行号 {row['slot']}")
                    continue
                winners[pv] = dict(pack=pack["id"], key=want["key"])
                active.add(row["id"])
                fixed += want["slot"] is not None
                shown = listing["pv"].get(row["id"], {}).get("shown")
                background = want["with_core" if mode == "all" else "background"]
                if shown != background:
                    raise ValueError(f"{label} 背景应为 {background}，实际 {shown}")
                add_line(label, row["slot"], want, ordinary, lines)
        check_result(mode, active, listing["pv"], fixed, covered, lines, roster)
        return dict(songs=len(active), fixed=fixed, ordinary=len(active) - fixed, covered=covered,
                    lock_notes=sum(r["lock_notes"] for r in reports.values()), packs=reports)
    except KeyError as exc:
        raise ValueError(f"{mode} 包列表或期望缺少字段 {exc}") from exc
    except (TypeError, AttributeError) as exc:
        raise ValueError(f"{mode} 包列表、歌单或期望的字段类型不符") from exc


def plan(expected, listing, mode):
    if listing["pending"] or listing["shortage"] or listing["deferred"] or listing["bootError"]:
        raise ValueError(f"{mode} 列表仍待应用、缺号、有搁置项或启动错误")
    ids = [p["id"] for p in listing["packs"]]
    if mode == "single":
        names = [name for name, data in expected.items() if [data["id"]] == ids]
        if len(names) != 1:
            raise ValueError(f"单包身份不符或数量不对，实际 {ids}")
        return names
    names = list(expected)
    if mode not in COUNTS or len(names) != 21 or not {"EdenXPack", "X Song Pack", song_model.CORE} <= expected.keys():
        raise ValueError(f"{mode} 场景未知或期望未列齐 21 个包")
    if mode in ("swap", "off"):
        a, b = names.index("EdenXPack"), names.index("X Song Pack")
        names[a], names[b] = names[b], names[a]
    if ids != [expected[name]["id"] for name in names]:
        raise ValueError(f"{mode} 包身份或顺序不符，实际 {ids}")
    return names


def ordinary_slots():
    pool = json.loads((config.PROFILE / "modkit.json").read_bytes())["pools"]["SONG"]
    slots = set(range(pool["min"], pool["max"] + 1)) - set(pool["reserved"])
    for low, high in pool["occupied"]:
        slots.difference_update(range(low, high + 1))
    table = config.ROOT / "profiles" / config.PROFILE.name / "eden144.tsv"
    with table.open(encoding="utf-8-sig") as stream:
        slots.difference_update(int(row["slot"]) for row in csv.DictReader(stream, delimiter="\t"))
    return slots


def check_pack(name, spec, pack, enabled):
    if pack["enabled"] is not enabled:
        raise ValueError(f"{name} 启用状态不符")
    core = spec["kind"] == "素材库"
    if (pack.get("kind") == "素材库") != core:
        raise ValueError(f"{name} 素材库类别不符")
    if core:
        voices = "为 7 首原版歌增加了 10 条另唱" if enabled else "已恢复原版另唱列表"
        if pack["notes"].count("Core 里有 9 首自带谱面的歌，没有列出") != 1 or voices not in pack["notes"]:
            raise ValueError(f"{name} 自带谱或官方另唱说明不符")
    originals = [row["original"] for row in pack["songs"]]
    delta = set(originals) ^ spec["songs"].keys()
    if delta or len(originals) != len(set(originals)):
        raise ValueError(f"{name} 原号差异 {sorted(delta)} 或重复，实际 {originals}")
    accepted = sum(row["status"] in ("ok", "covered") for row in pack["songs"])
    if accepted != spec["accepted"] or (not core and len(originals) != spec["total"]):
        raise ValueError(f"{name} 收歌数 {accepted}/{len(originals)}，期望 {spec['accepted']}/{spec['total']}")
    hair = sum(item["parts"] == "KAMI" for item in pack["items"])
    counts = dict(costumes=len(pack["costumes"]), hair=hair, items=len(pack["items"]) - hair,
                  resources=len(pack["resources"]))
    for key, title in zip(counts, ("衣装", "发型", "配饰", "资源")):
        if spec[key] != counts[key]:
            raise ValueError(f"{name} {title}数应为 {spec[key]}，实际 {counts[key]}")
    if enabled and any(item["status"] != "ok" for group in ("costumes", "items", "resources")
                       for item in pack[group]):
        raise ValueError(f"{name} 衣装、发型、配饰或资源未全部生效")
    notes = sum("固定表的 lock 不同" in note for note in pack["notes"])
    return dict(id=pack["id"], enabled=enabled, accepted=accepted, lock_notes=notes,
                source_bytes=spec["bytes"], library_bytes=pack.get("bytes"), **counts)


def check_song(label, want, row, winner):
    status = "rejected" if want["reason"] else "covered" if winner else "ok"
    if row["status"] != status or row.get("winner") != (winner and winner["pack"]):
        raise ValueError(f"{label} 收歌或覆盖状态不符，实际 {row.get('reason', row['status'])}")
    if row["id"] != want["id"] or row.get("revision") != want["revision"]:
        raise ValueError(f"{label} 成绩身份或整曲修订不符")
    charts = row.get("charts", {})
    actual = {f"{c['difficulty']}.{c['edition']}": c.get("source") or c["revision"] for c in charts.values()}
    if len(actual) != len(charts) or actual != want["charts"]:
        raise ValueError(f"{label} 原谱摘要、难度或版次不符")
    if want["reason"]:
        message = row.get("reason", "")
        prefix = "没有可用谱面" if want["reason"] == "S08" else "主音轨损坏"
        if not message.startswith(prefix):
            raise ValueError(f"{label} 应说明{prefix}，实际 {message}")
        notes = message.split("；")
    else:
        notes = row["pv"]["charts"]
    for slot, code in want["discarded"].items():
        level, index = slot.split(".")
        difficulty = f"{songs.NAMES[level]}第 {int(index) + 1} 槽"
        if not any(difficulty in note and any(msg in note for msg in songs.REASONS[code]) for note in notes):
            raise ValueError(f"{label} {difficulty} 缺少 {code} 的弃谱说明")


def add_line(label, slot, want, ordinary, lines):
    valid = slot in ordinary if want["slot"] is None else slot == want["slot"]
    if slot in lines or not valid:
        raise ValueError(f"{label} 运行号 {slot} 重复、占用保留号或与固定号不符")
    mask = int("extreme.0" in want["charts"]) + 2 * ("extreme.1" in want["charts"])
    lines[slot] = f"{slot}\t{want['key']}\t{want['revision']}\t{mask}\n".encode()


def check_result(mode, active, pv, fixed, covered, lines, roster):
    if active != pv.keys() or len(active) != len(lines):
        raise ValueError(f"{mode} 生效歌曲身份重复或背景列表差异 {active ^ pv.keys()}")
    if mode != "single":
        if (fixed, len(lines) - fixed) != COUNTS[mode]:
            raise ValueError(f"{mode} 固定号 {fixed}、普通号 {len(lines) - fixed}，应为 {COUNTS[mode]}")
        if set(covered) != (set() if mode == "off" else CONFLICTS):
            raise ValueError(f"{mode} 同号覆盖不符，实际 {sorted(covered)}")
    expected = [lines[number] for number in sorted(lines)]
    for i, (want, found) in enumerate(zip_longest(expected, roster.splitlines(keepends=True)), 1):
        if want != found:
            raise ValueError(f"{mode} roster.tsv 第 {i} 行的运行号、成绩键、修订、极限掩码或换行不符")
