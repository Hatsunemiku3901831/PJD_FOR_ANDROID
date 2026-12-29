"""封面与补字验收。分为自制图、18 包封面和字表三片，不计入整包应用。"""

import argparse
import json
import struct
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from PIL import Image

from pjd import base_check, config, font_check, modkit, module_verify, romfs_image, scene_model, scenes, song_model, songs

FIXTURES = modkit.ART | {name for name in modkit.PORTABLE.read_text("utf-8").splitlines()
                         if name.startswith("DeviceCoversTests/")}
FONTS = modkit.FONTS | {"ChineseFontTests/appendOnlyAndBlockAlignment"}
SHARDS = ("fixtures", "samples", "fonts")
LOCKED = "封面是加密的，用了占位图"
NOTES = {("Restore Cut Songs", pv): LOCKED for pv in (19, 27, 207)}


def expected(folder):
    result = {}
    for pv in song_model.read_songs(folder):
        path = folder / f"rom/2d/spr_sel_pv{pv:03d}.farc"
        with path.open("rb") as file:
            tag, _, flags = struct.unpack(">4sII", file.read(12))
        note = NOTES.get((folder.name, pv))
        if (tag == b"FARC" and bool(flags & 4)) != (note == LOCKED):
            raise ValueError(f"{folder.name} 原号 {pv} 的加密标志已变")
        if (folder.name, pv) == ("For The Sky mod", 4130):
            data, = scene_model.farc(path.read_bytes()).values()
            start, count = scene_model.words(data, 4, 2)
            textures = [start + offset for offset in scene_model.words(data, start + 12, count)]
            mips = [pos + scene_model.words(data, pos + 12)[0] for pos in textures]
            if [scene_model.words(data, pos + 12)[0] for pos in mips] != [11, 11]:
                raise ValueError(f"{folder.name} 原号 {pv} 的纹理格式已变")
        result[pv] = note
    return result


def check_bc5(folder, out):
    for stem, region, role in (("spr_sel_pv4130", (1286, 2, 502, 502), "jk"),
                               ("spr_sel_pvtmb_for_the_sky_mod", (2, 2, 128, 64), "tile")):
        data, = scene_model.farc((folder / "rom/2d" / (stem + ".farc")).read_bytes()).values()
        _, images = module_verify.atlas(data)
        planes = []
        for w, h, fmt, raw in images[0]:
            if fmt != 11:
                raise ValueError(f"{stem} 需要两级 BC5")
            planes.append(Image.frombytes("RGB", (w, h), bytes(raw), "bcn", (5, "BC5")))
        full, half = planes
        x, y, w, h = region
        result = Image.frombytes("RGBA", (w, h), (out / (role + ".rgba")).read_bytes())
        for j in range(h):
            for i in range(w):
                u, v = x + i, full.height - 1 - y - j
                y0, alpha, _ = full.getpixel((u, v))
                cb, cr, _ = half.getpixel((u // 2, v // 2))
                colors = [y0 + 1.402 * (cr - 128), y0 - 0.344136 * (cb - 128) - 0.714136 * (cr - 128),
                          y0 + 1.772 * (cb - 128)]
                rgba = result.getpixel((i, j))
                if rgba[3] != alpha or any(abs(max(0, min(255, round(v))) - p) > 1 for v, p in zip(colors, rgba)):
                    raise ValueError(f"{stem} 第 {i},{j} 像素与独立的 BC5 解码不符")
    print("格式 11 的 JK、小图逐点对照通过，透明度相同，RGB 舍入差不超过 1")


def samples(cfg, runner, out, deadline):
    names = song_model.samples(cfg)[:18]
    mods = scenes.wsl_path(cfg, cfg.mods)
    # 每组只启一个读图进程，三组共用本片的时限。
    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs = []
        for i in range(3):
            target = out / str(i)
            target.mkdir()
            request = dict(mods=mods, folders=names[i::3])
            (target / "request.json").write_text(json.dumps(request), "utf-8")
            jobs.append(pool.submit(songs.test, cfg, runner, target, {"AndroidArtSamplesTests/covers"},
                                    deadline, request="PJD_ART_CASE"))
        wanted = {name: expected(cfg.mods / name) for name in names}
        for job in jobs:
            job.result()
    check_bc5(cfg.mods / "For The Sky mod", out / str(names.index("For The Sky mod") % 3))
    total, notes = 0, {}
    for i, name in enumerate(names):
        rows = json.loads((out / str(i % 3) / (name + ".json")).read_bytes())
        actual = {row["original"]: row["note"] for row in rows}
        if len(rows) != len(actual) or actual.keys() != wanted[name].keys():
            raise ValueError(f"{name} 封面原号重复或与歌表不符")
        for pv, note in actual.items():
            if note != wanted[name][pv]:
                raise ValueError(f"{name} 原号 {pv} 应为 {wanted[name][pv]!r}，实际 {note!r}")
            if note:
                notes[name, pv] = note
                print(f"{name} 原号 {pv}，加密归档，{note}")
        total += len(rows)
    if total != 224 or notes != NOTES or 1521 not in wanted["EdenMasochistEditPack"]:
        raise ValueError(f"真包封面或退路变化，共 {total} 件，退路 {notes}")
    print("18 包明文 221 件，全部读出，含格式 11 的封面和小图。另有加密占位 3 件。1521 整幅 LOGO 通过")


def wide(out, original):
    folder = out / "rom_switch/rom/2d"
    groups, rows = base_check.sprite_rows((folder / "spr_db.bin").read_bytes(), 15)
    prior, old = original
    if len(prior) != 3926 or groups[:3926] != prior or rows[:len(old)] != old or len(groups) != 3932:
        raise ValueError("合表前后官方图集、位置字或新增组数不符")
    tiles = [r[1] for r in rows[len(old):] if r[1].startswith("SPR_SEL_PVTMB_")]
    if tiles != [f"SPR_SEL_PVTMB_{slot}" for slot in range(900, 906)]:
        raise ValueError("每首应有一个按运行号登记的小图")
    for slot, (_, name, file, group) in enumerate(groups[3926:], 900):
        if (name, file, group) != (f"SPR_SEL_PV{slot}", f"spr_sel_pv{slot}.bin", 3926 + slot - 900):
            raise ValueError(f"{slot} 封面组号或文件名不符")
        raw = scene_model.farc((folder / f"spr_sel_pv{slot}.farc").read_bytes())[file]
        sprites, textures = module_verify.atlas(raw)
        refs = {row[1]: row[2:] for row in rows[len(old):] if row[3] == group}
        if (refs.get(f"SPR_SEL_PVTMB_{slot}") != (0, group, 3)
                or refs.get(f"SPRTEX_SEL_PV{slot}_MERGE_D5COMP_2") != (1, group, 2)):
            raise ValueError(f"{slot} 小图或纹理位置不符")
        key, page, rect = sprites[3]
        if key != str(slot) or page != 2 or rect[4:] != [2, 2, 128, 64]:
            raise ValueError(f"{slot} 小图矩形错位")
        (w, h, fmt, raw), = textures[page]
        if (w, h, fmt) != (132, 68, 2):
            raise ValueError(f"{slot} 小图贴图格式错误")
        red, blue = b"\xff\0\0\xff", b"\0\0\xff\xff"
        for y in range(h):
            row = bytes(8) + (red if y >= 34 else blue) * 128 + bytes(8) if 2 <= y < 66 else bytes(w * 4)
            if raw[y*w*4:(y+1)*w*4] != row:
                raise ValueError(f"{slot} 小图像素或留边错误，行 {y}")
    print("官方 3926 组及所有登记逐行相同，6 份新增图集、位置字和小图逐像素通过")


def shard(cfg, runner, root, name):
    start = time.monotonic()
    out = root / name
    out.mkdir(parents=True)
    if name == "fixtures":
        songs.test(cfg, runner, out, FIXTURES, start + 60)
    elif name == "fonts":
        missing = font_check.prepare(cfg, out)
        songs.test(cfg, runner, out, FONTS, start + 60, request="PJD_FONT_CASE")
        font_check.fixtures(out)
        if json.loads((out / "real-missing.json").read_bytes()) != missing:
            raise ValueError("18 包逐包缺字与独立读表不同")
        print("自制表复制 1080 字，附加 54 字，缺 27 字。18 包 218 首仅 MasochistEdit 缺 U+3314")
    else:
        rules = json.loads((cfg.profile / "modkit.json").read_bytes())["sprites"]
        image = cfg.images / "aoc" / f"{rules['referenceDLC']}.img"
        _, offset, size = romfs_image.read_index(image)[rules["referencePath"]]
        with image.open("rb") as source:
            source.seek(offset)
            (out / "original.bin").write_bytes(source.read(size))
        songs.test(cfg, runner, out, {"AndroidCoverTests/attached"}, start + 60, request="PJD_WIDE_CASE")
        wide(out, base_check.reference(cfg, rules))
        samples(cfg, runner, out, start + 60)
    elapsed = time.monotonic() - start
    if elapsed > 60:
        raise ValueError(f"{name} 超过 60 秒")
    print(f"{name} 通过，{elapsed:.1f} 秒，{out.relative_to(cfg.root)}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("shard", nargs="?", choices=SHARDS)
    args = parser.parse_args()
    cfg = config.load(require_inputs=args.shard != "fixtures")
    runner = songs.build_runner(cfg)
    logs = cfg.logs / "art" / str(time.time_ns())
    with ThreadPoolExecutor(max_workers=len(SHARDS)) as pool:
        jobs = [pool.submit(shard, cfg, runner, logs, name)
                for name in ([args.shard] if args.shard else SHARDS)]
        for job in jobs:
            job.result()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    main()
