"""离线核对本机的规范汉字表和未加密 FMH3，生成可复核的缺字名单。"""

import argparse
import hashlib
import re
import zipfile
from pathlib import Path

from pjd import config, font_check, glyphs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("table", type=Path, help="Unicode 17.0.0 Unihan.zip")
    args = parser.parse_args()
    if hashlib.sha256(args.table.read_bytes()).hexdigest() != "f7a48b2b545acfaa77b2d607ae28747404ce02baefee16396c5d2d7a8ef34b5e":
        raise ValueError("Unihan.zip 摘要有误，见 THIRD-PARTY.md")
    with zipfile.ZipFile(args.table) as archive:
        points = standard(archive.read("Unihan_OtherMappings.txt").decode("utf-8"))
    cfg = config.load()
    maps = font_check.tables(original(cfg))
    stock = {chr(row[0] & 65535) for i in (15, 17, 18) for row in maps[i]}
    # 保留内核原先就能分配的 U+5AF2，零宽空格由内核登记，不占格。
    extra = (points - stock) | set("↗█嚕樑啰阇嫲")
    unsupported = sorted(c for c in extra if ord(c) > 65535)
    dest = cfg.root / "private/lab/C8"
    dest.mkdir(exist_ok=True, parents=True)
    (dest / "glyphs.txt").write_text("".join(sorted(extra)) + "\n", "utf-8", newline="\n")
    print(f"规范汉字 {len(points)}，字形 {len(extra)}，双字重 {len(extra) * 3200} 字节，见 {dest}")
    if unsupported:
        print(f"{len(unsupported)} 个码位超过 FMH3 的 16 位上限，名单中保留，不能登记到游戏")
    if len(extra) * 3200 > 8 << 20:
        raise SystemExit("双字重超过 8 MiB，尚未生成字形包")
    if glyphs.characters() != "".join(sorted(extra)):
        raise SystemExit("与 features/zh-hans/glyphs.txt 不同，请先核对名单")


def write_swift():
    """从已登记名单写入内核可使用的 16 位码位，不依赖游戏原件。"""
    points = "".join(c for c in glyphs.characters() if ord(c) <= 65535)
    target = config.ROOT / "modkit/Sources/PJDModKit/AndroidGlyphs.generated.swift"
    target.write_text('// 由 pjd.glyph_list.write_swift() 从 features/zh-hans/glyphs.txt 生成。\n'
                      f'let androidGlyphs = Glyphs("\\u{{200b}}{points}".unicodeScalars)\n',
                      "utf-8", newline="\n")


def standard(text):
    rows = re.findall(r"^U\+([0-9A-F]+)\tkTGH\t2013:([0-9]+)$", text, re.MULTILINE)
    if sorted(int(n) for _, n in rows) != list(range(1, 8106)):
        raise ValueError("kTGH 2013 序号应为 1 至 8105")
    chars = [chr(int(c, 16)) for c, _ in rows]
    if len(chars) != 8105 or len(set(chars)) != 8105:
        raise ValueError("《通用规范汉字表》应有 8105 个不同码位")
    return set(chars)


def original(cfg):
    image = cfg.images / "romfs.img"
    _, offset, size = font_check.romfs_image.read_index(image)[font_check.FONT]
    with image.open("rb") as stream:
        stream.seek(offset)
        data = stream.read(size)
    tables = cfg.root / "modkit/Sources/PJDModKit" / f"Tables.{cfg.profile.parent.name}.generated.swift"
    digest, = re.findall(r'"FONT_SHA":"([0-9a-f]{64})"', tables.read_text("utf-8"))
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"{font_check.FONT} 摘要与内核记录不符")
    return font_check.farc(data)["fontmap.bin"]


if __name__ == "__main__":
    main()
