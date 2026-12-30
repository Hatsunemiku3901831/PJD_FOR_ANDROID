"""从游戏可见的增量表出发，逐首检查引用，独立遍历每张登记表和每个实物。"""

import json
import re
import struct
from collections import defaultdict
from pathlib import Path

from pjd import scene_model as m, scene_retention as retention, scene_sharing as sharing, song_model, voice_model
from pjd.scene_model import (AET, AUTH, A_REVISION, B_REVISION, DB, FIELD, HAND, LAYER, MOT, OBJ,
                             SONGS, SPR, STAGE, S_REVISION, TEX, check, words)

TABLES = {MOT, OBJ, TEX, AUTH, SPR, AET, STAGE, HAND, DB, FIELD}


def unique(rows, start, title):
    check(rows and len(rows) == len(set(rows)) and min(rows) >= start, f"{title} 编号越界、重复或空表")


def motions(files, bones, physical=None):
    if MOT not in files:
        return {}, {}
    names, rows = m.motion_table(files[MOT].read_bytes())
    check(names == bones and len(names) == 255, "骨名与 255 项基准不一致")
    unique([r[0] for r in rows], 2000, "动作组")
    unique([number for _, _, actions in rows for number, _ in actions], 8000, "动作")
    labels, heads = {}, {}
    for group, name, actions in rows:
        blob = m.farc(files[f"rob/mot_{name}.farc"].read_bytes())[f"mot_{name}.bin"]
        spans = m.motion_spans(blob)
        count = len(actions)
        check(count and len(spans) >= count, f"{name} 动作正文短于登记数")
        for i, (number, action) in enumerate(actions):
            check(number == actions[0][0] + i, f"{name} 动作号不连续")
            check(all(spans[i][0] <= value < len(blob) for value in spans[i]), f"{name} 第 {i+1} 个动作越界")
            labels[action] = name
        raw = None
        if path := files.get(f"rob/mothead_{name}.bin"):
            raw = path.read_bytes()
            ident, first, last, offset = words(raw, 32, 4)
            check((ident, first, last) == (group, actions[0][0], actions[-1][0]), f"{name} 头范围")
            for (_, action), ptr in zip(actions, words(raw, 32 + offset, count)):
                if ptr not in (0, 0xffffffff):
                    check(16 <= ptr < offset, f"{name} 头指针越界")
                    heads[action] = words(raw, 32 + ptr)[0]
        if physical is not None:
            image = m.motion_image(blob, raw)
            for _, action in actions:
                physical[action] = image
    return labels, heads


def mesh(entries, index, label, archive):
    check(index in entries and any(name.upper().encode() == label.encode() for name in entries[index]),
          f"{archive} 网格 {index} 的实体与登记不符 {label}")


def objects(files):
    if OBJ not in files:
        check(TEX not in files, "孤立的贴图表")
        return {}, set()
    groups, names = m.object_table(files[OBJ].read_bytes())
    unique(list(groups), 10000, "模型组")
    check(max(groups) <= 65535, "模型组超出 16 位")
    ids = m.texture_table(files[TEX].read_bytes()).keys()
    meshes = set()
    for ident, (name, obj, texture, archive) in groups.items():
        members = m.farc(files["objset/" + archive].read_bytes())
        check(members.get(texture) and members.get(obj), f"{name} 模型或贴图成员缺失")
        entries, images = m.model(members[obj])
        for i, label in names[ident].items():
            mesh(entries, i, label, archive)
            meshes.add(label)
        check(images <= ids, f"{archive} 未登记贴图 {images - ids}")
    return names, meshes


def graphics(files):
    groups, effects = {}, set()
    if SPR in files:
        sheets = m.graphics(files[SPR].read_bytes())
        unique([r[0] for r in sheets], 0x18000, "图集")
        for ident, name, filename, _, images in sheets:
            members = m.farc(files["2d/" + str(Path(filename).with_suffix(".farc"))].read_bytes())
            check(members.get(filename), f"{name} 图集缺成员 {filename}")
            check(all(i >= 0x40000 for i in images), f"{name} 图号越界")
            groups[ident] = (name, set(images))
    if AET in files:
        rows = m.graphics(files[AET].read_bytes(), aet=True)
        unique([r[0] for r in rows], 1400, "动画")
        for _, name, filename, (sheet,), scenes in rows:
            images = m.animation_images(files["2d/" + filename].read_bytes())
            check(images <= groups[sheet][1], f"{name} 动画引用不存在的图号")
            check(all(i >= 1400 for i in scenes), f"{name} 场景号越界")
            effects.add(name)
            effects.update(scenes.values())
    return {name for name, _ in groups.values()}, effects


def known(files, facts, physical=None):
    found = {k: set(facts.get(k, [])) for k in ("stages", "motions", "aets", "backs", "auth3d", "items", "objects")}
    actions, heads = motions(files, facts["bones"], physical)
    found["motions"].update(actions)
    meshes, labels = objects(files)
    found["objects"].update(labels)
    backs, effects = graphics(files)
    found["backs"].update(backs)
    found["aets"].update(effects)
    auth = {}
    if AUTH in files:
        auth = m.auth_table(files[AUTH].read_bytes())
        unique(list(auth), 11500, "三维特效")
        by_category = defaultdict(set)
        for name, category in auth.values():
            found["auth3d"].add(name)
            by_category[category].add(name + ".a3da")
        for category, expected in by_category.items():
            members = m.farc(files[f"auth_3d/{category}.farc"].read_bytes(), plain=True)
            check(expected <= members.keys() and all(members[n] for n in expected),
                  f"{category} 登记缺成员 {expected - members.keys()}")
    if STAGE in files:
        for name, (row, category, uids) in m.stages(files[STAGE].read_bytes()).items():
            check(row[2] in meshes, f"{name} 主模型组没有实物")
            for ref in row[3:9]:
                if ref != 0xffffffff:
                    group, index = divmod(ref, 65536)
                    check(group in meshes and index in meshes[group], f"{name} 缺模型组或网格 {ref}")
            check(uids <= auth.keys(), f"{name} 机关号缺少登记 {uids - auth.keys()}")
            if category:
                check(any(cat == category for _, cat in auth.values()), f"{name} 机关类别 {category} 缺少登记")
            found["stages"].add(name)
    if HAND in files:
        data = m.properties(files[HAND].read_bytes())
        count = int(data["data.length"])
        unique([int(data[f"data.{i}.uid"]) for i in range(count)], 1000, "道具")
        for i in range(count):
            found["items"].add(data[f"data.{i}.item_str"])
        for key, label in data.items():
            if ".objname" in key and label:
                check(label in found["objects"], f"道具缺网格 {label}")
    return found, heads


def song_links(fields, found):
    refs = m.primary(fields)
    for key, value in fields.items():
        field = m.references(key)
        if re.fullmatch(r"field\.\d+\.(?:(?:ex_)?auth_3d(?:_list\.\d+)?|light)", field) or re.fullmatch(
                r"chreff\.\d+\.data\.\d+\.name|hand_a3d\.\dP\.\d+\.name", field):
            refs["auth3d"].add(value)
        elif re.fullmatch(r"field\.\d+\.aet_id_front(?:_low)?", field):
            refs["aets"].add(value.removesuffix("_MAIN"))
        elif re.fullmatch(r"edit_effect\.\d+", field):
            refs["aets"].add("AET_GAM_EFF" + value)
        elif re.fullmatch(r"hand_item\.\d+", field):
            refs["items"].add(value)
        elif re.fullmatch(r"pv_item\.\d+", field) and value != "DUMMY":
            refs["objects"].add(value)
        elif field == "disp2d.set_name":
            refs["aets"].add("AET_GAM_PV" + value)
        elif re.fullmatch(r"chrcam\.\d+\.name", field):
            refs["auth3d"].add(value)
        elif field.endswith("auth_3d_list.length"):
            stem = key.removesuffix("length")
            check(all(stem + str(i) in fields for i in range(int(value))), f"列表 {key} 有空位")
        check(not re.search(r"\.(?:play_eff_list|stop_eff_list|effect_rs_list|effect_emision_rs_list)\.", key),
              f"未清掉粒子引用 {key}")
    for kind, names in refs.items():
        check(names <= found[kind], f"歌表缺 {kind} 实物 {sorted(names - found[kind])[:5]}")


def scene_rows(fields, extra):
    duplicate = fields.keys() & extra.keys()
    check(not duplicate, f"场景补表和歌表有重复完整键 {min(duplicate, default='')}")
    slots = {key.removesuffix("script_file_name") for key in fields if key.endswith(".script_file_name")}
    merged = fields | extra
    for key in merged:
        if slot := m.SLOT.match(key):
            check(slot[0] in slots, f"场景字段属于未入选的槽 {key}")
    return merged


def declarations(directory, facts, expected=None, projection=None):
    report = json.loads((directory / "view.json").read_bytes())
    check(report["preview"] == report["after"], f"{directory.name} 预览和应用结果不一致")
    entries = {t["slot"]: t for t in report["songs"]}
    check(len(entries) == len(report["songs"]), "运行号重复")
    paths = {key: directory / value for key, value in report["files"].items()}
    for key, path in paths.items():
        check(path.is_file() and path.stat().st_size > 0, f"映射没有实物 {key}")
    if expected is not None:
        check({r["original"] for r in entries.values()} == expected.keys(), "收下的原号与本机预期不同")
    layer = {path[len(LAYER):]: value for path, value in paths.items() if path.startswith(LAYER)}
    base = m.songs(m.properties(paths[SONGS + "pv_db.txt"].read_bytes(), sorted_keys=False)) if entries else {}
    db = m.songs(m.properties(layer[DB].read_bytes())) if DB in layer else {}
    extra = m.songs(m.properties(layer[FIELD].read_bytes())) if FIELD in layer else {}
    visible = {slot for slot, row in entries.items() if report["after"][row["id"]]["shown"] == "3d"}
    check(visible == db.keys() and extra.keys() <= visible, "选择的 3D 歌与场景行或场景表不符")
    if projection is not None:
        sharing.check_slots(base, paths, entries.keys(), visible)
    if not visible:
        check(not TABLES.intersection(layer), "没有 3D 歌时写了场景登记表")
    physical = {} if expected is not None else None
    found, heads = known(layer, facts, physical)
    for slot, track in entries.items():
        pv, identity = track["original"], track["id"]
        state = report["after"][identity]
        mode, notes = state["shown"], "；".join(state["notes"])
        if expected is not None:
            target = expected[pv]
            check((mode, track["revision"]) == (target["mode"], target["revision"]),
                  f"{pv} 画面或整曲修订不符，实际 {mode}，{notes}")
            if target["missing"]:
                check("缺" in notes, f"{pv} 缺素材未提示")
        else:
            target = None
        fields = db.get(slot, base[slot])
        combined = scene_rows(fields, extra.get(slot, {})) if slot in visible else fields
        movie = fields.get("movie_file_name")
        if target and "reflect" in target:
            name = next(iter(m.primary(combined)["stages"]))
            raw = m.stages(layer[STAGE].read_bytes())[name][0]
            want = target["reflect"]
            check(raw[7] == (0xffffffff if want is None else raw[2] << 16 | want),
                  f"X {pv} 附加网格的组号或序号不对")
        if target and expected.keys() == {701, 719, 721}:
            # 701 和 719 都登记了后缀 S02_EFF_002，须分别核对各自换号后的完整名字。
            stage = extra[slot]["field.79.stage"]
            effects = {name for name, _ in m.auth_table(layer[AUTH].read_bytes()).values()}
            if pv == 701:
                check(stage + "_EFF_002" in effects, "701 的同后缀机关被误删")
            if pv == 719:
                check("舞台机关" in notes and stage + "_EFF_002" not in effects, "719 残留缺网格的机关或缺少提示")
                for group, wanted in [("auth_3d_list", [stage + "_EFF_001", stage + "_EFF_003"]),
                                      ("auth_3d_frame_list", ["0", "-1"])]:
                    stem = f"field.79.{group}."
                    saved = {k[len(stem):]: value for k, value in extra[slot].items() if k.startswith(stem)}
                    check(saved == {"0": wanted[0], "1": wanted[1], "length": "2"}, f"719 的 {group} 有错位")
            if pv == 721:
                check("特效" in notes and not any(k.startswith("disp2d.") for k in fields), "721 缺图的二维层")
        if target:
            check(bool(movie) == target["movie"], f"{pv} 歌表影片与素材不一致")
        if movie:
            check(SONGS + movie.removeprefix("rom/") in paths, f"{pv} 缺影片实物")
        check(mode != "movie" or movie, f"{pv} 选了影片却无影片路径")
        if slot in visible:
            check(int(fields["date"]) == int(base[slot].get("date", 0)) + 1, f"{pv} 日期没有加一")
            song_links(combined, found)
            if target:
                if "action" in target:
                    actions = m.primary(combined)["motions"]
                    local = [physical[name] for name in actions if name in physical]
                    check(local and all(image == target["action"] for image in local),
                          f"{pv} 没用本包原动作、头的内容错位或漏写动作头")
                for kind, require in target["refs"].items():
                    actual = m.primary(combined).get(kind, set())
                    normal = lambda s: re.sub(r"(?i)pv(?:\d{3}|q[0-9a-z]{2})(?!\d)", "PV***", s)
                    check({normal(n) for n in require} == {normal(n) for n in actual}, f"{pv} {kind} 缺少源引用")
        charts, timelines = {}, {}
        lines = voice_model.lyrics(fields)
        for key, path in fields.items():
            if not key.endswith(".script_file_name"):
                continue
            stem = key.removesuffix("script_file_name")
            track_name = key.split(".")[1] + "." + fields[stem + "edition"]
            game = path.removeprefix("rom/")
            body = (layer[game] if slot in visible else paths[SONGS + game]).read_bytes()
            ops = {row[0] for row in song_model.commands(body)}
            check(track_name not in charts, f"{pv} 版次重复 {track_name}")
            charts[track_name] = song_model.digest(body)
            if slot in visible:
                check(game.endswith("_3d.dsc"), f"{pv} 落错谱面类别")
                if target:
                    actual = voice_model.rendered(lines, voice_model.events(body))
                    timelines[track_name] = voice_model.lyric_hash(actual)
            else:
                check(not m.SCENE_OPS.intersection(ops), f"{pv} 退回后仍有场景指令")
                check((67 in ops and 68 in ops) == (mode == "movie"), f"{pv} 影片指令不符")
        check(charts, f"{pv} 没有谱面")
        if projection is not None:
            projection[pv] = combined, charts
        if slot in visible and target:
            check(charts == target["outputCharts"], f"{pv} 场景整谱和独立改号结果不同")
            check(timelines == target["lyricTimeline"], f"{pv} 场景歌词的时刻、颜色或各语言正文不同")
            check(voice_model.lyric_hash(lines) == target["lyricTable"], f"{pv} 场景歌表的完整歌词表不符")
    return report, layer, heads


FIXTURE = {
    "bones": [f"BONE_{i}" for i in range(255)],
    "stages": ["STG_OFFICIAL", "STG_SECOND"], "motions": ["OFFICIAL_TURN"], "backs": ["SPR_EDIT_SHARED"],
    "auth3d": ["LIGHT_ONE", "LIGHT_TWO"],
}


def modes(label):
    if label == "empty":
        return []
    if "*" in label:
        name, count = label.split("*")
        return [name] * int(count)
    return label.split("+")


def fixtures(root, out):
    table = m.cases(root, "SceneCases.tsv")
    cases = {k: row for k, row in table.items() if row["phase"] == "甲"}
    shared = {k: row for k, row in table.items() if row["phase"] == "乙"}
    check(len(cases) == 84 and SLOT_CASES <= cases.keys(), "甲的期望表应有原 66 组和 18 组场景表用例")
    check(shared.keys() == sharing.CASES | retention.CASES and len(table) == 100,
          "乙的期望表应有十二组跨包用例和四组旧件用例")
    # 号池边界直接把旧号段传给转换器，校验 65535 与 65536，单独按 Swift 用例名核实。
    check({p.name for p in out.iterdir() if p.is_dir()} == table.keys() - {"setRange"}, "场景包和期望表不符")
    for name, case in cases.items():
        if name == "setRange":
            continue
        root = out / name
        revisions = None
        for i, mode in enumerate(case["shown"].split(",")):
            report, layer, heads = declarations(root / str(i), FIXTURE)
            shown = [report["after"][row["id"]]["shown"] for row in report["songs"]]
            check(shown == modes(mode), f"{name} 第 {i+1} 步，实际 {shown}")
            notes = "；".join(note for detail in report["after"].values() for note in detail["notes"])
            now = [row["revision"] for row in report["songs"]]
            if name in SLOT_CASES:
                check_slot_stage(name, i, root / str(i), report, layer, notes)
            elif shown and revisions:
                check(revisions == now, f"{name} 限额改变成绩")
            revisions = now
            if name == "bareFiles":
                reasons = json.loads((root / "reasons.json").read_bytes())
                check(reasons.pop("unknown.bin") == "日版没有这些文件", "普通未知文件的提示变了")
                check(set(reasons) == {"objset/stgpv101.farc", "2d/spr_edit_day.farc", "objset/hand_star.farc"}
                      and set(reasons.values()) == {"缺登记表，暂时用不了"}, "没有表的独立包提示不准确")
                notes = "；".join(reasons.values())
            if not i and case["notes"] != "-" and name != "badPublic":
                check(all(t in notes for t in case["notes"].split(",")), f"{name} 提示不符 {notes}")
            if name.startswith("bare") or name.startswith("encrypted"):
                check("导入带它" not in notes, f"{name} 不能承诺导入能恢复")
            if name in ("both", "rewriteScene", "sceneLyrics"):
                check_fixed_scene(name, root / str(i), report, layer)
            if "3d" in shown:
                specific(name, layer, heads, i)
    print(f"自制 {len(cases)} 组，逐项核对预览、应用、引用、限额、原谱修订、退回与清空", flush=True)
    count = sum(shared_fixture(out / name, case) for name, case in shared.items())
    print(f"跨包 {len(shared)} 组 {count} 步，逐项核对次序、停用、来源、成绩歌单与缓存", flush=True)


def shared_fixture(folder, case):
    name = folder.name
    total = len(retention.ORDER) if name in retention.CASES else len(sharing.steps(name))
    check({p.name for p in folder.iterdir() if p.is_dir()} == {str(i) for i in range(total)},
          f"{name} 跨包步骤不全或多余")
    if name in retention.CASES:
        check(len(case["shown"].split(",")) == total, f"{name} 旧件步骤与期望表不符")
    states = [shared_step(folder / str(i), case) for i in range(total)]
    if name in retention.CASES:
        retention.check_series(states)
    if name == "reuse":
        sharing.check_cache(states)
    if name == "borrowLimit":
        check(states[0] == states[1], "所借素材的超限提示与归档实物字节数不符")
    return total


def shared_step(directory, case):
    name = directory.parent.name
    # 本包曲号的三组在底里也放了同名动作。即使能闭合引用，也必须按 G02 退回。
    facts = FIXTURE | {"motions": [sharing.MOTIONS[name][0]]} if name.startswith("own") else FIXTURE
    projection = {}
    report, layer, _ = declarations(directory, facts, projection=projection)
    if name in retention.CASES:
        labels = case["shown"].split(",")[int(directory.name)]
        return retention.verify_step(directory, report, layer, projection, modes(labels))
    return sharing.verify_step(directory, case, report, layer, projection)


SLOT_CASES = {
    "audioRootScene", "priorStage", "difficultyRewrite", "difficultyCover", "plainSlash", "droppedStage",
    "shiftedStage", "templateNoBase", "rewriteNoBase", "brokenLimit", "fieldRewrite", "fieldCover",
    "fieldClash", "fieldOverCover", "droppedMissing", "splitList", "rootSlots", "publicStage",
}


def check_slot_stage(name, i, directory, report, layer, notes):
    """多根切换、翻唱和场景补表的手算期望。分别从生效歌单和场景增量取值。"""
    [song] = report["songs"]
    roots = name in ("audioRootScene", "rootSlots")
    pv = 820 if roots else 101
    check(song["original"] == song["slot"] == pv, f"{name} 原曲或运行号不符")
    expected = S_REVISION
    if name == "audioRootScene":
        expected = (S_REVISION, B_REVISION, S_REVISION)[i]
    if name == "templateNoBase":
        expected = A_REVISION
    check(song["revision"] == expected, f"{name} 第 {i+1} 步原谱修订不同")
    title = "甲"
    if name in ("difficultyCover", "difficultyRewrite", "rewriteNoBase", "fieldCover", "fieldOverCover"):
        title = "乙"
    if roots or name == "priorStage":
        title = ("甲", "乙", "甲")[i]
    if name == "fieldRewrite":
        title = ("乙", "甲", "甲")[i]
    path = directory / report["files"][SONGS + "pv_db.txt"]
    base = m.songs(m.properties(path.read_bytes(), sorted_keys=False))[pv]
    check(base["song_name"] == title, f"{name} 第 {i+1} 步生效歌名不对")
    if name == "brokenLimit":
        check("影片" in notes and ("仍播放 3D" in notes) == (i == 1) and ("超过 0 个" in notes) == (i == 0),
              "限额变化后舞台影片提示与实际选择不同")
    if name == "publicStage" and i == 2:
        check("舞台" in notes and "STG_SHARED" in notes, "停用公共包没有说明缺少哪个舞台")
    if DB not in layer:
        return
    db = m.songs(m.properties(layer[DB].read_bytes()))[pv]
    check(db["song_name"] == title, f"{name} 场景歌名与基础歌表不符")
    extra = m.songs(m.properties(layer[FIELD].read_bytes())).get(pv, {}) if FIELD in layer else {}
    all_fields = db | extra
    first, level = "field.01.stage", "difficulty.easy.0.field.01.stage"
    stages = {first: "STG_OFFICIAL"}
    if name in ("difficultyRewrite", "shiftedStage", "rootSlots"):
        stages = {level: "STG_SECOND" if name == "rootSlots" and i == 1 else "STG_OFFICIAL"}
    if name == "fieldRewrite":
        stages["field.02.stage"] = "STG_SECOND"
    if name == "fieldOverCover":
        stages[level] = "STG_SECOND"
    if name == "publicStage":
        stages = {first: "STG_SHARED"}
        check("STG_SHARED" in m.stages(layer[STAGE].read_bytes()), "公共舞台没有登记")
    check({k: v for k, v in all_fields.items() if k.endswith(".stage")} == stages, f"{name} 舞台或槽号不对")
    if name in ("fieldClash", "fieldOverCover", "droppedStage", "droppedMissing"):
        check("STG_MISSING" not in notes and "缺舞台" not in notes and "超过" not in notes,
              f"{name} 已排除的舞台仍影响提示和限额")
    if name in ("plainSlash", "fieldClash", "fieldOverCover", "fieldRewrite"):
        check(extra.get(first) == "STG_OFFICIAL", f"{name} 未保留原包补表的舞台")
    if name in ("shiftedStage", "rootSlots"):
        check(extra.get(level) == stages[level], f"{name} 补表没有压紧到对应槽")
    if name == "fieldClash":
        check(db.get("use_osage_play_data") == "false" and {"stage_param/bits.col", "wind_demo.txt"} <= layer.keys(),
              "补表中的编辑标记、碰撞或风文件没有生效")
    if name == "splitList":
        for kind, pair in (("auth_3d_list", ("LIGHT_ONE", "LIGHT_TWO")), ("auth_3d_frame_list", ("3", "8"))):
            prefix = f"field.01.{kind}."
            actual = {k[len(prefix):]: v for k, v in all_fields.items() if k.startswith(prefix)}
            check(actual == {"0": pair[0], "1": pair[1], "length": "2"}, f"跨表的 {kind} 有错位")


def check_fixed_scene(name, folder, report, layer):
    """两档手算编号与全量四语种键值，不调用发号器。"""
    [song] = report["songs"]
    check((song["original"], song["slot"]) == (101, 101), f"{name} 曲号不同")
    revision = S_REVISION
    if name == "sceneLyrics":
        revision = "f9d965a867b80cf75c994e2dc020fcc4197da0b2de41be7279c2d98ab2bd5efc"
    check(song["revision"] == revision, f"{name} 原谱修订不同")
    if name == "rewriteScene":
        path = folder / report["files"][SONGS + "pv_db.txt"]
        fields = m.songs(m.properties(path.read_bytes(), sorted_keys=False))[101]
        check(fields["song_name"] == "乙" and "movie_file_name" not in fields and not m.primary(fields)["stages"],
              "翻唱歌表未生效，或仍在用原歌的舞台")
        return
    db = m.songs(m.properties(layer[DB].read_bytes()))[101]
    expected = {}
    charts = [("easy", [])]
    if name == "sceneLyrics":
        charts = [("easy", [1, 0, 0, 2, 2, 3]), ("hard", [2, 3, 2, 0, 1, 0])]
        for j, group in enumerate([("甲", "A", "甲", "a"), ("乙", "B", "乙", "b"), ("甲乙", "AB", "甲乙", "ab")], 1):
            for lang, value in zip(("lyric", "lyric_en", "lyric_cn", "lyric_ro"), group):
                expected[f"{lang}.{j:03}"] = value
    check({k: v for k, v in db.items() if k.startswith("lyric")} == expected, f"{name} 场景歌词表不同")
    for k, (level, numbers) in enumerate(charts):
        words = [0x14050921, 1, 0, 25, 67, 1, 68, 1, 7, 0, 0, 0, 0, 58, 1200, 6, 1, 120001, 86000, 0, 220000, 500, 0]
        for j, n in enumerate(numbers):
            words.extend([1, 100 * (j + 1) + 50 * k, 24, n, 0xff123400 + 0x100 * k + j])
        words.extend([1, 100000, 32, 0])
        game = f"script/pv_101_{level}_3d.dsc"
        check(db[f"difficulty.{level}.0.script_file_name"] == "rom/" + game, f"{name} {level} 引用了别的谱")
        check(layer[game].read_bytes() == struct.pack(f"<{len(words)}I", *words), f"{name} {level} 场景整谱不同")


def specific(name, layer, heads, i):
    fields = m.properties(layer[FIELD].read_bytes()) if FIELD in layer else {}
    db = m.properties(layer[DB].read_bytes())
    if name == "handMesh":
        table = m.properties(layer[HAND].read_bytes())
        check(table["data.length"] == "1" and table["data.0.item_str"] == "HAND_STAR", "缺网格的手持物未排除")
        check(list(db.values()).count("HAND_STAR") == 2 and "HAND_HOLE" not in db.values(), "歌表手持物残留或误删")
    if name in ("plain", "precedence"):
        one = "STG_SECOND" if name == "precedence" else "STG_OFFICIAL"
        check(fields == {"pv_101.field.01.stage": one, "pv_101.field.02.stage": "STG_OFFICIAL"}, f"{name} 多根归属")
    if name == "machine":
        check(fields.get("pv_101.field.01.auth_3d_list.0") == "LIGHT_ONE" and
              fields.get("pv_101.field.01.auth_3d_frame_list.0") == "9" and
              fields.get("pv_101.field.01.auth_3d_list.length") == fields.get("pv_101.field.01.auth_3d_frame_list.length") == "1",
              "机关列表与帧未一起压紧")
    if name in ("emptyReflect", "missingReflect", "validReflect"):
        for stage, (row, _, _) in m.stages(layer[STAGE].read_bytes()).items():
            valid = name == "validReflect" or stage.endswith("_ALT")
            check(row[3] == (row[2] << 16 | 4) and row[7] == (row[3] if valid else 0xffffffff), "舞台引用误改")
    if name == "brokenMesh":
        sets, meshes = m.object_table(layer[OBJ].read_bytes())
        check(meshes[10000] == {0: "STGPVQ00_FLOOR"}, "错误网格仍在登记中")
        archive = m.farc(layer["objset/" + sets[10000][3]].read_bytes())
        model = m.model(archive[sets[10000][1]])[0]
        check(3890844995 in model and 4 not in model, "擅自重写 32 位原号")
        check({name for name, _ in m.auth_table(layer[AUTH].read_bytes()).values()} == {"KEEP_A", "KEEP_B"},
              "移除不可用机关时错误删除了其他机关")
        names = ["KEEP_A", "KEEP_B"]
        for stem, expected in [("auth_3d_list", names), ("auth_3d_frame_list", ["3", "8"])]:
            root = f"pv_101.field.01.{stem}."
            check([fields.get(root + i) for i in ("0", "1", "length")] == expected + ["2"], "机关帧压紧后错位")
        members = m.farc(layer["auth_3d/CATPVQ00.farc"].read_bytes(), plain=True)
        check(members["INVALID.a3da"] == b"uid_name=STGPV101_STAR\n", "未登记的归档成员被修改")
        check(db["pv_101.motion.01"] == "PVQ00_TURN", "未保留动作")
    if name == "brokenLayer":
        check(not any(k.startswith("pv_101.disp2d.") for k in db) and AET not in layer, "无效的二维层残留")
    if name == "complete":
        check(TABLES <= layer.keys(), "完整场景没写齐增量表")
    if name == "official":
        check(not (TABLES - {DB, FIELD}).intersection(layer), "日版实物重复登记")
    if name == "levels":
        check(db.get("pv_101.difficulty.easy.0.field.01.stage") == "STG_OFFICIAL" and
              db.get("pv_101.difficulty.hard.0.field.01.stage") == "STG_SECOND", "两个难度没有保留各自的场景段")
    if name == "both" or name == "stages" and i:
        check(db.get("pv_101.movie_file_name") == "rom/movie/pv_101.mp4", "三维舞台影片未保留")
    if name == "fourDigits":
        check(fields.get("pv_1101.field.01.stage") == "STGPVQ00" and fields.get("pv_1101.field.02.stage") == "STGPV1010",
              "三位代号或四位边界")
        check(db.get("pv_1101.chrcam.0.name") == "CAMPV1101_VIEW" and
              {"auth_3d/CAMPV1101.farc", "objset/itmpv1101.farc", "add_param/pv_1101.adp",
               "pv_param/pv1101/dof.txt"} <= layer.keys(), "镜头、手持物或参数未保留四位原号")
    if name in {"shortHead", "shortWhole", "shortBody", "shortWholeBody", "shortOne"}:
        check(heads == {"A": 100}, f"{name} 尾部裁剪有误 {heads}")
    if name in {"holes", "rebase", "rebaseSingle", "moreHeads"}:
        check(heads == {"A": 100, "B": 102 if name == "holes" else 101}, f"{name} 头错位 {heads}")
    if name == "noHead":
        check(not any(p.startswith("rob/mothead_") for p in layer), "没有动作头时写了头")
