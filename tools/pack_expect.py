"""K11。只读代表包、固定表与原版镜像，独立推算逐项期望。"""

import csv
import io
import json
import re
import gzip
import tomllib
import unicodedata
from collections import defaultdict
from pathlib import Path

from pjd import core_inputs, inputs, module_verify, romfs_image, scene_model as scene, song_model
from pjd.scene_model import check


def names(cfg):
    """规格中的优先次序。十四个 Eden 曲包沿用 K4 的文件夹名顺序。"""
    folders = sorted(p.name for p in cfg.mods.glob("Eden*Pack") if p.is_dir())
    if len(folders) != 14:
        raise ValueError(f"Eden 曲包应有 14 个，实际 {len(folders)}")
    return [*folders, song_model.CORE, "X Song Pack", "Restore Cut Songs", "Hyperbole Song Pack",
            "Green Peony", "Miku sings SEGA", "For The Sky mod"]


def expectations(cfg):
    folders = [cfg.mods / name for name in names(cfg)]
    fixed, held = identities(cfg)
    core_inputs.inspect_core(cfg)
    raw = {p.name: song_model.package(p) for p in folders}
    song_model.check_counts(cfg, raw)
    stock = Official(cfg)
    supplies = {p.name: scene.originals(p, stock.facts) for p in folders}
    together = {key: set.union(*(v[key] for v in supplies.values())) for key in supplies[folders[0].name]}
    result = {p.name: package(p, fixed, raw[p.name], stock, supplies[p.name], together) for p in folders}
    check_songs(result, fixed, held)
    return result


def identities(cfg):
    tables = cfg.root / "profiles" / cfg.profile.name
    with (tables / "eden144.tsv").open(encoding="utf-8-sig") as file:
        fixed = {int(v["id"].rsplit("-", 1)[1]): v for v in csv.DictReader(file, delimiter="\t")}
    with (tables / "held-songs.tsv").open(encoding="utf-8-sig") as file:
        held = {(v["pack"], int(v["pv"])) for v in csv.DictReader(file, delimiter="\t")}
    check(len(fixed) == 144 and len(held) == 38, "固定号或普通号表的行数有变")
    return fixed, held


def identity(config, folder):
    name = config.get("name") or unicodedata.normalize("NFC", folder)
    source = str(config.get("id") or f"{name}\0{config.get('author') or ''}")
    short = "-".join(re.findall("[a-z0-9]+", source.lower()))[:32] or "pack"
    return f"mods-{short}-{song_model.digest(source.encode())[:8]}"


def check_songs(rows, fixed, held):
    pins, ordinary, kept = {}, set(), []
    for folder, pack in rows.items():
        for pv, song in pack["songs"].items():
            if song["slot"] is not None:
                check(not song["reason"], f"{folder} 固定号 {pv} 未收")
                pins[pv] = dict(id=song["id"], slot=str(song["slot"]), lock=song["lock"])
            elif folder.startswith("Eden"):
                ordinary.add((folder, pv))
            if not song["reason"]:
                kept.append(pv)
    check(pins == fixed and ordinary == held, f"Eden 身份表不符，普通号差异 {ordinary ^ held}")
    check(len(kept) == 218 and len(set(kept)) == 211, "单包合计或全开去重数有变")


class Official:
    """只用 28 份原版镜像。场景取有登记和实物的主素材，替换取同名路径与登记内容。"""

    def __init__(self, cfg):
        roots = json.loads((cfg.profile / "modkit.json").read_bytes())["scenes"]
        self.paths = {}
        for row in inputs.image_rows(cfg.profile):
            img = inputs.image_path(cfg.images, row)
            for path, (directory, offset, size) in romfs_image.read_index(img).items():
                if directory or (row["name"] == "romfs" and not path.startswith(("rom/", *roots.values()))):
                    continue
                self.paths[path.partition("rom/")[2].lower()] = (img, offset, size)

        self.groups = {}
        stages, motions = set(), set()
        for prefix in ("", "mdata_"):
            groups, meshes = scene.object_table(self.read(f"objset/{prefix}obj_db.bin"))
            for group, (_, obj, tex, archive) in groups.items():
                self.groups[archive.lower()] = (obj, tex, meshes[group])
            for name, (fields, _, _) in scene.stages(self.read(prefix + "stage_data.bin")).items():
                if fields[2] in groups and "objset/" + groups[fields[2]][3].lower() in self.paths:
                    stages.add(name)
            bones, actions = scene.motion_table(self.read(f"rob/{prefix}mot_db.farc"))
            for _, group, parts in actions:
                if "rob/mot_" + group.lower() + ".farc" in self.paths:
                    motions.update(v for _, v in parts)
        self.sprites = sprite_names(self.read("2d/spr_db.bin"))
        backs = {Path(p).stem.upper() for p in self.paths if p.startswith("2d/spr_edit_")}
        self.facts = dict(stages=stages, motions=motions, backs=backs, bones=scene.official_bones(cfg.images))

    def read(self, key):
        path, offset, size = self.paths[key]
        with path.open("rb") as stream:
            stream.seek(offset)
            return stream.read(size)


def sprite_names(data):
    # 这里读窄表。去掉图集前缀后，名字才与图集内部相同。
    groups = scene.graphics(data, only_sets=True)
    n, start = scene.words(data, 8, 2)
    names = defaultdict(set)
    for i in range(n):
        _, pos, bits = scene.words(data, start + 12 * i, 3)
        if not bits & (1 << 28):
            _, group, path, *_ = groups[bits >> 16]
            names[path.lower()].add(scene.text(data, pos).removeprefix(group + "_"))
    return names


def matches_model(data, group):
    # 字节数指向整个 gzip 成员。只取第一个 gzip 流会漏掉目录长度里的尾随数据。
    obj, tex, meshes = group
    try:
        members = scene.farc(data)
    except gzip.BadGzipFile:
        return False
    if obj not in members or tex not in members:
        return False
    actual, _ = scene.model(members[obj])
    return all(name.upper() in {s.upper() for s in actual[key]} for key, name in meshes.items())


def replacement(file, key, stock):
    if key.startswith("objset/"):
        return matches_model(file.read_bytes(), stock.groups[file.name.lower()])
    if key.startswith("2d/"):
        name = file.stem.lower() + ".bin"
        sprites, _ = module_verify.atlas(scene.farc(file.read_bytes())[name], original=True)
        return name in stock.sprites and stock.sprites[name] <= {row[0] for row in sprites}
    if key.endswith(".farc"):
        return scene.farc(stock.read(key)).keys() <= scene.farc(file.read_bytes()).keys()
    if key.endswith(".ogg"):
        return song_model.vorbis(file.read_bytes())
    return True


REPLACE = re.compile(r"(?:2d/spr_(?!sel_pv|fnt_)[^/]+\.farc|(?:objset|auth_3d|sound)/[^/]+\.farc|"
                     r"sound/bgm/[^/]+\.ogg|(?:light_param|stage_param)/[^/]+\.txt|pv_param/.+\.txt|"
                     r"ibl/[^/]+\.ibl|add_param/[^/]+\.adp)")


def inventory(folder, originals, stock):
    total, resources = 0, 0
    for file in folder.rglob("*"):
        if not file.is_file():
            continue
        total += file.stat().st_size
        path = file.relative_to(folder).as_posix().lower()
        if not path.startswith("rom/"):
            continue
        key = path[4:]
        if key not in stock.paths or not REPLACE.fullmatch(key):
            continue
        if any(int(pv) in originals for pv in re.findall(r"pv_?(\d+)", key)):
            continue
        resources += replacement(file, key, stock)
    return total, resources


def wardrobe(rom):
    def menu(name, key):
        file = rom / f"mod_gm_{name}_tbl.farc"
        if not file.exists():
            return {}
        data = scene.farc(file.read_bytes())[f"gm_{name}_id.bin"]
        return module_verify.rows(scene.properties(data, sorted_keys=False), key, "id", menu=True)

    costumes = menu("module", "module")
    items = menu("customize_item", "cstm_item")
    hair = sum(item["parts"] == "KAMI" for item in items.values())
    return len(costumes), hair, len(items) - hair


def background(refs, available, movie, only):
    if refs and not (movie and only) and all(values <= available[k] for k, values in refs.items()):
        return "3d"
    return "movie" if movie else "cover"


def modes(folder, songs, solo, together):
    raw = song_model.read_songs(folder)
    rom = folder / "rom"
    extra = defaultdict(dict)
    for file in (rom / "pv_field.txt", rom / "mod_pv_field.txt"):
        if file.exists():
            for pv, fields in scene.songs(scene.properties(file.read_bytes(), sorted_keys=False)).items():
                extra[pv].update(fields)
    scripts = {p.relative_to(folder).as_posix().lower(): p for p in (rom / "script").glob("*.dsc")}
    films = {p.relative_to(folder).as_posix().lower() for p in (rom / "movie").glob("*") if p.is_file()}
    has_scene = False
    for pv, row in songs.items():
        if row["reason"]:
            continue
        fields = scene.scene_fields(raw[pv], extra[pv], row["discarded"])
        refs = scene.primary(fields)
        if refs and not any(op[0] in scene.SCENE_OPS for key, value in fields.items()
                            if key.endswith(".script_file_name") for op in song_model.commands(scripts[value.lower()].read_bytes())):
            refs = {}
        has_scene |= bool(refs)
        path = Path(fields.get("movie_file_name") or f"rom/movie/pv_{pv:03}.usm")
        movie = any(path.with_suffix(ext).as_posix().lower() in films for ext in (".mp4", ".usm"))
        only = fields.get("movie_pv_type") == "ONLY"
        row["background"] = background(refs, solo, movie, only)
        row["with_core"] = background(refs, together, movie, only)
    return has_scene


def package(folder, fixed, raw, stock, solo, together):
    config = tomllib.loads((folder / "config.toml").read_text("utf-8-sig"))
    pack = identity(config, folder.name)
    core = config.get("name") == "Eden Project - Core"
    songs = {}
    if not core:
        for key, info in raw.items():
            pv = int(key)
            pin = fixed.get(pv) if config.get("author") == "Eden Project Team" else None
            ident = pin["id"] if pin else f"{pack}-{pv}"
            songs[pv] = dict(info, id=ident, key=f"{ident}/pv-{pv}", slot=int(pin["slot"]) if pin else None,
                             lock=pin["lock"] if pin else None, background=None, with_core=None)
    rom = folder / "rom"
    costumes, hair, items = wardrobe(rom)
    total, resources = inventory(folder, songs, stock)
    has_scene = songs and modes(folder, songs, solo, together)
    tags = [("歌曲", songs), ("场景", has_scene), ("衣装", costumes or hair or items),
            ("资源", resources or (rom / "lang2/mod_str_array.toml").exists())]
    kind = "素材库" if core else "+".join(name for name, present in tags if present)
    return dict(id=pack, kind=kind, bytes=total, total=len(raw), accepted=sum(not s["reason"] for s in songs.values()),
                costumes=costumes, hair=hair, items=items, resources=resources, songs=songs)


def serialize(rows):
    output = io.StringIO()
    writer = csv.writer(output, delimiter="\t", lineterminator="\n")
    writer.writerow("文件夹 包身份 类别 字节 歌表 收歌 衣装 发型 配饰 资源 原号 歌身份 成绩键 固定号 固定摘要 "
                    "整曲修订 收下档数 原谱摘要 丢弃档和原因 拒收 单包背景 全开背景".split())
    for folder, pack in rows.items():
        head = [folder, *(pack[k] for k in ("id", "kind", "bytes", "total", "accepted", "costumes", "hair",
                                           "items", "resources"))]
        if not pack["songs"]:
            writer.writerow(head + [None] * 12)
        for pv, song in sorted(pack["songs"].items()):
            charts = ",".join(f"{k}={v}" for k, v in song["charts"].items())
            discarded = ",".join(f"{k}={v}" for k, v in song["discarded"].items())
            writer.writerow([*head, pv, song["id"], song["key"], song["slot"], song["lock"], song["revision"],
                             0 if song["reason"] else len(song["charts"]), charts, discarded, song["reason"],
                             song["background"], song["with_core"]])
    return output.getvalue()
