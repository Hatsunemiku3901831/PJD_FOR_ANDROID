"""核对真实镜像生成的原版底。期望数据取自另一份实现的全装清单。"""

import hashlib
import json
import struct
import sys
import tempfile
from pathlib import Path

from pjd import base, config, inputs, romfs_image

# 镜像、物理文件、舞台、三维特效、背景、二维集。
EXPECTED = (28, 22391, 995, 9879, 12, 312)
SPRITES = (3926, 23864, 8075)
EMPTY = b"customize_item.length=0\r\n"


def main():
    cfg = config.load()
    versions = [r["name"] for r in inputs.image_rows(cfg.profile) if r["name"] != "romfs"]
    rules = json.loads((cfg.profile / "modkit.json").read_text("utf-8"))
    official = reference(cfg, rules["sprites"])
    tool = base.prepare(cfg)
    with tempfile.TemporaryDirectory(dir=cfg.build) as temp:
        root, metrics = base.make(cfg, tool, versions, Path(temp))
        for path in root.rglob("*"):
            if path.is_file() and b"eden" in path.read_bytes().lower():
                raise ValueError(f"{path} 留有 Eden 内容")
        counts = check_counts(root, rules, versions)
        if counts != EXPECTED:
            raise ValueError(f"全装实测 {counts}，预期 {EXPECTED}")
        wide, _ = check_mount(root / "mount", rules, versions)
        compare_sprites(official, wide)
        print(f"全装统计 {counts}，键 {root.name}，{metrics}")


def check_counts(root, rules, selected):
    doc = json.loads((root / "base.json").read_text("utf-8"))
    files = root / "files"
    assets = json.loads((files / "assets.json").read_text("utf-8"))
    scenes = json.loads((files / "scenes.json").read_text("utf-8"))
    if doc["preset"] != "jp" or doc["artSpace"] != 8192 - SPRITES[0]:
        raise ValueError(f"{root} 父表或剩余图集数错误")
    maximum = rules["pools"]["SONG"]["max"]
    if doc["songMax"] != maximum:
        raise ValueError(f"原版底曲号上限应为 {maximum}")
    for name, actual, spec in (("SONG", doc["occupied"], (267, 270, maximum - 270)),
                               ("MODULE", assets["modules"], (630, 630, 393)),
                               ("ITEM", assets["customs"], (846, 846, 690))):
        pool = rules["pools"][name]
        used = {i for lo, hi in pool["occupied"] for i in range(lo, hi + 1)}
        expected = used | set(pool["reserved"])
        values = {i for i in actual if pool["min"] <= i <= pool["max"]}
        counts = len(used), len(values), pool["max"] + 1 - pool["min"] - len(values)
        if counts != spec or values != expected:
            raise ValueError(f"{name} {counts}，预期 {spec}，缺 {sorted(expected-values)}，多 {sorted(values-expected)}")
    return (1 + len(selected), len(doc["romfs"]), *(len(scenes[k]) for k in ("stages", "auth3d", "backs", "aets")))


def check_mount(folder, rules, selection):
    lines = (folder / "files.map").read_bytes().splitlines(keepends=True)
    if lines != sorted(lines) or any(not line.endswith(b"\n") or b"\r" in line for line in lines):
        raise ValueError(f"{folder} 路径表的次序或换行不符")
    table = rules["sprites"]
    expected = {"/" + p for p in [table["source"], *table["copies"]]}
    empty = rules["empty"]
    if empty["without"] not in selection:
        expected.add("/" + empty["path"])
    sprites, rows = set(), []
    for number, raw in enumerate(lines, 1):
        key, relative, size = raw[:-1].decode().split("\t")
        target = folder / relative
        if key not in expected or not target.resolve().is_relative_to(folder.resolve()):
            raise ValueError(f"{folder}/files.map:{number} 引用不符 {key}")
        expected.remove(key)
        data = target.read_bytes()
        if len(data) != int(size):
            raise ValueError(f"{key} 文件大小不符")
        if key == "/" + empty["path"]:
            if data != EMPTY:
                raise ValueError(f"{key} 空表不是规定的 25 字节")
        else:
            rows.append(raw)
            sprites.add(data)
    if expected or len(sprites) != 1:
        raise ValueError(f"{folder} 精灵表不一致或缺少 {sorted(expected)}")
    return sprites.pop(), b"".join(rows)


def reference(cfg, rules):
    image = cfg.images / "aoc" / f"{rules['referenceDLC']}.img"
    _, pos, size = romfs_image.read_index(image)[rules["referencePath"]]
    with image.open("rb") as stream:
        stream.seek(pos)
        content = stream.read(size)
    if hashlib.sha256(content).hexdigest() != rules["sha256"]:
        raise ValueError("DLC 官方精灵表摘要不同")
    return sprite_rows(content, 16)


def sprite_rows(data, shift):
    def text(pos):
        return data[pos:data.index(0, pos)].decode("ascii")

    groups, start, count, offset = struct.unpack_from("<4I", data)
    index = []
    for i in range(groups):
        ident, name, file, slot = struct.unpack_from("<4I", data, start + 16 * i)
        index.append((ident, text(name), text(file), slot))
    rows = []
    for i in range(count):
        ident, name, info = struct.unpack_from("<3I", data, offset + 12 * i)
        rows.append((ident, text(name), info >> 28, (info & 0xfffffff) >> shift, info & ((1 << shift) - 1)))
    return index, rows


def compare_sprites(official, data):
    actual = sprite_rows(data, 15)
    textures = sum(1 for row in actual[1] if row[2] == 1)
    counts = len(actual[0]), len(actual[1]) - textures, textures
    if counts != SPRITES:
        raise ValueError(f"图集、精灵、纹理数量 {counts}，需要 {SPRITES}")
    for kind, expected, found in zip(("图集", "图或纹理"), official, actual, strict=True):
        for i, (a, b) in enumerate(zip(expected, found, strict=True)):
            if a != b:
                raise ValueError(f"宽表{kind}第 {i} 行预期 {a}，实际 {b}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
