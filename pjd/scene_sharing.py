"""K9 乙的手算期望。M 是主包，A、B 是供给包。只从实际歌表、登记和归档判断来源。"""

import json
import re
import struct

from pjd import scene_model as m, song_model
from pjd.scene_model import check


# 每一步分别列全库次序和停用项。第三、四步故意分别停掉甲、乙。
ORDERS = (("MAB", ""), ("MBA", ""), ("MBA", "A"), ("MAB", "B"), ("MAB", "AB"))
COLLISION = (("MA", ""), ("AM", ""), ("AM", "M"), ("MA", "A"))
REUSE = (("MAB", ""), ("MBA", ""), ("MBA", "B"), ("MBA", "B"), ("MAB", ""))
BORROW = (("MA", ""), ("AM", ""), ("MA", "A"))
LIMIT = (("MA", ""), ("MA", ""), ("MA", "A"))

# 正文末段的 16 个字节分别填同一个值。0 代表日版自带，None 表示缺动作、退回封面。
MOTIONS = {
    "own": ("PV701_TURN", (None,) * 5),
    "ownSeparated": ("pV_701_TURN", (None,) * 5),
    "ownLong": ("PV7010_TURN", (None,) * 5),
    "boundary": ("PV7010_TURN", (11, 22, 22, 11, None)),
    "shared": ("SHARED_TURN", (11, 22, 22, 11, None)),
    "localFirst": ("LOCAL_TURN", (33,) * 5),
    "officialFirst": ("OFFICIAL_TURN", (0,) * 5),
    "reuse": ("REUSE_TURN", (11, 11, 11, 99, 11)),
    "borrowLimit": ("LIMIT_TURN", (None, 11, None)),
}
CASES = {*MOTIONS, "collision", "mixSource", "borrowItem"}
MODEL_MARKS = {701: 33, 702: 11}
ITEMS = {
    "mixSource": {"field.01.stage": "STGPVQ00", "field.01.auth_3d": "STGPVQ00_LIGHT",
                  "field.01.spr_set_back": "SPR_EDIT_DAY", "field.01.aet_id_front": "AET_GAM_EFF000X110_MAIN",
                  "hand_item.0": "HAND_STAR", "pv_item.0": "STGPVQ00_STAR"},
    "borrowItem": {"field.01.stage": "STG_OFFICIAL", "field.01.auth_3d": "STGPV101_LIGHT",
                   "hand_item.0": "HAND_STAR", "pv_item.0": "STGPV101_STAR"},
}
# A 与 S 都退回封面时，静态谱的指令相同。3D 输出仍是完整的 S。
STILL = song_model.digest(struct.pack("<23I", 0x14050921, 1, 0, 14, 1, 4, 0, 0, 25, 58, 1200,
                                     6, 1, 120001, 86000, 0, 220000, 500, 0, 1, 100000, 32, 0))


def steps(name):
    return {"collision": COLLISION, "reuse": REUSE, "mixSource": BORROW,
            "borrowItem": BORROW, "borrowLimit": LIMIT}.get(name, ORDERS)


def package_ids(name):
    # 自制输入固定为这三个显式 ASCII id，前缀取小写，摘要对原文取。
    inputs = {"M": name, "A": "source-a", "B": "source-b"}
    return {k: package_id(v) for k, v in inputs.items()}


def package_id(raw):
    return f"mods-{raw.lower()}-{song_model.digest(raw.encode())[:8]}"


def songs(name, i, packages):
    disabled = steps(name)[i][1]
    entries = [(701, "M", m.S_REVISION)]
    if name == "ownLong":
        entries.append((7010, "M", m.A_REVISION))
    if name == "shared":
        entries += [(711, "A", m.A_REVISION), (712, "B", m.A_REVISION)]
    if name == "mixSource":
        entries.append((711, "A", m.A_REVISION))
    if name == "collision":
        entries.append((702, "A", m.S_REVISION))
    return [dict(original=pv, id=f"{packages[owner]}-{pv}", slot=slot, revision=revision)
            for slot, (pv, owner, revision) in enumerate(entries, 983) if owner not in disabled]


def check_order(directory, name, i, ids, sequence=None):
    order, disabled = (sequence or steps(name))[i]
    plan = json.loads((directory / "order.json").read_bytes())
    check(plan["order"] == [ids[k] for k in order], f"{name} 第 {i+1} 步次序不符")
    check(sorted(plan["disabled"]) == sorted(ids[k] for k in disabled), f"{name} 第 {i+1} 步停用项不符")


def check_slots(base, paths, slots, visible):
    # 停用一个有歌的供给包后，除了名单外还要核实际基础歌表和两层谱面文件。
    check({pv for pv in base if pv >= 983} == slots, "应用后的基础歌表缺歌或残留停用的歌")
    expected = {m.SONGS + f"script/pv_{slot}_easy.dsc" for slot in slots}
    expected.update(m.LAYER + f"script/pv_{slot}_easy_3d.dsc" for slot in visible)
    check({key for key in paths if key.endswith(".dsc")} == expected, "应用后的谱面映射缺失或有停用残留")


def check_roster(directory, report, expected):
    name, i = directory.parent.name, int(directory.name)
    check(report["songs"] == expected and report["after"].keys() == {song["id"] for song in expected},
          f"{name} 第 {i+1} 步歌单、原号、运行号或修订不符")
    roster = "".join(f"{song['slot']}\t{song['id']}/pv-{song['original']}\t{song['revision']}\t0\n" for song in expected)
    check((directory / "tables/roster.tsv").read_bytes() == roster.encode(), f"{name} 应用后的成绩歌单不符")


def verify_step(directory, case, report, layer, projection):
    name, i = directory.parent.name, int(directory.name)
    ids = package_ids(name)
    check_order(directory, name, i, ids)
    expected = songs(name, i, ids)
    check_roster(directory, report, expected)
    states = [report["after"][song["id"]] for song in expected]
    for song, state in zip(expected, states):
        pv = song["original"]
        scene = check_mode(name, i, pv, state)
        check_chart(pv, song["slot"], scene, *projection[pv])
    if name == "collision":
        check(case["shown"] == "3d+3d", "两包同名舞台的期望不同")
        collision(layer, expected)
        return
    # 前九组的期望表对五步相同的画面只写一次。供给包自带的歌和 7010 已逐首单独核对。
    labels = case["shown"].split(",")
    if len(labels) == 1:
        labels *= len(steps(name))
    shown = "+".join(s["shown"] for s in states) if name == "mixSource" else states[0]["shown"]
    check(len(labels) == len(steps(name)) and labels[i] == shown, f"{name} 第 {i+1} 步与期望表不符")
    if name in ITEMS:
        borrowed_items(layer, projection[701][0], name, i)
        return
    path = motion(layer, projection[701][0], name, i)
    if name == "reuse":
        return cache_state(directory, layer, path)
    if name == "borrowLimit":
        size = borrow_limit(directory, i, "；".join(states[0]["notes"]))
        return layer[path].stat().st_size if i == 1 else size


def check_mode(name, i, pv, state):
    scene = name == "collision" or pv == 701
    if (name in MOTIONS and MOTIONS[name][1][i] is None) or (name == "mixSource" and i == 2):
        scene = False
    check(state["shown"] == ("3d" if scene else "cover"), f"{name} 第 {i+1} 步 {pv} 画面选择不符")
    notes = "；".join(state["notes"])
    if name == "borrowItem" and i == 2:
        check(all(t in notes for t in ("手持道具", "手持物", "舞台机关")), "停用后没有提示三个次要缺项")
    elif name == "mixSource" and i == 2:
        check(all(t in notes for t in ("舞台", "STGPV101", "背景图", "SPR_EDIT_DAY")), "停用后没有提示所缺主素材")
    elif name == "borrowLimit" and not i:
        check("素材" in notes and "超过 0 字节" in notes, "借用的素材超过限额未提示")
    elif not scene and pv == 701:
        request = MOTIONS[name][0]
        check("缺动作" in notes and request in notes, f"{name} 第 {i+1} 步未提示所缺动作")
        if name.startswith("own"):
            check(state["notes"] == [f"缺动作 {request}，先用别的背景。请在歌曲所在包补齐动作 {request}"],
                  f"{name} 只归本包的动作缺失时没有指明补齐位置")
    else:
        check(not notes, f"{name} 第 {i+1} 步 {pv} 有额外提示 {notes}")
    return scene


def borrow_limit(directory, i, notes):
    limits = json.loads((directory / "limits.json").read_bytes())
    check(limits == {"bytes": 220000000 if i else 0, "stages": 37, "auth3d": 256}, "借用素材的限额不符")
    if i == 0:
        size = re.search(r"素材有 (\d+) 字节，超过 0 字节", notes)
        check(size, "借用素材的超限提示没有给出实际字节数")
        return int(size[1])


def check_chart(pv, slot, scene, fields, charts):
    suffix = "_3d" if scene else ""
    check(fields["difficulty.easy.0.script_file_name"] == f"rom/script/pv_{slot}_easy{suffix}.dsc"
          and charts.keys() == {"easy.0"}, f"{pv} 谱面引用或版次不符")
    if scene:
        check(song_model.revision([("easy", 0, charts["easy.0"])]) == m.S_REVISION, f"{pv} 场景整谱不符")
    else:
        check(charts["easy.0"] == STILL, f"{pv} 静态整谱不符")


def borrowed_items(layer, fields, name, i):
    supplied = ITEMS[name]
    active = supplied
    if i == 2 and name == "borrowItem":
        active = {"field.01.stage": "STG_OFFICIAL"}
    if i == 2 and name == "mixSource":
        # 退回后基础歌表的同一个背景键指向本歌封面。见 docs/formats/texture.md。
        song_id = package_ids(name)["M"] + "-701"
        cover = "SPR_EDIT_JK_" + song_model.digest(song_id.encode())[:16].upper()
        active = {"field.01.spr_set_back": cover}
        sheets = m.graphics(layer["2d/spr_db.bin"].read_bytes(), only_sets=True)
        check(any(row[1] == cover for row in sheets), "所借背景图停用后本歌的封面没有登记")
    check({k: fields[k] for k in supplied if k in fields} == active, f"{name} 第 {i+1} 步舞台或道具引用不符")
    if i == 2:
        check(layer.keys() <= {m.DB, "script/pv_983_easy_3d.dsc", "2d/spr_db.bin"}, "停用来源后仍写入所借素材")
        return
    light, star = active["field.01.auth_3d"], active["pv_item.0"]
    category = "CATPVQ00" if name == "mixSource" else "CATPV101"
    auth = m.auth_table(layer[m.AUTH].read_bytes())
    check(list(auth.values()) == [(light, category)], f"{name} 机关登记不符")
    members = m.farc(layer[f"auth_3d/{category}.farc"].read_bytes(), plain=True)
    check(members[light + ".a3da"] == f"uid_name={star}\n".encode(), f"{name} 机关内引用错了网格")
    hand = m.properties(layer[m.HAND].read_bytes())
    check(hand["data.length"] == "1" and hand["data.0.item_str"] == "HAND_STAR" and hand["data.0.objname"] == star,
          f"{name} 手持道具登记或网格不符")
    groups, meshes = m.object_table(layer[m.OBJ].read_bytes())
    check(len(groups) == 1 and list(meshes.values()) == [{4: star}], f"{name} 网格登记不符")
    (ident, (_, obj, _, archive)), = groups.items()
    model = m.farc(layer["objset/" + archive].read_bytes())[obj]
    textures = m.texture_table(layer[m.TEX].read_bytes()).keys()
    check(len(textures) == 1, f"{name} 贴图登记数不符")
    texture, = textures
    check_mesh(model, 701, texture)
    # 机关还依赖同名前缀的舞台。borrowItem 的歌曲本身仍选官方舞台。
    stages = m.stages(layer[m.STAGE].read_bytes())
    check(stages.keys() == {light.removesuffix("_LIGHT")}, "跨包机关所需的舞台不符")
    (row, cat, uids), = stages.values()
    check(cat == category and uids == auth.keys() and (row[2], row[3], row[9]) == (ident, ident << 16 | 4, texture),
          "跨包舞台的机关、模型或贴图与登记不符")
    if name == "mixSource":
        borrowed_graphics(layer, active)


def borrowed_graphics(layer, fields):
    sheets = m.graphics(layer[m.SPR].read_bytes())
    layers = m.graphics(layer[m.AET].read_bytes(), aet=True)
    check(len(sheets) == 2 and len(layers) == 1, "跨包动画和背景的图集数不符")
    _, name, file, (sheet,), scenes = layers[0]
    effect = fields["field.01.aet_id_front"]
    check(name == effect.removesuffix("_MAIN") and list(scenes.values()) == [effect], "跨包动画登记未同步改号")
    for ident, label, path, _, images in sheets:
        members = m.farc(layer["2d/" + path.removesuffix(".bin") + ".farc"].read_bytes())
        check(members[path] == b"\x01", f"图集 {label} 的实物与供给包不同")
        if ident == sheet:
            check(m.animation_images(layer["2d/" + file].read_bytes()) == images.keys(), "跨包动画的图号不符")
        else:
            check(label == fields["field.01.spr_set_back"], "跨包动画与背景图集串用")


def motion(layer, fields, name, i):
    """先取歌曲实际引用的动作名，再按组名打开对应的归档和成员，核整段正文。"""
    request, markers = MOTIONS[name]
    marker = markers[i]
    mapped = {key for key in layer if key.startswith("rob/")}
    if not marker:
        check(not mapped, f"{name} 写出多余动作 {mapped}")
    if marker is None:
        check(not m.primary(fields)["motions"], f"{name} 退回后仍有动作引用")
        return
    action = fields.get("motion.01")
    check(action == request and m.primary(fields)["motions"] == {request}, f"{name} 动作引用不符 {action}")
    if not marker:
        return
    _, groups = m.motion_table(layer[m.MOT].read_bytes())
    check(len(groups) == 1, f"{name} 应当只登记使用的动作组")
    _, group, actions = groups[0]
    check([a for _, a in actions] == [action], f"{name} 动作登记多余或缺失")
    path = f"rob/mot_{group}.farc"
    check(mapped == {m.MOT, path}, f"{name} 动作文件缺失或多余 {mapped}")
    members = m.farc(layer[path].read_bytes(), marked=(i != 3) if name == "reuse" else None)
    check(members == {f"mot_{group}.bin": action_body(marker)}, f"{name} 第 {i+1} 步动作来源或正文不符，应为 {marker}")
    return path


def action_body(marker):
    return struct.pack("<8I", 32, 36, 40, 44, 0, 0, 0, 0) + bytes([marker]) * 16


def collision(layer, expected):
    """从补表的两个不同运行号沿舞台和模型登记，读到实物网格、贴图与材质。"""
    extra = m.songs(m.properties(layer[m.FIELD].read_bytes()))
    stages = m.stages(layer[m.STAGE].read_bytes())
    groups, meshes = m.object_table(layer[m.OBJ].read_bytes())
    names = {song["original"]: extra[song["slot"]]["field.01.stage"] for song in expected}
    check(len(stages) == len(names) and stages.keys() == set(names.values()), "舞台同名串包或停用后仍残留")
    check(len(groups) == len(names) == len({g[0] for g in groups.values()}), "模型组同名、重号或残留")
    archives, textures = set(), set()
    for pv, stage in names.items():
        row = stages[stage][0]
        ident = row[2]
        _, obj, tex, archive = groups[ident]
        check(row[3] == (ident << 16 | 4) and meshes[ident].keys() == {4}, f"{pv} 主模型与网格不对应")
        path = "objset/" + archive
        members = m.farc(layer[path].read_bytes())
        check(members[tex], f"{pv} 缺贴图实物")
        check_model(members[obj], pv, row[9])
        archives.add(path)
        textures.add(row[9])
    check(len(archives) == len(names) and archives == {k for k in layer if k.startswith("objset/") and k.endswith(".farc")},
          "模型归档串包或停用后仍残留")
    check(len(textures) == len(names) and m.texture_table(layer[m.TEX].read_bytes()).keys() == textures,
          "贴图号串包或停用后仍残留")


def check_model(model, pv, texture):
    check(model.endswith(bytes([MODEL_MARKS[pv]]) * 16), f"{pv} 模型实物来源不符")
    check_mesh(model, pv, texture)


def check_mesh(model, pv, texture):
    entries, images = m.model(model)
    check(entries.keys() == {4} and images == {texture}, f"{pv} 模型实物的网格或贴图号不符")
    table, = m.words(model, 12)
    mesh, = m.words(model, table)
    count, offset = m.words(model, mesh + 32, 2)
    check(count == 1 and m.words(model, mesh + offset + 24)[0] == texture, f"{pv} 材质引用的贴图号不符")


def cache_state(directory, layer, path):
    # 期望取自唯一使用的动作和写出的实物，再反查缓存。不能用缓存描述推断哪个动作应生效。
    cache = json.loads((directory / "cache.json").read_bytes())
    part = json.loads((directory / "part.json").read_bytes())
    rows = json.loads((directory / "rows.json").read_bytes())
    asset = "motion:REUSE_TURN"
    check(cache["signatures"].keys() == {path} and cache["assets"] == part["assets"]
          == {asset: {"files": [path], "needs": []}}, "缓存缺使用项或转了未使用项")
    body = layer[path].read_bytes()
    digest = song_model.digest(body)
    check(part["files"] == {path: {"bytes": len(body), "sha256": digest}},
          "缓存文件清单与写出的动作实物不同")
    [(ident, group, [(number, action)])] = m.motion_table(layer[m.MOT].read_bytes())[1]
    check(rows["assets"] == {asset: {"group": [ident, group], "motions": [[number, action]]}},
          "缓存登记与写出的动作登记不同")
    check(cache["signatures"][path] == digest, "缓存动作文件摘要与投影不同")
    return cache["key"], digest


def check_cache(states):
    keys, signatures = zip(*states)
    check(len(set(keys[:4])) == 4, "换序、停用及只更新登记表没有改变整库缓存键")
    check(signatures[0] == signatures[1] == signatures[2], "无关包换序或停用时重转了同一动作")
    check(signatures[3] != signatures[0], "只更新登记表后仍命中原动作缓存")
    check(states[4] == states[0], "恢复原登记后整库缓存键或动作旧件未恢复")
