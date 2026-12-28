"""从挂载表、菜单号和名称表向下核验衣装实物，不读取转换器的中间表。"""

import hashlib
import ntpath
import os
import re
import struct
import tomllib
from pathlib import Path

from pjd import scene_model as m
from pjd.scene_model import LAYER, check, farc, properties, text, words


X_FILES = 846


def rows(fields, group, key, *, menu=False):
    count = int(fields.get(group + (".data_list.length" if menu else ".length"), "0"))
    result = {}
    for i in range(count):
        prefix = f"{group}.{i}."
        row = {k[len(prefix):]: v for k, v in fields.items() if k.startswith(prefix)}
        number = int(row[key])
        check(number not in result, f"{group} 重复号 {number}")
        result[number] = row
    return result


def windows_path(path):
    name = ntpath.normpath(path)
    if name.startswith("\\\\"):
        return "\\\\?\\UNC\\" + name[2:]
    return "\\\\?\\" + name


def source_inventory(root):
    # 直接从本机的完整原目录按 R08 筛选。目录名须整段命中，不用库的 omitted 反推。
    count = total = 0
    kept = {}
    for file in root.rglob("*"):
        if not file.is_file():
            continue
        relative = file.relative_to(root)
        size = file.stat().st_size
        count += 1
        total += size
        if file.name.lower().endswith(".dll") or any(
            part.lower() in {"osage_play_data", "photo_print", "logs"} for part in relative.parts[:-1]
        ):
            continue
        with file.open("rb") as stream:
            kept[relative.as_posix()] = (size, hashlib.file_digest(stream, "sha256").hexdigest())
    return count, total, kept


def complete_x(root):
    count, total, kept = source_inventory(root)
    check((count, total) == (X_FILES, 2_770_207_682), "完整 X 的原件数或总字节数改变")
    retained = sum(size for size, _ in kept.values())
    check((len(kept), retained) == (810, 2_738_243_124), "完整 X 在 R08 后的文件数或总字节数改变")
    return kept


def check_index(index, wanted):
    check(index.keys() == wanted.keys(), "已收文件名与按 R08 选出的输入不符")
    for name, expected in wanted.items():
        row = index[name]
        if "movie" in row:
            actual = row.get("originalBytes"), row.get("originalSha256")
        else:
            actual = row.get("bytes"), row.get("sha256")
        check(actual == expected, f"已收文件长度或摘要不符 {name}")


def mapped(layer):
    result = {}
    listing = layer / "files.map"
    if listing.exists():
        for line in listing.read_text("utf8").splitlines():
            path, relative, size = line.split("\t")
            file = layer / relative
            # 挂载表的相对路径允许返回库根。先消去 ../..，再用 Windows 的长路径形式取实物。
            if os.name == "nt":
                file = Path(windows_path(os.path.abspath(file)))
            check(path.startswith("/") and path[1:] not in result, "挂载路径重复")
            check(file.stat().st_size == int(size), f"{path} 的实物长度不符")
            result[path[1:]] = file
    return result


def names(layer):
    labels = {}
    for line in (layer / "tables/names.tsv").read_text("utf8").splitlines():
        kind, ident, name = line.split("\t")
        key = (int(kind), int(ident))
        check(key[0] in (1, 2) and key not in labels and name.strip(), "名称表类别、编号或显示名有误")
        labels[key] = name
    return labels


def images(data, *, small=False, original=False):
    magic, count, _ = words(data, 0, 3)
    check(magic == 0x03505854 and count, "贴图容器头或数量不符")
    result = []
    for offset in words(data, 12, count):
        tag, n, info = words(data, offset, 3)
        levels, faces = info & 255, info >> 8 & 255
        check(tag in (0x04505854, 0x05505854) and n > 0 and levels * faces == n, "贴图级或面数不符")
        check(not small or original or levels <= 2, "预览保留了两级以上")
        pixels = []
        for i, start in enumerate(words(data, offset + 12, n)):
            pos = offset + start
            block, w, h, fmt, _, length = words(data, pos, 6)
            check(block == 0x02505854 and w and h and length and pos + 24 + length <= len(data), "贴图数据缺失")
            if small and i % levels < 2:
                pixels.append((w, h, fmt, memoryview(data)[pos + 24:pos + 24 + length]))
        result.append(pixels)
    return result


def atlas(data, *, original=False):
    _, start, count, n, table, _, offsets = words(data, 0, 7)
    textures = images(memoryview(data)[start:], small=True, original=original)
    check(count == len(textures) and n, "精灵图集的贴图数或图数不符")
    rows = []
    for i, pos in enumerate(words(data, offsets, n)):
        sheet, *rect = struct.unpack_from("<I4x8f", data, table + i * 40)
        check(sheet < count, "图集的贴图下标越界")
        rows.append((text(data, pos), sheet, rect))
    return rows, textures


def preview(data, *, original=False):
    rows, textures = atlas(data, original=original)
    return rows, [[(w, h, fmt, hashlib.sha256(raw).digest()) for w, h, fmt, raw in levels] for levels in textures]


def check_pixels(file):
    check_tiles(file, "spr_menu.bin", "ABC", 1)


def check_pair(file):
    check_tiles(file, "spr_pair.bin", "AB", 2)


def check_tiles(file, member, names, columns):
    # 两种自制图集的每格均为一个 4×4 BC3 块，逐格核对图名、归一化坐标、像素矩形和实际载荷。
    rows, textures = atlas(farc(file.read_bytes())[member])
    check([row[0] for row in rows] == list(names), "菜单图名次序不符")
    check(len(textures) * columns == len(names), "菜单图集的贴图数不符")
    for i, (name, index, rect) in enumerate(rows):
        w, h, fmt, pixels = textures[index][0]
        col = i % columns
        check((w, h, fmt, len(pixels)) == (4 * columns, 4, 9, 16 * columns), f"{name} 贴图格式或尺寸不符")
        check(rect == [col / columns, 0, (col + 1) / columns, 1, 4 * col, 0, 4, 4], f"{name} 裁切位置不符")
        check(pixels[16 * col:16 * (col + 1)] == bytes([i + 1]) * 16, f"{name} 图名和像素不对应")


def texture_ids(data):
    count, offset = words(data, 0, 2)
    ids = set()
    for i in range(count):
        ident, name = words(data, offset + 8 * i, 2)
        check(ident not in ids and text(data, name), "贴图登记重号或空名")
        ids.add(ident)
    return ids


def graphics_ids(data):
    sheets = m.graphics(data)
    groups = [s[0] for s in sheets]
    parts = [i for sheet in sheets for i in sheet[-1]]
    check(len(groups) == len(set(groups)) and len(parts) == len(set(parts)), "图组或图号重复")
    return set(groups), set(parts)


def ranges(files):
    groups, meshes = m.object_table(files["objset/end_obj_db.bin"].read_bytes())
    textures = texture_ids(files["objset/end_tex_db.bin"].read_bytes())
    db = files["2d/end_spr_db.bin"].read_bytes()
    sprites, pictures = graphics_ids(db)
    for ids, first, stop in ((groups, 4000, 10000), (textures, 90000, 200000),
                             (sprites, 0x10000, 0x18000), (pictures, 0x20000, 0x40000)):
        check(ids and min(ids) >= first and max(ids) < stop, f"衣装号段 {first}…{stop - 1} 越界或为空")
    scene_textures = set()
    if "objset/dlc_patch_obj_db.bin" in files:
        scene = m.object_table(files["objset/dlc_patch_obj_db.bin"].read_bytes(), only_sets=True)
        scene_textures = texture_ids(files["objset/dlc_patch_tex_db.bin"].read_bytes())
        check(min(scene) >= 10000 and min(scene_textures) >= 200000
              and not (set(scene) & set(groups) or scene_textures & textures),
              "衣装模型、贴图和场景号相撞")
    if "2d/dlc_patch_spr_db.bin" in files:
        sheets, parts = graphics_ids(files["2d/dlc_patch_spr_db.bin"].read_bytes())
        check(not (sheets & sprites or parts & pictures) and min(sheets) >= 0x18000 and min(parts) >= 0x40000,
              "衣装和场景的精灵号相撞")
    return groups, meshes, textures, scene_textures, {sheet[2] for sheet in m.graphics(db)}


def thumb(kind, number):
    return f"spr_sel_md{number:03}cmn" if kind == 1 else f"spr_cmnitm_thmb{number:03}"


def source_names(mods, titles):
    # 两个代表包的原号、语言及写法已经逐项核对，测试只向本机源文件取值。
    wanted = []
    for title in titles:
        directory = mods / title / "rom"
        table = tomllib.loads((directory / "lang2/mod_str_array.toml").read_text("utf-8-sig"))["cn"]
        if title == "Green Peony":
            pair = [(893, table["module"]["893"]), (1893, table["customize"]["1893"])]
        else:
            pair = [(997, table["1272"]), (1300, table["2236"])]
        pack = []
        for kind, (source, name) in enumerate(pair, 1):
            raw = (directory / "2d" / (thumb(kind, source) + ".farc")).read_bytes()
            image = next(iter(farc(raw).values()))
            pack.append((source, name, preview(image, original=True)))
        wanted.append(pack)
    return wanted


def expected_rows(wanted, selection):
    # 两个代表包各有一件衣装和一件发型。只借列表取得运行号，原号、名称和预览取自原件。
    result = {1: {}, 2: {}}
    for originals, pack in zip(wanted, selection, strict=True):
        [suit], [hair] = pack["costumes"], pack["items"]
        check(hair["bind"] == suit["id"], "列表中的发型未绑定本包衣装")
        for kind, (source, name, pixels) in enumerate(originals, 1):
            row = suit if kind == 1 else hair
            ident = row["id"]
            check(row["source"] == source and ident not in result[kind], f"原号 {source} 与发号结果不符")
            result[kind][ident] = (name, pixels, suit["cos"] if kind == 1 else suit["id"])
    return result


def menu(files, labels, assets, kind, wanted):
    group, table = ("module", "module") if kind == 1 else ("cstm_item", "customize_item")
    body = farc(files[f"end_gm_{table}_tbl.farc"].read_bytes())[f"gm_{table}_id.bin"]
    items = rows(properties(body), group, "id", menu=True)
    official = set(assets["modules" if kind == 1 else "customs"])
    low, high = (1, 1023) if kind == 1 else (0, 1535)
    taken = {i for i in official if low <= i <= high}
    check(len(taken) == (630 if kind == 1 else 846), "日版衣装或配饰数改变")
    check(high - low + 1 - len(taken) == (393 if kind == 1 else 690), "日版可用衣装或配饰号数改变")
    check(not items.keys() & official and all(low <= i <= high for i in items), "新增物品占用官方号或越界")
    check({i for k, i in labels if k == kind} == set(items), "菜单和名称表未一一对应")
    check(set(items) == set(wanted), "菜单号与原件发号不符")
    for ident, (name, _, binding) in wanted.items():
        check(labels[kind, ident] == name, f"类别 {kind} 编号 {ident} 名称错位")
        check(items[ident].get("name") == name, f"类别 {kind} 编号 {ident} 菜单名字错位")
        if kind == 1:
            check(items[ident]["cos"] == f"COS_{binding:03}", f"衣装 {ident} 的 COS 错位")
        else:
            check(int(items[ident]["bind_module"]) == binding, f"发型 {ident} 绑定了其他衣装")
    owned = properties(files[f"end_{table}_info.txt"].read_bytes())
    check(len(items) == int(owned[table + ".length"]), f"{table} 未全部拥有")
    check({int(owned[f"{table}.{i+1}"]) for i in range(len(items))} == set(items), "拥有表漏号")
    return items


def material_ids(data):
    # docs/formats/scene_models.md。材质的八个槽与模型头的贴图表分开写，须各自核对。
    _, count, _, table = words(data, 0, 4)
    refs = set()
    for obj in words(data, table, count):
        n, start = words(data, obj + 0x20, 2)
        for i in range(n):
            at = obj + start + 0x4b0 * i + 24
            refs.update(words(data, at + 0x78 * slot)[0] for slot in range(8))
    return refs - {0xffffffff}


def check_models(files, assets, parts):
    groups, meshes, textures, scene_textures, thumbs = ranges(files)
    group_ids = {values[0].upper(): ident for ident, values in groups.items()}
    check(len(groups) == len(group_ids), "衣装模型名重复")
    seen = set()
    for item, part in parts.items():
        linked = {group_ids[part[f"objset.{i}"].upper()] for i in range(int(part["objset.length"]))}
        names = {name.upper() for ident in linked for name in meshes[ident].values()}
        check(part["data.obj.0.uid"].upper() in names, f"部件 {item} 的网格不在所指模型组")
        seen.update(linked)
    check(seen == groups.keys(), "模型没有角色部件引用")

    stock = {n for lo, hi in assets["textures"] for n in range(lo, hi + 1)}
    active = set()
    for ident, (_, obj, texture, archive) in groups.items():
        members = farc(files["objset/" + archive].read_bytes())
        entries, ids = m.model(members[obj])
        check(meshes[ident], f"{archive} 未登记网格")
        for index, name in meshes[ident].items():
            check(name.upper() in {s.upper() for s in entries[index]}, f"{archive} 网格与登记不符")
        local = ids & textures
        check(local and not (ids - local - stock or ids & scene_textures), f"{archive} 贴图号未登记或指向场景")
        slots = material_ids(members[obj])
        check(not (slots & scene_textures or (slots & textures) - local), f"{archive} 材质引用其他模型或场景贴图")
        check(len(images(members[texture])) >= len(local), f"{archive} 实物贴图数量不足")
        active.update(local)
    check(active == textures, "衣装贴图号没有模型引用")
    return thumbs


def verify(layer, assets, originals, selection, *, scene=False):
    files = {k[len(LAYER):]: v for k, v in mapped(layer).items() if k.startswith(LAYER)}
    if scene:
        check({"objset/dlc_patch_obj_db.bin", "objset/dlc_patch_tex_db.bin", "2d/dlc_patch_spr_db.bin"} <= files.keys(),
              "未同时核对场景和衣装的模型、贴图与精灵表")
    wanted = expected_rows(originals, selection)
    labels = names(layer)
    modules = menu(files, labels, assets, 1, wanted[1])
    items = menu(files, labels, assets, 2, wanted[2])
    roles = farc(files["end_chritm_prop.farc"].read_bytes())
    mik = properties(roles["mikitm_tbl.txt"])
    codes, parts = rows(mik, "cos", "id"), rows(mik, "item", "no")
    known = assets["roles"]["mikitm"]
    used, fitted, references = set(), set(), {}
    for number, module in modules.items():
        code = int(module["cos"].removeprefix("COS_")) - 1
        check(module["chara"] == "MIKU" and code not in known["cos"] and code in codes, "COS 与角色部件不符")
        check(code not in fitted, "两个独立包的衣装共用 COS")
        fitted.add(code)
        row = codes[code]
        selected = {int(row[f"item.{i}"]) for i in range(int(row["item.length"]))}
        check(selected & parts.keys() and selected <= (parts.keys() | set(known["items"])), "角色部件物品不存在")
        used.update(selected & parts.keys())
        references[thumb(1, number) + ".bin"] = wanted[1][number][1]
    check(fitted == codes.keys(), "角色部件有孤立 COS")
    for number, item in items.items():
        obj = int(item["obj_id"])
        check(item["parts"] == "KAMI" and obj in parts, "发型绑定错误")
        used.add(obj)
        references[thumb(2, number) + ".bin"] = wanted[2][number][1]
    check(used == parts.keys(), "角色部件有孤立物品")
    thumbs = check_models(files, assets, parts)
    check(thumbs == references.keys(), "菜单和预览登记不一致")
    for file, expected in references.items():
        raw = farc(files["2d/" + file[:-4] + ".farc"].read_bytes())[file]
        check(preview(raw) == expected, f"预览图 {file} 与对应原件的最大两级不符")
    check(not any("osage_play_data/" in path.lower() for path in files), "OPD 进入结果")
    return len(modules), len(items), 0


def opd(folder):
    """只核目录，不解压任何 OPD 载荷。"""
    files = list((folder / "rom/osage_play_data").iterdir())
    [source] = [path for path in files if path.suffix.lower() == ".farc"]
    with source.open("rb") as stream:
        tag, size = struct.unpack(">4sI", stream.read(8))
        raw = stream.read(size)
    step = {b"FArC": 12, b"FArc": 8, b"FARC": 16}[tag]
    if tag == b"FARC":
        check(not struct.unpack_from(">I", raw)[0] & 4, "OPD 目录加密")
    offset = 24 if tag == b"FARC" else 4
    names = []
    while offset < size:
        end = raw.index(0, offset)
        names.append(raw[offset:end])
        offset = end + 1 + step
    check(offset == size and len(files) == 2 and len(names) == 416, "OPD 文件或条数改变")


def audio(layer, assets, source):
    [path] = [name for name in assets["files"] if Path(name).name == "SEGAlogo_Attack_White_Ver.4.ogg"]
    files = mapped(layer)
    check(set(files) == {LAYER + path}, "资源包替换路径不符")
    check(files[LAYER + path].read_bytes() == (source / "rom" / path).read_bytes(), "资源字节不符")


def second(layer):
    paths = mapped(layer)
    check(not any(re.search(r"pv_?0*701(?!\d)", Path(path).name, re.I) for path in paths), "官方 701 文件被替换")
    check(any(path.endswith("pv_db.txt") for path in paths), "未生成歌表")
