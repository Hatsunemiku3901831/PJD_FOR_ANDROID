"""K14。按原表和原谱独立排每档的歌词事件，用实际输出回读。时间单位为 10 微秒。"""

import hashlib
import json
import re
import struct
from collections import Counter, defaultdict
from functools import lru_cache

from pjd import inputs, romfs_image, song_model as model
from pjd.eden import revision

REFUSED = {1206, 1224, 1312, 1375}
MISSING = {(1500, 4), (1552, 1), (1552, 2), (719, 1), (1299, 1)}


def official(cfg):
    stock = {}
    for row in inputs.image_rows(cfg.profile):
        path = inputs.image_path(cfg.images, row)
        head, index = romfs_image.read_table(path)
        if hashlib.sha256(head + index).hexdigest() != row["index"]:
            raise ValueError(f"{row['name']} 的目录摘要不符")
        for name in romfs_image.read_index(path):
            if "/rom/sound/song/" in "/" + name and name.lower().endswith(".ogg"):
                short = ("/" + name).rsplit("/rom/", 1)[1]
                stock[short.lower()] = short
    return stock


def lyrics(fields):
    lines = defaultdict(dict)
    for key, value in fields.items():
        if m := re.fullmatch(r"(lyric(?:_[a-z]+)?)\.(\d+)", key):
            lines[int(m[2])][m[1]] = value.rstrip(" \t").encode("utf-8")
    return lines


def events(data):
    tick, words = 0, []
    for op, *args in model.commands(data):
        if op == 1:
            tick = args[0]
        elif op == 24:
            words.append((tick, *args))
    return words


def valid_languages(row):
    return {k: v for k, v in row.items() if len(v) <= 255 and b"\0" not in v}


def needs_merge(ids):
    return len(ids) > 149 or any(n > 149 for n in ids)


def lyric_plan(lines, charts):
    """从入选的原谱和歌表独立算发号、逐句显示和异常计数。"""
    text = {}
    invalid = set()
    for i, row in lines.items():
        main = row.get("lyric")
        if not main:
            continue
        if b"\0" in main or len(main) > 255:
            invalid.add(i)
        else:
            text[i] = tuple(sorted(valid_languages(row).items()))
    order, missing = [], set()
    for rank, chart in enumerate(charts):
        last = max((pos for pos, (_, n, _) in enumerate(chart) if n in text), default=len(chart))
        for pos, (tick, n, _) in enumerate(chart):
            if pos < last and n > 0 and "lyric" not in lines.get(n, {}):
                missing.add(n)
            if n in text:
                order.append((tick, rank, pos, n))
    first = dict.fromkeys(n for _, _, _, n in sorted(order))
    excess = 0
    if needs_merge(first):
        groups = dict.fromkeys(text[n] for n in first)
        kept = {group: i for i, group in enumerate(list(groups)[:149], 1)}
        numbers = {n: kept.get(text[n], 0) for n in first}
        excess = len(groups) - len(kept)
    else:
        numbers = {n: n for n in first}
        if 0 in first:
            numbers[0] = next(n for n in range(1, 150) if n not in first)
    shown = [[(tick, color, text[n] if numbers.get(n) else None) for tick, n, color in chart] for chart in charts]
    invalid &= {n for chart in charts for _, n, _ in chart}
    return numbers, shown, {"missing": len(missing), "invalid": len(invalid), "excess": excess}


def lyric_table(lines, charts, numbers):
    """不压号时，原表里未被任何档引用的合法行仍在，源 000 的新位置优先。"""
    table = {new: valid_languages(lines[n]) for n, new in numbers.items() if new}
    if not needs_merge(numbers):
        used = {n for chart in charts for _, n, _ in chart}
        for n in lines.keys() - used - table.keys():
            if 1 <= n <= 149 and (row := valid_languages(lines[n])):
                table[n] = row
    return table


def display(lines, charts):
    return lyric_plan(lines, charts)[1:]


def renumber(data, numbers):
    """保留完整原谱，只写指令 24 的第一个参数。"""
    buf = bytearray(data)
    offset = 4
    for command in model.commands(data):
        if command[0] == 24:
            struct.pack_into("<i", buf, offset + 4, numbers.get(command[1], 0))
        offset += 4 * len(command)
    return bytes(buf)


def rendered(lines, chart):
    return [(tick, color, tuple(sorted(lines[n].items())) if n else None) for tick, n, color in chart]


def lyric_hash(data):
    data = json.dumps(data, sort_keys=True, default=bytes.hex, separators=(",", ":")).encode()
    return model.digest(data)


def output(folder, pv):
    fields = {}
    for row in (folder / "song.txt").read_text("utf-8").splitlines():
        key, value = row.split("=", 1)
        prefix, field = key.split(".", 1)
        if int(prefix[3:]) != pv or field in fields:
            raise ValueError(f"{pv} 输出歌表键不对 {key}")
        fields[field] = value
    return fields


def samples(fields, files):
    selected, _, _ = model.select(fields, files)
    by_hash = {}
    for key, name in fields.items():
        if key.endswith(".script_file_name") and name.lower() in files:
            data = files[name.lower()].read_bytes()
            by_hash[model.digest(data)] = data
    return selected, [by_hash[sha] for _, _, sha in selected]


def verify_text(name, pv, fields, selected, sources, directory, row):
    label = f"{name} {pv}"
    db = output(directory, pv)
    original = [events(source) for source in sources]
    lines = lyrics(fields)
    expected, counts = display(lines, original)
    result = lyrics(db)
    found, written = [], []
    for level in model.LEVELS:
        for i in range(int(db["difficulty." + level + ".length"])):
            stem = f"difficulty.{level}.{i}."
            found.append((level, int(db[stem + "edition"])))
            data = (directory / db[stem + "script_file_name"]).read_bytes()
            written.append(events(data))
    if found != [c[:2] for c in selected] or counts != row["counts"]:
        raise ValueError(f"{label} 转换前后档位或空句计数不符 {counts} / {row['counts']}")
    if result.get(0, {}).get("lyric") or any(n < 0 or n > 149 for n in result):
        raise ValueError(f"{label} 歌词正号越界或 000 非空")
    if any(len(v) > 255 or b"\0" in v for line in result.values() for v in line.values()):
        raise ValueError(f"{label} 输出歌词字节不合规")
    if row["long"] != any(len(line.get("lyric", b"")) > 75 for line in result.values()):
        raise ValueError(f"{label} 长歌词声明与实际输出不符")
    for i, chart in enumerate(written):
        actual = rendered(result, chart)
        if len(actual) != len(expected[i]):
            raise ValueError(f"{label} {found[i]} 歌词事件数不同")
        for j, (left, right) in enumerate(zip(expected[i], actual)):
            if left != right:
                raise ValueError(f"{label} {found[i]} 第 {j + 1} 句，{left[0] / 100:g} 毫秒的时刻、颜色或正文有变")
    ids = [n for chart in original for _, n, _ in chart]
    empty = {n for n in ids if lines.get(n, {}).get("lyric") == b""}
    if pv == 1286 and (set(ids) != set(range(313)) or ids.count(0) != 16 or empty != {45, 79}
                       or len({n for chart in written for _, n, _ in chart if n}) != 80):
        raise ValueError("1286 的正号、清屏、明写空值或合并后正文数不符")
    if pv == 1282 and 66 not in empty:
        raise ValueError("1282 缺少明写的空值 066")
    if pv == 1201 and (ids.count(-1) != 2 or counts["missing"]):
        raise ValueError("1201 两个 -1 清屏未独立核实")
    return db, Counter(counts, events=len(ids), charts=len(written), long=row["long"])


def check_package(folder, target, rows, stock):
    files = {x.relative_to(folder).as_posix().lower(): x for d in ("script", "sound/song")
             for x in (folder / "rom" / d).iterdir() if x.is_file()}
    chart = {k: v for k, v in files.items() if k.endswith(".dsc")}
    source = model.read_songs(folder)
    actual = {r["original"]: r for r in rows}
    reject = REFUSED if folder.name.startswith("Eden") else {807, 817} if folder.name == "X Song Pack" else set()
    if actual.keys() != set(source) - reject or len(rows) != len(actual):
        raise ValueError(f"{folder.name} 原号、收歌数与 K6 不同")
    counters, missing, revisions = Counter(), set(), {}

    @lru_cache(None)
    def playable(file):
        return model.vorbis(file.read_bytes())

    for pv, row in sorted(actual.items()):
        fields = source[pv]
        selected, data = samples(fields, chart)
        expected = revision(selected)
        if row["revision"] != expected:
            raise ValueError(f"{folder.name} {pv} 不是按原谱算的修订")
        revisions[pv] = expected
        db, totals = verify_text(folder.name, pv, fields, selected, data, target / str(pv), row)
        counters.update(totals)
        original = max(1, int(fields.get("another_song.length", "0")))
        kept = []
        for i in range(original):
            stem = f"another_song.{i}." if i else ""
            path = fields[stem + "song_file_name"].lower()
            rel = path.removeprefix("rom/")
            if path not in files and rel not in stock:
                if not i:
                    raise ValueError(f"{folder.name} {pv} 找不到主音轨")
                missing.add((pv, i))
                continue
            if path in files and not playable(files[path]):
                raise ValueError(f"{folder.name} {pv} 第 {i} 条音轨坏")
            kept.append((i, rel if path in files else "rom/" + stock[rel]))
        if [(r["index"], r["path"]) for r in row["audio"]] != kept:
            raise ValueError(f"{folder.name} {pv} 音轨来源或顺序不符")
        if int(db.get("another_song.length", "1")) != len(kept):
            raise ValueError(f"{folder.name} {pv} 另唱长度不同")
        if pv == 1500 and (len(kept) != 4 or "少了第 4 条另唱，原唱能用" not in row["voiceNotes"]):
            raise ValueError("1500 缺第 4 条，原唱和前三条另唱应正常")
        for j, (idx, _) in enumerate(kept[1:], 1):
            if db[f"another_song.{j}.name"] != fields[f"another_song.{idx}.name"]:
                raise ValueError(f"{folder.name} {pv} 另唱第 {idx} 条的名称或次序有变")
        counters.update(songs=1, alternates=original - 1, lost=original - len(kept),
                        borrowed=int(any(t.get("owner") != row["owner"] for t in row["audio"])))
    return dict(counters), missing, revisions
