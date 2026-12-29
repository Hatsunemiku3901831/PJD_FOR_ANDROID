"""独立回读 FMH3、字格和缺字名单。真实输入只核生效歌曲的歌名及入选谱引用的歌词。"""

import json
import struct

from pjd import romfs_image, song_model, voice_model
from pjd.scene_model import check, farc, words

FONT = "rom_switch/rom/fontmap.farc"
# K7 自制图中四组各保留 265 个歌词字和 5 个优先字。另有 54 个附加字。
KEPT = {*range(0x4E00, 0x4E00 + 1060), *range(0x4E00 + 1080, 0x4E00 + 1100)}
EXTRA = set(range(0x7000, 0x7036))
MISSING = [*range(0x4E00 + 1060, 0x4E00 + 1080), *range(0x7036, 0x703C), 0x7100]


def tables(data):
    check(data[:4] == b"FMH3", "字表文件头不符")
    count, start = words(data, 8, 2)
    result = {}
    for header in words(data, start, count):
        index, = words(data, header)
        length, offset = words(data, header + 20, 2)
        rows = list(struct.iter_unpack("<IBBBB", data[offset:offset + 8 * length]))
        check(index not in result and len({row[0] & 0xffff for row in rows}) == length, f"字表 {index} 缺行或重号")
        result[index] = rows
    check(len(result) == 20, "字表应有 20 组")
    return result


def origin(x, y):
    return 38 * x & ~3, (4096 - (y + 1) * 38) & ~3


def verify(original, archive, tsv, cells, extra):
    before = tables(original)
    files = farc(archive)
    check(files.keys() == {"fontmap.bin"}, "字表归档成员不符")
    after = tables(files["fontmap.bin"])
    check(before.keys() == after.keys(), "输出字表编号变化")
    additions = {}
    for index, old in before.items():
        check(after[index][:len(old)] == old, f"字表 {index} 原记录变化")
        added = after[index][len(old):]
        if index in (15, 17):
            additions[index] = added
        else:
            check(not added, f"额外改写字表 {index}")
    rows = additions[15]
    check(rows == additions[17], "字表 15、17 新增记录不同")
    check({r[0] & 0xffff for r in rows[:len(cells)]} == cells, "复制的字与期望不符")
    check({r[0] for r in rows[len(cells):]} == extra, "附加字与期望不符")
    source = {r[0] & 0xffff: r for r in before[18]}
    lines, occupied = [], set()
    for i, (raw, x, y, pad, width) in enumerate(rows):
        code = raw & 0xffff
        dx, dy = origin(x, y)
        check(0 <= dx <= 4056 and 0 <= dy <= 4056, f"U+{code:04X} 目标越界")
        # 每格 40×40，起点按 4 像素对齐。以 BC3 块为单位核查全部目标。
        blocks = {(dx + j, dy + k) for j in range(0, 40, 4) for k in range(0, 40, 4)}
        check(occupied.isdisjoint(blocks), f"U+{code:04X} 与前面的格子重叠")
        occupied.update(blocks)
        if code in cells:
            value, sx, sy, a, b = source[code]
            check((raw, pad, width) == (value, a, b), f"U+{code:04X} 字格属性变化")
            check(1 <= x <= 106 and 69 <= y <= 106 and (sx - x) % 2 == (sy - y) % 2 == 0,
                  f"U+{code:04X} 超出预留区或源和目标奇偶不同")
            left, top = origin(sx, sy)
            lines.append(f"cell\t{left}\t{top}\t{dx}\t{dy}\n")
        else:
            check((x, y, pad, width) == ((i - len(cells)) * 2, 67, 0, 36), f"U+{code:04X} 附加格错误")
            lines.append(f"extra\t{code:x}\n")
    check(tsv == "".join(lines).encode(), "font.tsv 行序、坐标或附加码位与字表不同")


def host_glyphs():
    from pjd.glyphs import characters
    return "\u200b" + "".join(c for c in characters() if ord(c) <= 65535)


def fixtures(out):
    check((out / "known.txt").read_text("utf-8") == host_glyphs(), "内核额外字形与宿主的可用名单不同")
    original = (out / "original.bin").read_bytes()
    source = {r[0] & 0xffff: r[1:3] for r in tables(original)[18]}
    positions = {(x, y) for y in range(12) for x in range(100 if y < 10 else 50)}
    check({source.get(0x4E00 + i) for i in range(1100)} == positions, "自制表 1100 个源格不符")
    verify(original, (out / "romfs" / FONT).read_bytes(), (out / "tables/font.tsv").read_bytes(), KEPT, EXTRA)
    check(list(map(ord, (out / "missing.txt").read_text("utf-8"))) == MISSING, "优先次序或 27 个缺字不符")
    empty = out / "nochange"
    check(not (empty / "romfs" / FONT).exists() and not (empty / "tables/font.tsv").read_bytes(),
          "已有字不应产生字表或补字行")


def characters(folder):
    files = {p.relative_to(folder).as_posix().lower(): p for p in (folder / "rom/script").iterdir() if p.is_file()}
    result, count = set(), 0
    for pv, fields in song_model.read_songs(folder).items():
        # K6 已逐曲核过 X 这两首因主音轨损坏未入选。
        if folder.name == "X Song Pack" and pv in (807, 817):
            continue
        _, sources = voice_model.samples(fields, files)
        if not sources:
            continue
        count += 1
        result.update(fields["song_name"])
        lines = voice_model.lyrics(fields)
        ids, _, _ = voice_model.lyric_plan(lines, [voice_model.events(raw) for raw in sources])
        for n, slot in ids.items():
            if slot:
                result.update(lines[n]["lyric"].decode())
    return "".join(sorted(result)), count


def prepare(cfg, out):
    image = cfg.images / "romfs.img"
    _, offset, size = romfs_image.read_index(image)[FONT]
    with image.open("rb") as stream:
        stream.seek(offset)
        raw = farc(stream.read(size))["fontmap.bin"]
    source = tables(raw)
    supported = {row[0] & 0xffff for index in (15, 18) for row in source[index]}
    supported.update(map(ord, host_glyphs()))
    chars, missing, total = {}, {}, 0
    for name in song_model.samples(cfg)[:18]:
        text, count = characters(cfg.mods / name)
        chars[name] = text
        total += count
        missing[name] = "".join(c for c in text if ord(c) not in supported)
    check(total == 218 and {k: v for k, v in missing.items() if v} == {"EdenMasochistEditPack": "\u3314"},
          "18 包生效曲数或缺字已变")
    (out / "jp.bin").write_bytes(raw)
    (out / "real.json").write_text(json.dumps(chars, ensure_ascii=False), "utf-8")
    return missing
