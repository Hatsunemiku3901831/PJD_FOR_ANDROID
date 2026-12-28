"""封面与补字验收。分为自制图、18 包封面和字表三片，不计入整包应用。"""

import argparse
import json
import struct
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from pjd import config, font_check, modkit, scene_model, scenes, song_model, songs

FIXTURES = modkit.ART | {name for name in modkit.PORTABLE.read_text("utf-8").splitlines()
                         if name.startswith("DeviceCoversTests/")}
FONTS = modkit.FONTS | {"ChineseFontTests/appendOnlyAndBlockAlignment"}
SHARDS = ("fixtures", "samples", "fonts")
LOCKED = "封面是加密的，用了占位图"
UNKNOWN = "封面图的格式不认识，用了占位图"
NOTES = {("Restore Cut Songs", pv): LOCKED for pv in (19, 27, 207)}
NOTES["For The Sky mod", 4130] = UNKNOWN


def expected(folder):
    result = {}
    for pv in song_model.read_songs(folder):
        path = folder / f"rom/2d/spr_sel_pv{pv:03d}.farc"
        with path.open("rb") as file:
            tag, _, flags = struct.unpack(">4sII", file.read(12))
        note = NOTES.get((folder.name, pv))
        if (tag == b"FARC" and bool(flags & 4)) != (note == LOCKED):
            raise ValueError(f"{folder.name} 原号 {pv} 的加密标志已变")
        if note == UNKNOWN:
            data, = scene_model.farc(path.read_bytes()).values()
            start, count = scene_model.words(data, 4, 2)
            textures = [start + offset for offset in scene_model.words(data, start + 12, count)]
            mips = [pos + scene_model.words(data, pos + 12)[0] for pos in textures]
            if [scene_model.words(data, pos + 12)[0] for pos in mips] != [11, 11]:
                raise ValueError(f"{folder.name} 原号 {pv} 的纹理格式已变")
        result[pv] = note
    return result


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
                print(f"{name} 原号 {pv}，{'加密归档' if note == LOCKED else '格式 11'}，{note}")
        total += len(rows)
    if total != 224 or notes != NOTES or 1521 not in wanted["EdenMasochistEditPack"]:
        raise ValueError(f"真包封面或退路变化，共 {total} 件，退路 {notes}")
    print("18 包明文 221 件，读出 220 件，格式 11 占位 1 件。另有加密占位 3 件。1521 整幅 LOGO 通过")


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
