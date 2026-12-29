"""从本机官方歌制作隔离的 900 号验收层，所有产物只进 private。"""

import argparse
import gzip
import json
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

from pjd import base, config, inputs, library_check, scene_model
from pjd.toolchain import wsl_command

LONG = "月光落在海面上，白色的浪花一路向前，直到天明才回家。"
SHORT = "天明了。"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--title")
    parser.add_argument("--body", action="store_true")
    parser.add_argument("--narrow", action="store_true")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--four", action="store_true")
    mode.add_argument("--remap", action="store_true")
    args = parser.parse_args()
    cfg = config.load()
    tool = base.prepare(cfg)
    selected = [] if args.body else [r["name"] for r in inputs.image_rows(cfg.profile) if r["name"] != "romfs"]
    stock, _ = base.make(cfg, tool, selected, cfg.build / "base")
    lab = cfg.root / "private/lab"
    name = "song-layer" + ("-four" if args.four else "-remap" if args.remap else "")
    if args.narrow:
        name += "-narrow"
    dest = lab / (name + ("-body" if args.body else "") + ("-title" if args.title else ""))
    work = lab / "C2"
    work.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=work) as temp:
        root = Path(temp)
        source = root / "pack"
        numbers = list(range(900, 904 if args.four else 901))
        prepare(cfg, source, numbers, args.title)
        layer = convert(cfg, tool[0], stock, root, source)
        export(layer, root / "ready", [904] if args.remap else numbers, narrow=args.narrow)
        if dest.exists():
            previous = Path(tempfile.mkdtemp(dir=work))
            dest.rename(previous / dest.name)
        (root / "ready").rename(dest)
    print(dest.relative_to(cfg.root))


def prepare(cfg, folder, numbers, title):
    # 沿用官方第 40 首的两档、原音轨和歌词时刻，替换试验用文字。
    assert 76 <= len(LONG.encode()) <= 255
    sources = inputs.romfs_sources(cfg, inputs.image_rows(cfg.profile))
    original, = [p for source in sources.values() for p in source.glob("rom_switch_dlc/*/rom/script/pv_040_hard.dsc")]
    rom = original.parents[1]
    database, = rom.glob("*_pv_db.txt")
    fields = scene_model.songs(scene_model.properties(database.read_bytes(), sorted_keys=False))[40]
    # 与真机选曲可见的四曲试验层一致。换到 904 时仍沿用 900 的读音。
    readings = {900: fields["song_name_reading"], 901: "てすときゅうまるいち",
                902: "てすときゅうまるに", 903: fields["song_name_reading"]}
    folder.mkdir()
    (folder / "config.toml").write_text('name="C2"\nid="pjdfa-demo"\ninclude=["."]\n', "utf-8")
    rows = []
    for pv in numbers:
        song = {k: v for k, v in fields.items() if k.startswith(("difficulty.hard.", "difficulty.extreme.0.", "sabi."))
                or k in ("song_file_name", "bpm", "date")}
        song.update({"difficulty.extreme.length": "1", "song_name": title or f"TEST {pv}",
                     "song_name_reading": readings[pv], "lyric.001": LONG, "lyric.002": SHORT})
        for key, value in sorted(song.items()):
            if key.endswith("_file_name"):
                target = value.replace("pv_040", f"pv_{pv}")
                out = folder / target
                out.parent.mkdir(parents=True, exist_ok=True)
                out.hardlink_to(rom.parent / value)
                value = target
            rows.append(f"pv_{pv}.{key}={value}\n")
    (folder / "rom/mod_pv_db.txt").write_text("".join(rows), "utf-8", newline="\n")


def convert(cfg, executable, stock, root, source):
    mods = root / "mods"
    mods.mkdir()
    media = root / "media"
    media.mkdir()

    def call(op, **fields):
        request = dict(fields, mods=mods, base=stock)
        encoded = json.dumps(request, default=lambda p: p.relative_to(cfg.root).as_posix()).encode()
        result = subprocess.run(wsl_command(cfg.tools, executable, "device-" + op), cwd=cfg.root,
                                input=encoded, stdout=subprocess.PIPE, check=True, timeout=60)
        return json.loads(result.stdout)

    pack = library_check._identity(source)
    call("import", source=source, imported="2026-01-01T00:00:00Z", available=shutil.disk_usage(root).free,
         media=media)
    folder = library_check._published(call, mods, stock, [pack])
    expected, _ = library_check._charts(source, pack)
    actual = {tuple(row[1:]) for _, row in library_check._lines(folder / "tables/roster.tsv")}
    if actual != set(expected.values()):
        raise ValueError(f"核对自制歌单失败 {actual}，应为 {expected}")
    return folder


def narrow_table(wide):
    groups, _, count, offset = struct.unpack_from("<4I", wide)
    if groups > 4096:
        raise ValueError("试验层图集数超过窄表容量")
    result = bytearray(wide)
    for i in range(count):
        pos = offset + 12*i + 8
        word, = struct.unpack_from("<I", wide, pos)
        group = (word & 0x0fffffff) >> 15
        if group >= groups:
            raise ValueError(f"宽表第 {i + 1} 行图集索引越界")
        struct.pack_into("<I", result, pos, (word & 0xf0007fff) | (group << 16))
    return result


def relabel_tiles(raw, changes, *, shared=False):
    """测试层重排三位号，只换短名表。压缩纹理可能包含同样的字节，不能全局替换。"""
    _, txp, _, count, _, _, names, _ = struct.unpack_from("<8I", raw)
    positions = struct.unpack_from(f"<{count}I", raw, names)
    if shared:
        # 自备母版只在末尾追加本批歌单，原小图及其短名不得改写。
        positions = positions[count - len(changes):]
    labels = [raw[p:p+3] for p in positions if p + 4 <= txp and not raw[p+3]]
    if len(labels) != len(positions) or len(changes) != len(positions) or set(labels) != set(changes):
        raise ValueError("试验层小图短名与歌单不匹配")
    data = bytearray(raw)
    for p, old in zip(positions, labels):
        data[p:p+3] = changes[old]
    return bytes(data)


def export(folder, target, numbers, *, narrow=False):
    # 900 至 904 是 Eden 的保留号。只在隔离试验层改运行号，不碰库的正式发号和成绩身份。
    tables = target / "tables"
    shutil.copytree(folder / "tables", tables)
    roster = tables / "roster.tsv"
    rows = roster.read_text("utf-8").splitlines()
    by_original = {int(line.split("\t")[1].split("/pv-")[1]): line for line in rows}
    pairs = [(by_original[k], n) for k, n in zip(sorted(by_original), numbers, strict=True)]
    changes = {line.split("\t")[0].encode(): str(pv).encode() for line, pv in pairs}
    roster.write_bytes(b"".join(str(pv).encode() + b"\t" + line.encode().split(b"\t", 1)[1] + b"\n"
                                for line, pv in pairs))

    def rename(data):
        return re.sub(rb"(pv_?|PV|PVTMB_|SONG_(?:BG|JK|LOGO))(\d{3})(?!\d)",
                      lambda m: m[1] + changes.get(m[2], m[2]), data)

    files = {}
    for path, (src, size) in library_check._read_map(folder).items():
        name = rename(path.encode()).decode()
        dest = target / ("out" + name)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.name == "gm_pv_list_tbl.farc":
            raw = src.read_bytes()
            content = scene_model.farc(raw)["gm_pv_list.bin"]
            for old, new in changes.items():
                if content.count(b".id=" + old) != 1:
                    raise ValueError(f"选曲表缺少或重复 {old}")
                content = content.replace(b".id=" + old, b".id=" + new)
            packed = gzip.compress(content, mtime=0)
            dest.write_bytes(raw[:31] + struct.pack(">II", len(packed), len(content)) + packed)
            if scene_model.farc(dest.read_bytes())["gm_pv_list.bin"] != content:
                raise ValueError("选曲表回读失败")
        elif dest.name in ("pv_db.txt", "spr_db.bin"):
            data = rename(src.read_bytes())
            dest.write_bytes(narrow_table(data) if narrow and dest.name == "spr_db.bin" else data)
        elif dest.name in ("spr_sel_pvtmb_mod.farc", "spr_sel_pvtmb.farc"):
            raw = src.read_bytes()
            member = dest.stem + ".bin"
            content = relabel_tiles(scene_model.farc(raw)[member], changes, shared=dest.name == "spr_sel_pvtmb.farc")
            packed = gzip.compress(content, mtime=0)
            start = 8 + struct.unpack_from(">I", raw, 4)[0]
            dest.write_bytes(raw[:start-8] + struct.pack(">II", len(packed), len(content)) + packed)
            if scene_model.farc(dest.read_bytes())[member] != content:
                raise ValueError("试验层小图归档回读失败")
        elif dest.name.startswith("spr_sel_pv"):
            raw = src.read_bytes()
            dest.write_bytes(rename(raw[:raw.index(b"\0", 12)]) + raw[raw.index(b"\0", 12):])
        else:
            dest.hardlink_to(src)
        files[name] = dest.stat().st_size
    lines = "".join(f"{name}\tout{name}\t{size}\n" for name, size in sorted(files.items()))
    (target / "files.map").write_bytes(lines.encode())
    result = json.loads((folder / "result.json").read_bytes())
    result["files"] = {p.relative_to(target).as_posix(): p.stat().st_size
                       for p in target.rglob("*") if p.is_file()}
    (target / "result.json").write_text(json.dumps(result, sort_keys=True) + "\n", "utf-8", newline="\n")
    library_check._read_map(target)
    library_check._check_tables(target, result["packs"])


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
