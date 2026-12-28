"""K9 跨次应用的自制期望。从输出表跟到归档和实际缓存，先定好号段与来源。"""

import json
import struct

from pjd import scene_model as m, scene_sharing as sharing, song_model
from pjd.scene_model import check


# 701、702 的原组分别为 GROUP701 或 PV701、GROUP702 或 PV702。703、704 向 P 借拆段。
GROUPS = {
    "retainMixed": ("PVM2000", "PVQ00"),
    "retainSplit": ("PVM2000", "PVM2001"),
    "retainWhole": ("PVQ00", "PVQ01"),
    # bbb 的 101 舞台先领 Q00，702 动作领 Q01。
    "retainFull": ("PVM2000", "PVQ01"),
}
CASES = set(GROUPS)
ORDER = (
    ("ABCP", ""), ("BPCA", ""), ("BPCA", "C"), ("BPCA", "CA"), ("ABCP", ""),
    ("ABCPD", ""), ("ABCPD", "P"), ("ABCPD", "P"), ("ABCPD", ""),
)
IDS = {letter: sharing.package_id(raw) for letter, raw in
       {"A": "aaa", "B": "bbb", "C": "ccc", "P": "pool", "D": "ddd"}.items()}
SOURCES = {701: "A", 702: "B", 703: "P", 704: "P"}
MARKS = {701: 33, 702: 44, 703: 11, 704: 22}


def songs(i):
    order, off = ORDER[i]
    return [dict(original=pv, id=f"{IDS[owner]}-{pv}", slot=983 + (pv - 701), revision=m.S_REVISION)
            for pv, owner in enumerate("ABBD", 701) if owner in order and owner not in off]


def motion_row(name, pv):
    index = pv - 701
    group = (*GROUPS[name], "PVM2002", "PVM2003")[index]
    action = ("ACTION_A", "ACTION_B", "POOL_ONE", "POOL_TWO")[index]
    if group.startswith("PVQ"):
        action = group + "_TURN"
    return 2000 + index, group, [(8000 + index, action)]


def verify_step(directory, report, layer, projection, modes):
    name, i = directory.parent.name, int(directory.name)
    sharing.check_order(directory, name, i, IDS, ORDER)
    if i == 6:
        check_idle(json.loads((directory / "idle.json").read_bytes()))
    lamp = layer.get("light_param/B.txt")
    expected_light = b"changed" if i >= 7 else b"light_param/B.txt"
    if "C" in ORDER[i][1]:
        check(lamp is None, "已停用的灯光包仍有文件")
    else:
        check(lamp and lamp.read_bytes() == expected_light, "灯光包更新未生效")
    expected = songs(i)
    sharing.check_roster(directory, report, expected)
    states = report["after"]
    check([states[song["id"]]["shown"] for song in expected] == modes, f"{name} 第 {i+1} 步画面与期望表不同")
    wanted = {}
    for song in expected:
        pv = song["original"]
        state = states[song["id"]]
        visible = SOURCES[pv] not in ORDER[i][1]
        ident, group, [(number, action)] = motion_row(name, pv)
        notes = [] if visible else [f"缺动作 {action}，先用别的背景。导入带它的素材包就会变成 3D"]
        check(state == {"shown": "3d" if visible else "cover", "notes": notes}, f"{name} 第 {i+1} 步 {pv} 画面或缺项不符")
        fields, charts = projection[pv]
        sharing.check_chart(pv, song["slot"], visible, fields, charts)
        check(m.primary(fields)["motions"] == ({action} if visible else set()), f"{pv} 动作引用不符")
        if visible:
            check(fields["motion.01"] == action, f"{pv} 动作名称或所在行不符")
            wanted[pv] = (ident, group, number, action)
    paths = actions(layer, wanted, i)
    if name == "retainFull":
        full_scene(layer, projection, paths)
    return cache_state(directory, layer, paths)


def check_idle(view):
    check(view["state"] == "ready" and view["messages"] == [] and view["result"]
          and view["result"] == view["priorResult"] and view["removed"],
          "空闲开库后结果、状态、提示或旧整库清理不符")


def actions(layer, wanted, i):
    _, rows = m.motion_table(layer[m.MOT].read_bytes())
    check(len(rows) == len(wanted), "动作登记多余或缺失")
    paths = {}
    for pv, (ident, group, number, action) in wanted.items():
        check((ident, group, [(number, action)]) in rows, f"{pv} 动作组号、组名、动作号或名称不符")
        path = f"rob/mot_{group}.farc"
        paths[pv] = {path}
        # 关 P 后空闲开库，重开的 P 不承诺沿用旧件。其他仍用的动作保留全部标记。
        marked = True
        if pv == 704:
            marked = False
        if pv == 703 and i == 8:
            marked = None
        members = m.farc(layer[path].read_bytes(), marked=marked)
        check(members == {f"mot_{group}.bin": sharing.action_body(MARKS[pv])}, f"{pv} 动作正文或来源不符")
        if group.startswith("PVQ"):
            head = f"rob/mothead_{group}.bin"
            check_head(layer[head].read_bytes(), ident, number)
            paths[pv].add(head)
    check({p for p in layer if p.startswith("rob/")} == {m.MOT}.union(*paths.values()), "动作文件或动作头多余")
    return paths


def check_head(body, group, first):
    # 头里仅一行动作，头块位于基址 +32，指针表位于基址 +64。
    expected = bytearray(100)
    struct.pack_into("<2I", expected, 0, 1, 32)
    expected[28] = 0x5a
    struct.pack_into("<4I", expected, 32, group, first, first, 64)
    struct.pack_into("<I", expected, 64, 100)
    struct.pack_into("<I", expected, 96, 32)
    check(body == expected, f"{group} 动作头标记、组号、首尾号或正文不符")


def full_scene(layer, projection, paths):
    """701 的场景在原歌表，702 取补表。两首歌各有一组模型、机关和手持物。"""
    db = m.songs(m.properties(layer[m.DB].read_bytes()))
    extra = m.songs(m.properties(layer[m.FIELD].read_bytes()))
    check(extra.keys() == {984}, "完整场景补表不只含 702")
    stages = m.stages(layer[m.STAGE].read_bytes())
    groups, meshes = m.object_table(layer[m.OBJ].read_bytes())
    auth = m.auth_table(layer[m.AUTH].read_bytes())
    textures = m.texture_table(layer[m.TEX].read_bytes())
    hand = m.properties(layer[m.HAND].read_bytes())
    items = {int(hand[f"data.{i}.uid"]): (hand[f"data.{i}.item_str"], hand[f"data.{i}.objname"])
             for i in range(int(hand["data.length"]))}
    active = {701, 702}.intersection(paths)
    check(len(active) == len(stages) == len(groups) == len(textures) == len(auth) == len(items),
          "关停后的舞台、模型、贴图、机关或手持道具登记数不符")
    for pv in sorted(active):
        first = pv == 701
        slot = 983 if first else 984
        stage = "STG_A" if first else "STGPVQ00"
        category = "ENGINE_A" if first else "CATPVQ00"
        effect = "MACHINE_A" if first else "STGPVQ00_LIGHT"
        item = "HAND_A" if first else "HAND_STAR"
        scene = "AET_GAM_EFF082_MAIN" if first else "AET_GAM_EFF000X110_MAIN"
        expected = {"field.01.stage": stage, "field.01.auth_3d": effect, "field.01.aet_id_front": scene,
                    "hand_item.0": item, "motion.01": motion_row("retainFull", pv)[2][0][1]}
        if not first:
            expected["field.01.spr_set_back"] = "SPR_EDIT_DAY"
        fields = db[slot] if first else extra[slot]
        check(expected.items() <= fields.items() and expected.items() <= projection[pv][0].items(),
              f"{pv} 场景表的名字或所属表不符")
        uid = 11500 if first else 11501
        check(auth[uid] == (effect, category), f"{pv} 机关号、名称或类别不符")
        path = f"auth_3d/{category}.farc"
        members = m.farc(layer[path].read_bytes(), plain=True)
        check(members == {effect + ".a3da": f"uid_name={stage}_STAR\t".encode()}, f"{pv} 机关标记或网格不符")
        paths[pv].add(path)
        check(items[1000 if first else 1001] == (item, stage + "_STAR"), f"{pv} 手持物号、名称或网格不符")
        row, cat, uids = stages[stage]
        check((cat, uids) == (("", set()) if first else (category, {uid})), f"{pv} 舞台的机关类别或引用不符")
        ident, texture = (10000, 200000) if first else (10001, 200001)
        check((row[2], row[3], row[9]) == (ident, ident << 16 | 4, texture) and texture in textures,
              f"{pv} 模型组、网格号或贴图号不符")
        check(textures[texture] == ("TEX_PV101" if first else "TEX_PVQ00"), f"{pv} 贴图名称不符")
        label, obj, tex, file = groups[ident]
        stem = stage.lower()
        check((label, obj, tex, file) == (stage, stem + "_obj.bin", stem + "_tex.bin", stem + ".farc")
              and meshes[ident] == {4: stage + "_STAR"}, f"{pv} 模型或网格登记名不符")
        path = "objset/" + file
        parts = m.farc(layer[path].read_bytes(), marked=True)
        check(parts.keys() == {obj, tex} and parts[tex], f"{pv} 模型或贴图成员不符")
        sharing.check_mesh(parts[obj], pv, texture)
        paths[pv].add(path)
    graphics(layer, active, paths)


def graphics(layer, active, paths):
    sheets = m.graphics(layer[m.SPR].read_bytes())
    effects = m.graphics(layer[m.AET].read_bytes(), aet=True)
    check(len(effects) == len(active) and len(sheets) == len(active) + 1, "完整场景图集或动画数不符")
    for pv in active:
        i = pv - 701
        suffix = "082" if not i else "000X110"
        name = "AET_GAM_EFF" + suffix
        file = "aet_gam_eff082.bin" if not i else "aet_gam_eff110.bin"
        check((1400 + i, name, file, [0x18000 + i], {1400 + i: name + "_MAIN"}) in effects,
              f"{pv} 动画、场景或精灵图集的号和名称不符")
        # 第一份只有 16 字节的空动画。第二份有一个场景，里面引用自己的图。
        raw = bytearray(96 if i else 16)
        raw[12] = 0x5a
        if i:
            for offset, value in ((0, 8), (48, 1), (52, 64), (76, 1), (80, 88), (92, 0x40001)):
                struct.pack_into("<I", raw, offset, value)
        path = "2d/" + file
        check(layer[path].read_bytes() == raw, f"{pv} 动画标记、图号或正文不符")
        paths[pv].add(path)
        check_sheet(layer, sheets, paths[pv], i, "SPR_GAM_EFF" + suffix, 1 if i else 9)
    check_sheet(layer, sheets, paths[702], 2, "SPR_EDIT_DAY", 1)


def check_sheet(layer, sheets, paths, i, label, marker):
    # 110 的集名增加 000X，图名与文件名仍取源词。
    original = label.replace("000X", "")
    member = original.lower() + ".bin"
    check((0x18000 + i, label, member, [], {0x40000 + i: original + "_IMAGE"}) in sheets,
          f"{label} 图集号、图号或登记名不符")
    path = "2d/" + original.lower() + ".farc"
    check(m.farc(layer[path].read_bytes(), marked=True) == {member: bytes([marker])}, f"{label} 图集实物不符")
    paths.add(path)


def cache_state(directory, layer, paths):
    key = json.loads((directory / "cache.json").read_bytes())["key"]
    expected, signatures = {}, {}
    for pv, files in paths.items():
        expected.setdefault(IDS[SOURCES[pv]], set()).update(files)
        signatures[pv] = {path: song_model.digest(layer[path].read_bytes()) for path in files}
    check(materials(layer) == set().union(*paths.values()), "投影有未使用的场景素材")
    cache = directory / "cache"
    check(expected.keys() <= {p.name for p in cache.iterdir()}, "按来源查找时缺少缓存目录")
    for folder in cache.iterdir():
        part = json.loads((folder / "part.json").read_bytes())
        rows = json.loads((folder / "rows.json").read_bytes())
        files = {p.relative_to(folder / "files").as_posix(): p for p in (folder / "files").rglob("*") if p.is_file()}
        check(materials(files) == expected.get(folder.name, set()), f"{folder.name} 缓存实物的来源或数量不符")
        check(part["files"].keys() == files.keys(), "缓存文件清单与实物不符")
        check(part["assets"].keys() == rows["assets"].keys(), "缓存素材登记不符")
        for path in materials(files):
            body = files[path].read_bytes()
            check(layer[path].read_bytes() == body, f"{path} 缓存实物和投影不同")
            check(part["files"][path] == {"bytes": len(body), "sha256": song_model.digest(body)},
                  f"{path} 缓存实物与摘要不符")
    return key, signatures


def materials(paths):
    # 歌表、场景谱、舞台和手持物行、灯光参数都不在转制件中。
    return {p for p in paths if p != m.MOT and (p.endswith(".farc") or p.startswith(("rob/mothead_", "2d/aet_")))}


def check_series(states):
    keys, files = zip(*states)
    check(keys[4] == keys[0] and len(set(keys)) == 8, "整库未按预期区分开关、换序、更新和恢复")
    for i, actual in enumerate(files):
        for pv in (701, 702, 703):
            if (pv == 701 and i == 3) or (pv == 703 and i >= 6):
                continue
            check(actual[pv] == files[0][pv], f"第 {i+1} 步 {pv} 旧件名称或文件字节变了")
