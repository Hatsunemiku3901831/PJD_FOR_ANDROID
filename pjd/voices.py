"""K14。翻唱和音轨一片，歌词逐档复算一片。各自包括自制判据和本机样本。"""

import argparse
import csv
import json
import os
import subprocess
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from pjd import config, modkit, song_model, songs, voice_model
from pjd.toolchain import wsl_command


def check_cases(cfg):
    with (cfg.root / "tests/VoiceCases.tsv").open(encoding="utf-8") as file:
        rows = list(csv.DictReader(file, delimiter="\t"))
    expected = {case.split("/")[1] for group in modkit.VOICES.values() for case in group}
    if len(rows) != len(expected) or {row["case"] for row in rows} != expected or any(not all(r.values()) for r in rows):
        raise ValueError("VoiceCases.tsv 与自制判据不符")
    wanted = {f"L{i:02}" for i in range(1, 10)} | {f"S{i:02}" for i in (9, 10, 11, 12, 14, 15, 16, 17, 18)} | {"E02"}
    if missing := wanted - {rule for row in rows for rule in row["rules"].split(",")}:
        raise ValueError(f"缺少判据 {sorted(missing)}")


def request(cfg, runner, out, deadline, case, **data):
    out.mkdir()
    (out / "request.json").write_text(json.dumps(data), encoding="utf-8")
    songs.test(cfg, runner, out, {"AndroidVoiceSamplesTests/" + case}, deadline, request="PJD_VOICE_CASE")


def cover(cfg, runner, out, deadline, mods):
    # 本地对照件只新写配置。原件一律只读，除谱面外沿用同盘硬链接。音轨取另一份已提供的原件。
    name = "For The Sky mod"
    root = cfg.mods / name
    dest = cfg.root / "private/lab/K14" / out.parent.name / "cover"
    dest.mkdir(parents=True)
    (dest / "config.toml").write_text('id="k14_test"\nname="翻唱试验"\ninclude=["."]\n', encoding="utf-8")
    for file in root.rglob("*"):
        path = file.relative_to(root)
        if not file.is_file() or path.parts[0] != "rom" or path.parts[1] == "script":
            continue
        source = cfg.mods / "Hyperbole Song Pack" / "rom/sound/song/pv_133.ogg" if file.suffix.lower() == ".ogg" else file
        target = dest / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.hardlink_to(source)
    if (dest / "rom/script").exists() or os.path.samefile(root / "rom/sound/song/pv_4130.ogg",
                                                          dest / "rom/sound/song/pv_4130.ogg"):
        raise ValueError("4130 翻唱没有去谱或仍在用原声")
    request(cfg, runner, out / "cover", deadline, "realCover", source=mods + "/" + name,
            cover=dest.relative_to(cfg.root).as_posix())


def timelines(cfg, runner, out, deadline, mods):
    names = song_model.samples(cfg)[:18]
    stock = voice_model.official(cfg)
    counts, missing, revisions, totals = {}, set(), {}, Counter()
    # X 单包的音轨约 850 MB，避开与 Eden 的大批次叠到同一组。
    groups = [names[:4], names[4:9], names[9:14], names[14:]]
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs = [pool.submit(request, cfg, runner, out / str(i), deadline, "timelines", mods=mods, stock=stock,
                            folders=group) for i, group in enumerate(groups)]
        for i, job in enumerate(jobs):
            job.result()
            for name in groups[i]:
                target = out / str(i) / name
                rows = json.loads((target / "songs.json").read_bytes())
                counts[name], absent, revisions[name] = voice_model.check_package(cfg.mods / name, target, rows, stock)
                totals.update(counts[name])
                missing.update(absent)
    if missing != voice_model.MISSING or (totals["songs"], totals["charts"], totals["alternates"], totals["lost"]) != (
            218, 571, 139, 5):
        raise ValueError(f"代表包曲目、档位或另唱不符 {totals} {missing}")
    report = dict(counts=counts, totals=dict(totals), missing=sorted(missing), revisions=revisions)
    (out / "results.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    for name in names:
        row = counts[name]
        blank = row["missing"] + row["invalid"] + row["excess"]
        print(f"{name} 收 {row['songs']} 首，{row['charts']} 档，留空 {blank} 句，"
              f"少 {row['lost']} 条另唱，{row['borrowed']} 首借用音频", flush=True)
    print(f"逐句核对 {totals['events']} 次歌词显示，218 首的原谱修订一致", flush=True)


def shard(cfg, runner, root, name, mods):
    start = time.monotonic()
    out = root / name
    fixtures = out / "fixtures"
    fixtures.mkdir(parents=True)
    job = cover if name == "media" else timelines
    with ThreadPoolExecutor(max_workers=2) as pool:
        samples = pool.submit(job, cfg, runner, out, start + 60, mods)
        songs.test(cfg, runner, fixtures, modkit.VOICES[name], start + 60)
        samples.result()
    elapsed = time.monotonic() - start
    if elapsed > 60:
        raise ValueError(f"{name} 超过 60 秒")
    print(f"{name} 通过，{elapsed:.1f} 秒，{out.relative_to(cfg.root)}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("shard", nargs="?", choices=modkit.VOICES)
    args = parser.parse_args()
    cfg = config.load()
    check_cases(cfg)
    runner = songs.build_runner(cfg)
    folder = cfg.logs / "voices" / str(time.time_ns())
    mods = subprocess.check_output(wsl_command(cfg.tools, "wslpath", "-a", cfg.mods.as_posix()),
                                   timeout=8, encoding="utf-8").strip()
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [pool.submit(shard, cfg, runner, folder, name, mods)
                for name in ([args.shard] if args.shard else modkit.VOICES)]
        for job in jobs:
            job.result()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    main()
