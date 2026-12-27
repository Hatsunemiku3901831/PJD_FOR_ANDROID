"""核对真实镜像生成的原版底。期望数据取自另一份实现的四种安装清单。"""

import hashlib
import json
import struct
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from pjd import base, config, inputs, romfs_image

# 镜像、物理文件、舞台、三维特效、背景、二维集。缺 36 只验号池、精灵和挂载。
EXPECTED = {
    "all": (28, 22391, 995, 9879, 12, 312),
    "body": (1, 10026, 541, 4722, 0, 132),
    "no11": (27, 22150, 981, 9613, 12, 306),
    "no36": (27,),
}
SPRITES = (3926, 23864, 8075)
EMPTY = b"customize_item.length=0\r\n"


def main():
    cfg = config.load()
    versions = [r["name"] for r in inputs.image_rows(cfg.profile) if r["name"] != "romfs"]
    choices = {"all": versions, "body": [], "no11": [v for v in versions if v != "11"],
               "no36": [v for v in versions if v != "36"]}
    rules = json.loads((cfg.profile / "modkit.json").read_text("utf-8"))
    official = reference(cfg, rules["sprites"])
    tool = base.prepare(cfg)
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda label: check(cfg, tool, label, choices[label], rules, official), choices))
    if len({key for key, _, _ in results}) != len(choices):
        raise ValueError("不同的镜像组合共用了同一份底")
    if len({wide for _, wide, _ in results}) != 1 or len({rows for _, _, rows in results}) != 1:
        raise ValueError("四种安装的宽表内容或三条精灵路径记录不同")
    print("四种安装通过，原版宽表及路径表的共同部分逐字节一致")


def check(cfg, tool, label, selection, rules, official):
    with tempfile.TemporaryDirectory(dir=cfg.build) as temp:
        root, metrics = base.make(cfg, tool, selection, Path(temp) / "first")
        again, _ = base.make(cfg, tool, selection[::-1], Path(temp) / "repeat")
        result = compare_roots(label, selection, rules, official, root, again, metrics)
        if label == "body":
            check_reuse(cfg, tool, root, selection)
        return result


def check_reuse(cfg, tool, root, selection):
    path = root / "mount/files.map"
    before = path.stat().st_mtime_ns
    same, _ = base.make(cfg, tool, selection, root.parent)
    if same != root or path.stat().st_mtime_ns != before:
        raise ValueError("相同输入没有复用相同的底")
    raw = bytearray(path.read_bytes())
    raw[0] ^= 1
    path.write_bytes(raw)
    try:
        base.make(cfg, tool, selection, root.parent)
    except ValueError as error:
        if "/mount" not in str(error):
            raise
    else:
        raise ValueError("没有识别等长损坏的挂载表")


def compare_roots(label, selection, rules, official, root, again, metrics):
    if root.name != again.name:
        raise ValueError(f"{label} 调换镜像顺序后键变化")
    paths = sorted(p.relative_to(root) for p in root.rglob("*") if p.is_file())
    if paths != sorted(p.relative_to(again) for p in again.rglob("*") if p.is_file()):
        raise ValueError(f"{label} 两次生成的文件集不同")
    total = 0
    for relative in paths:
        data = (root / relative).read_bytes()
        if data != (again / relative).read_bytes():
            raise ValueError(f"{label} 两次生成的 {relative} 不同")
        if b"eden" in data.lower():
            raise ValueError(f"{label} {relative} 留有 Eden 内容")
        total += len(data)
    counts = check_counts(root, rules, selection)
    expected = EXPECTED[label]
    if counts[:len(expected)] != expected:
        raise ValueError(f"{label} 实测 {counts}，预期 {expected}")
    wide, rows = check_mount(root / "mount", rules, selection)
    compare_sprites(official, wide)
    print(f"{label} 统计 {counts}，两次相同，键 {root.name}，{len(paths)} 份共 {total} 字节，{metrics}", flush=True)
    return root.name, wide, rows


def check_counts(root, rules, selected):
    doc = json.loads((root / "base.json").read_text("utf-8"))
    files = root / "files"
    assets = json.loads((files / "assets.json").read_text("utf-8"))
    scenes = json.loads((files / "scenes.json").read_text("utf-8"))
    if doc["preset"] != "jp" or doc["artSpace"] != 8192 - SPRITES[0]:
        raise ValueError(f"{root} 父表或剩余图集数错误")
    for name, actual, spec in (("SONG", doc["occupied"], (267, 270, 729)),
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
