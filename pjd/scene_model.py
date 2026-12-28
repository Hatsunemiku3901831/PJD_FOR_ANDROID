"""K9 的独立读表器。只用文档中的布局，不调用内核或读取内部转换计划。"""

import csv
import gzip
import re
import struct
from collections import defaultdict
from pathlib import Path

from pjd import romfs_image, song_model, voice_model

SCENE_OPS = {7, 12, 13, 27, 31, 38, 42, 43, 47, 66, 74, 76, 77, 81}
POSES = {"CMN_POSE_DEFAULT_T", "CMN_MRA00_13_01"}
SLOT = re.compile(r"^difficulty\.([^.]+)\.(\d+)\.")
LAYER = "rom_switch_dlc/dlc_patch/rom/"
SONGS = "rom_switch/rom/"
MOT = "rob/dlc_patch_mot_db.farc"
OBJ = "objset/dlc_patch_obj_db.bin"
TEX = "objset/dlc_patch_tex_db.bin"
AUTH = "auth_3d/dlc_patch_auth_3d_db.bin"
SPR = "2d/dlc_patch_spr_db.bin"
AET = "2d/dlc_patch_aet_db.bin"
STAGE = "dlc_patch_stage_data.bin"
HAND = "dlc_patch_hand_item_data.txt"
DB = "dlc_patch_pv_db.txt"
FIELD = "dlc_patch_pv_field.txt"

# 自制向量的原谱修订见 docs/formats/identity.md，切换场景素材不能改变它们。
S_REVISION = "07e63b089e32675562b382ff5a2d85a2364fa473734f6082f37e5a1ed4e33a86"
B_REVISION = "c49d107cdd9e3f3974d338f04eee68bdaa9551c29682a9076625ec2e3e19b82c"
A_REVISION = "e9f272ab37845220ee974babaa9e85006b429b8e1af51acafc7136782e2fa818"


def check(ok, problem):
    if not ok:
        raise ValueError(problem)


def words(data, offset, n=1):
    return struct.unpack_from(f"<{n}I", data, offset)


def text(data, offset):
    return data[offset:data.index(b"\0", offset)].decode()


def farc(data, *, plain=False, marked=None):
    """只读明文。三种头、成员长度、压缩方式按 formats/farc.md 逐项核验。"""
    tag, length, flags = struct.unpack_from(">4sII", data)
    check(tag in {b"FArc", b"FArC", b"FARC"}, "归档魔数")
    check(not plain or tag == b"FArc", "三维特效归档没有按未压缩格式写出")
    check(tag != b"FARC" or not flags & 4, "归档加密，不能作为场景产物")
    pos, end = (32 if tag == b"FARC" else 12), 8 + length
    count = {b"FArc": 2, b"FArC": 3, b"FARC": 4}[tag]
    rows = {}
    while pos < end:
        marker = data.index(0, pos, end)
        name = data[pos:marker].decode()
        offset, size, *extra = struct.unpack_from(f">{count}I", data, marker + 1)
        pos = marker + 1 + 4 * count
        check(name and name not in rows and end <= offset <= offset + size <= len(data), f"成员偏移或重名 {name}")
        raw = data[offset:offset + size]
        if marked is not None:
            # 仅读取自制缓存夹具。gzip 的 mtime 在每个成员头内偏移 4，不在归档头里。
            check(tag == b"FArC" and extra[0] and (raw[4:8] == b"\x11\x22\x33\x44") == marked,
                  f"{name} 旧件标记不符")
        if extra and extra[0] and (count == 3 or extra[1] & 2):
            raw = gzip.decompress(raw)
            check(len(raw) == extra[0], f"成员长度 {name}")
        rows[name] = raw
    check(pos == end and rows, "归档目录长度或成员数错误")
    return rows


def properties(data, *, sorted_keys=True):
    rows = {}
    previous = b""
    for line in data.removeprefix(b"\xef\xbb\xbf").splitlines():
        if not line or line.startswith(b"#"):
            continue
        key, sep, value = line.partition(b"=")
        if not sorted_keys and not sep:
            continue
        check(sep and (not sorted_keys or key > previous), f"属性键乱序、缺等号或重复 {key!r}")
        rows[key.decode()] = value.decode()
        previous = key
    return rows


def songs(fields):
    result = defaultdict(dict)
    for key, value in fields.items():
        m = re.fullmatch(r"pv_(\d+)\.(.+)", key)
        if m:
            result[int(m[1])][m[2]] = value
    return dict(result)


def motion_table(blob):
    data = farc(blob)["mot_db.bin"]
    _, table, groups, count, bone_names, n = words(data, 0, 6)
    bones = [text(data, pos) for pos in words(data, bone_names, n)]
    rows = []
    for index, group in enumerate(words(data, groups, count)):
        name, names, size, ids = words(data, table + 16 * index, 4)
        actions = list(zip(words(data, ids, size), [text(data, off) for off in words(data, names, size)]))
        rows.append((group, text(data, name), actions))
    return bones, rows


def official_bones(images):
    image = images / "romfs.img"
    _, start, size = romfs_image.read_index(image)["rom_switch/rom/rob/mot_db.farc"]
    with image.open("rb") as stream:
        stream.seek(start)
        data = farc(stream.read(size))["mot_db.bin"]
        start, count = words(data, 16, 2)
        bones = [text(data, pos) for pos in words(data, start, count)]
    check(len(bones) == 255, f"日版骨名表共 {len(bones)} 项")
    return bones


def motion_image(body, head):
    # 六个真包里入选的本地组均为整组写出。头中只有组号、首号和末号允许改变。
    return {"body": song_model.digest(body), "header": None if head is None else song_model.digest(head[:32] + head[44:])}


def motion_spans(blob):
    rows = []
    for p in range(0, len(blob), 16):
        row = words(blob, p, 4)
        if row == (0, 0, 0, 0):
            check(all(p + 16 <= r[0] < len(blob) for r in rows), "动作正文起点")
            return rows
        rows.append(row)
    raise ValueError("动作缺结束项")


def object_table(data, *, only_sets=False):
    count, _, table, n, start = words(data, 0, 5)
    groups, meshes = {}, defaultdict(dict)
    for i in range(count):
        name, group, obj, tex, file = words(data, table + i * 36, 5)
        check(group not in groups, f"模型组重号 {group}")
        groups[group] = tuple(text(data, offset) for offset in (name, obj, tex, file))
    if only_sets:
        return groups
    for i in range(n):
        ident, name = words(data, start + i * 8, 2)
        group, sub = divmod(ident, 65536)
        check(group in groups and sub not in meshes[group], f"网格重号或无模型组 {ident}")
        meshes[group][sub] = text(data, name)
    return groups, meshes


def model(data):
    magic, count, _, _, _, names, ids, off, length = words(data, 0, 9)
    check(magic == 0x05062500, "模型文件头")
    # 实物可有同号不同名的多个网格，保留每一对。登记表仍按组和号判重。
    entries = defaultdict(set)
    for index, start in zip(words(data, ids, count), words(data, names, count)):
        entries[index].add(text(data, start))
    return entries, set(words(data, off, length))


def texture_table(data):
    count, start = words(data, 0, 2)
    rows = {}
    for i in range(count):
        ident, label = words(data, start + 8 * i, 2)
        name = text(data, label)
        check(ident >= 200000 and ident not in rows and name, f"贴图登记 {ident}")
        rows[ident] = name
    return rows


def stages(data):
    n, table, _, sizes, lists = words(data, 0, 5)
    result = {}
    for i in range(n):
        row = words(data, table + i * 112, 28)
        name = text(data, row[0])
        offset, = words(data, lists + i * 8 + 4)
        count, = words(data, sizes + i * 4)
        refs = words(data, offset, count)
        check(name not in result, f"重复舞台 {name}")
        result[name] = (row, text(data, row[1]), {r for r in refs if r != 0xffffffff})
    return result


def graphics(data, *, aet=False, only_sets=False):
    count, offset, images, start = words(data, 0, 4)
    width = 5 if aet else 4
    rows = []
    for i in range(count):
        ident, name, path, slot, *sheet = words(data, offset + width * 4 * i, width)
        check(slot == i, f"图集下标 {slot} 与行 {i} 不一致")
        rows.append((ident, text(data, name), text(data, path), sheet, {}))
    if only_sets:
        return rows
    for i in range(images):
        ident, name, info = words(data, start + 12 * i, 3)
        index = info >> 16 if aet else (info & 0xfffffff) >> 15
        check(index < count, f"图或动画 {ident} 的图集越界")
        entries = rows[index][-1]
        check(ident not in entries, f"图或场景重号 {ident}")
        entries[ident] = text(data, name)
    return rows


def animation_images(data):
    result = set()
    for pos in range(0, words(data, 0)[0], 4):
        scene, = words(data, pos)
        if not scene:
            break
        count, offset = words(data, scene + 40, 2)
        for i in range(count):
            n, start = words(data, offset + 20 * i + 12, 2)
            if start:
                result.update(words(data, start, n * 2)[1::2])
    return result - {0xffffffff}


def auth_table(data, sorted_keys=True):
    fields = properties(data, sorted_keys=sorted_keys)
    result = {}
    for key, value in fields.items():
        m = re.fullmatch(r"uid\.(\d+)\.value", key)
        if not m or not value.startswith("A "):
            continue
        prefix = f"uid.{m[1]}."
        category = fields[prefix + "category"]
        ident = int(fields.get(prefix + "org_uid", m[1]))
        check(not sorted_keys or ident not in result, f"三维机关重号 {ident}")
        result[ident] = (value[2:], category)
    if sorted_keys:
        names = {fields[f"category.{i}.value"] for i in range(int(fields["category.length"]))}
        check(result and len(result) == int(fields["uid.length"]) and names == {c for _, c in result.values()},
              "机关登记数量或类别不一致")
    return result


def ids(spec):
    if spec == "-":
        return set()
    selection = set()
    for part in spec.split(","):
        endpoints = [int(n) for n in part.split("-")]
        selection.update(range(endpoints[0], endpoints[-1] + 1))
    return selection


def cases(root, name):
    with (root / "tests" / name).open(encoding="utf-8") as file:
        entries = list(csv.DictReader(file, delimiter="\t"))
    key = next(iter(entries[0]))
    result = {row[key]: row for row in entries}
    check(len(result) == len(entries) and all(all(row.values()) for row in entries), f"期望缺列或重名 {name}")
    return result


def references(key):
    return re.sub(r"^difficulty\.(easy|normal|hard|extreme)\.\d+\.", "", key)


def primary(row):
    refs = defaultdict(set)
    for key, value in row.items():
        key = references(key)
        if re.fullmatch(r"motion(?:\dP)?\.\d+", key) and value not in POSES:
            refs["motions"].add(value)
        elif re.fullmatch(r"field\.\d+\.(?:ex_)?stage", key):
            refs["stages"].add(value)
        elif re.fullmatch(r"field\.\d+\.spr_set_back", key):
            refs["backs"].add(value)
    return refs


def originals(folder, facts):
    """从源表、实物和本机实装底算可用的主素材。登记或文件缺一不可。"""
    rom = folder / "rom"
    avail = {k: set(facts[k]) for k in ("stages", "motions", "backs")}
    if (db := rom / "rob/mod_mot_db.farc").exists():
        bones, groups = motion_table(db.read_bytes())
        check(bones == facts["bones"], f"{folder.name} 动作骨名不符")
        for _, name, actions in groups:
            if (rom / f"rob/mot_{name}.farc").exists():
                avail["motions"].update(v for _, v in actions)
    if (db := rom / "mod_stage_data.bin").exists():
        sets = object_table((rom / "objset/mod_obj_db.bin").read_bytes(), only_sets=True)
        for name, (row, _, _) in stages(db.read_bytes()).items():
            if row[2] in sets and (rom / "objset" / sets[row[2]][3]).exists():
                avail["stages"].add(name)
    if (db := rom / "2d/mod_spr_db.bin").exists():
        for _, name, file, *_ in graphics(db.read_bytes(), only_sets=True):
            if name.startswith("SPR_EDIT_") and (rom / "2d" / Path(file).with_suffix(".farc")).exists():
                avail["backs"].add(name)
    return avail


def scene_fields(fields, extra, discarded):
    """从 K6 独立选谱丢弃项推算原槽到输出槽。只把原包补表叠到胜出的登记上。"""
    slots = {}
    for level in song_model.LEVELS:
        prefix = f"difficulty.{level}."
        out = 0
        for i in range(int(fields.get(prefix + "length", "0"))):
            src = f"{prefix}{i}."
            if src + "script_file_name" in fields and f"{level}.{i}" not in discarded:
                slots[src] = f"{prefix}{out}."
                out += 1
    merged = {}
    for key, value in (fields | extra).items():
        if match := SLOT.match(key):
            if match[0] not in slots:
                continue
            key = slots[match[0]] + key[match.end():]
        merged[key] = value
    return merged


def original_modes(folder, facts, row):
    """独立复算指定真包本版的入选歌、场景指令、主素材和影片。"""
    raw = song_model.read_songs(folder)
    accepted = song_model.package(folder)
    kept = {int(key): v for key, v in accepted.items() if not v["reason"]}
    check(len(kept) == int(row["accepted"]) and set(raw) - set(kept) == ids(row["removed"]), f"{folder.name} 收歌数")
    inventory = originals(folder, facts)
    extra = {}
    for name in ("pv_field.txt", "mod_pv_field.txt"):
        if (table := folder / "rom" / name).exists():
            for pv, fields in songs(properties(table.read_bytes(), sorted_keys=False)).items():
                extra.setdefault(pv, {}).update(fields)
    if folder.name == "Restore Cut Songs":
        locked = list((folder / "rom/objset").glob("stgpv019*.farc"))
        check(len(locked) == 15, "19 号加密归档数变化")
        for file in locked:
            with file.open("rb") as stream:
                tag, _, flags = struct.unpack(">4sII", stream.read(12))
            check(tag == b"FARC" and flags & 4, f"{file.name} 归档头已变")
    if folder.name == "EdenF2ndPack":
        check(set(extra) == set(kept), "F 2nd 场景表缺歌")
    reflect = {}
    if folder.name == "X Song Pack":
        rows = stages((folder / "rom/mod_stage_data.bin").read_bytes())
        db = (folder / "rom/objset/mod_obj_db.bin").read_bytes()
        n, start = words(db, 12, 2)
        names = {ref: text(db, label) for i in range(n) for ref, label in [words(db, start + i * 8, 2)]}
        for name, (entry, _, _) in rows.items():
            check(entry[7] >> 16 == entry[2], f"{name} 附加网格组号与主组不同")
            index = entry[7] & 65535
            if entry[7] in names:
                check(names[entry[7]] == name + "_REFLECT", f"{name} 附加网格的名字不同")
                reflect[name] = index
            else:
                check(index == 65535 or name == "STGPV822" and index == 3, f"{name} 额外缺少网格")
                reflect[name] = None
        check(len(rows) == 32 and sum(i is not None for i in reflect.values()) == 21, "X 附加网格的源登记变化")
    result, changed = {}, {}
    files = {p.relative_to(folder).as_posix().lower(): p for p in (folder / "rom/script").iterdir() if p.is_file()}
    for pv, info in kept.items():
        fields = scene_fields(raw[pv], extra.get(pv, {}), info["discarded"])
        refs = primary(fields)
        missing = {key: names - inventory[key] for key, names in refs.items() if names - inventory[key]}
        selected, scripts = voice_model.samples(raw[pv], files)
        check([(f"{d}.{e}", sha) for d, e, sha in selected] == list(info["charts"].items()),
              f"{folder.name} {pv} 入选的原谱或档次不同")
        scene = any(op[0] in SCENE_OPS for d in scripts for op in song_model.commands(d)) and bool(refs)
        movie = Path(fields.get("movie_file_name", f"rom/movie/pv_{pv:03}.usm"))
        available = any((folder / movie.with_suffix(end)).is_file() for end in (".usm", ".mp4"))
        mode = "movie" if available else "cover"
        if scene and not missing and not (available and fields.get("movie_pv_type") == "ONLY"):
            mode = "scene"
        check(pv in ids(row[mode]), f"{folder.name} {pv} 源表复算 {mode}，缺 {missing}")
        check((mode == "scene" and available) == (pv in ids(row["withFilm"])), f"{folder.name} {pv} 舞台影片")
        result[pv] = dict(mode="3d" if mode == "scene" else mode, movie=available, missing=sorted(missing),
                          revision=info["revision"], charts=info["charts"], refs={k: sorted(v) for k, v in refs.items()})
        if mode == "scene":
            plan = scene_lyrics(raw[pv], info["charts"], scripts)
            result[pv].update(plan)
            total = sum(plan["lyricEdits"].values())
            if total:
                changed[pv] = total
            if folder.name == "X Song Pack" and pv == 830:
                check(list(plan["lyricEdits"].values()) == [133] * 5 and plan["lyricCounts"] ==
                      dict(source=153, kept=140, merged=13, missing=0, invalid=0, excess=0),
                      "830 的五档改号数或正文数不同")
        group = f"PV{pv:03}"
        path = folder / "rom/rob" / f"mot_{group}.farc"
        if mode == "scene" and path.is_file():
            body = farc(path.read_bytes())[f"mot_{group}.bin"]
            header = path.with_name(f"mothead_{group}.bin")
            result[pv]["action"] = motion_image(body, header.read_bytes() if header.exists() else None)
        if reflect:
            result[pv]["reflect"] = reflect[f"STGPV{pv}"]
    edits = ",".join(f"{pv}:{n}" for pv, n in sorted(changed.items())) or "-"
    check(edits == row["lyricEdits"], f"{folder.name} 3D 改号实际为 {edits}")
    return result


def scene_lyrics(fields, originals, scripts):
    """把整份期望谱和各语言显示序列分开取摘要，保留原谱作为修订依据。"""
    events = [voice_model.events(data) for data in scripts]
    lines = voice_model.lyrics(fields)
    numbers, shown, counts = voice_model.lyric_plan(lines, events)
    table = voice_model.lyric_table(lines, events, numbers)
    output, timelines, edits = {}, {}, {}
    for key, data, chart, sentences in zip(originals, scripts, events, shown, strict=True):
        edits[key] = sum(n != numbers.get(n, 0) for _, n, _ in chart)
        output[key] = song_model.digest(voice_model.renumber(data, numbers))
        timelines[key] = voice_model.lyric_hash(sentences)
        check(edits[key] or output[key] == originals[key], f"{key} 无改号时整谱有变")
    bodies = len(set(numbers.values()) - {0})
    counts.update(source=len(numbers), kept=bodies, merged=len(numbers) - bodies - counts["excess"])
    return dict(outputCharts=output, lyricTimeline=timelines, lyricEdits=edits, lyricCounts=counts,
                lyricTable=voice_model.lyric_hash(table))
