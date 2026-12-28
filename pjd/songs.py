"""K6。自制包和本机代表包分别限时，期望与内核同时从原件读取。"""

import argparse
import csv
import json
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from pjd import config, modkit, song_model
from pjd.toolchain import wsl_command

FIXTURES = {*modkit.SONGS, "AndroidRegistrationTests/onlyRegistration"}
SAMPLE = "AndroidSongSamplesTests/inspectSources"
REASONS = {"T05": ("开始或结束", "缺结束指令"), "T06": ("时间有负数",),
           "T07": ("音符或歌词时间倒退",), "T11": ("没有音符",), "S16": ("主音轨损坏",)}
NAMES = dict(zip(song_model.LEVELS, ("简单", "普通", "困难", "极限")))


def check_ids(cfg):
    with (cfg.root / "tests/SongCases.tsv").open(encoding="utf-8") as file:
        rows = list(csv.DictReader(file, delimiter="\t"))
    expected = {name.split("/")[1] for name in modkit.SONGS} | {"registration"}
    actual = {row["case"] for row in rows}
    guards = {item for row in rows for item in row["rules"].split(",")}
    if len(rows) != len(expected) or actual != expected or any(not all(row.values()) for row in rows):
        raise ValueError("自制包和 SongCases.tsv 的用例不一致")
    wanted = {f"I{n:02}" for n in range(1, 15)} | {f"D{n:02}" for n in range(1, 18)}
    if missing := wanted - guards:
        raise ValueError(f"缺少选谱或插件判据 {sorted(missing)}")


def test(cfg, runner, out, cases, deadline, *, request=None):
    report = out / "tests.xml"
    location = out.relative_to(cfg.root).as_posix()
    query = r"^PJDModKitTests\.(?:" + "|".join(map(re.escape, sorted(cases))) + r")\("
    variable = "PJD_SONG_CASE" if cases == {SAMPLE} else request
    env = ("env", variable + "=" + location) if variable else ()
    command = wsl_command(cfg.tools, "timeout", "-k", "1s", "59s", *env, runner, "--testing-library",
                          "swift-testing", "--filter", query, "--xunit-output", location + "/tests.xml")
    with (out / "swift.log").open("wb") as stream:
        status = subprocess.run(command, cwd=cfg.root, timeout=max(0, deadline - time.monotonic()),
                                stdout=stream, stderr=subprocess.STDOUT)
    if status.returncode:
        raise ValueError(f"Swift 用例失败，退出码 {status.returncode}，见 {location}/swift.log")
    modkit.check_report(report, len(cases), required=cases)


def compare(name, expected, actual, fixed):
    if not isinstance(actual, list):
        raise ValueError(f"{name} 没有返回逐首结果 {actual}")
    rows = {str(row["original"]): row for row in actual}
    if len(rows) != len(actual) or rows.keys() != expected.keys():
        raise ValueError(f"{name} 原号差异 {rows.keys() ^ expected.keys()}")
    for pv, wanted in expected.items():
        found, label = rows[pv], f"{name} 原号 {pv}"
        if name == song_model.CORE:
            # K6 只核对 Core 的原始登记和自带谱情况。K15 再检查官方曲与素材库的合表结果。
            if (wanted["reason"] == "S09") != (found["status"] == "unbacked"):
                raise ValueError(f"{label} 有无自带谱的判断不同")
            continue
        if wanted["reason"]:
            if found["status"] != "rejected" or "revision" in found:
                raise ValueError(f"{label} 应该拒收，实际 {found['status']}")
            notes = found["reason"]
            if wanted["reason"] == "S16" and "主音轨损坏" not in notes:
                raise ValueError(f"{label} 没有说明主音轨损坏")
        else:
            if found["status"] != "ok":
                raise ValueError(f"{label} 应该收下，实际 {found.get('reason')}")
            charts = {f"{c['difficulty']}.{c['edition']}": c["revision"] for c in found["charts"].values()}
            if len(charts) != len(found["charts"]) or wanted["charts"] != charts:
                raise ValueError(f"{label} 难度、版次或原谱摘要不同，见本机逐曲记录")
            if wanted["revision"] != found["revision"]:
                raise ValueError(f"{label} 整曲修订不同")
            if name.startswith("Eden") and pv in fixed and found["id"] != fixed[pv]:
                raise ValueError(f"{label} 成绩身份不同")
            notes = "；".join(found["pv"]["charts"])
        for slot, reason in wanted["discarded"].items():
            level, index = slot.split(".")
            prefix = f"{NAMES[level]}第 {int(index) + 1} 槽"
            if not any(prefix in note and any(msg in note for msg in REASONS[reason]) for note in notes.split("；")):
                raise ValueError(f"{label} {slot} 缺少 {reason} 的档位或说明，实际 {notes}")


def samples(cfg, runner, out, deadline):
    folders = song_model.samples(cfg)
    mods = subprocess.check_output(wsl_command(cfg.tools, "wslpath", "-a", cfg.mods.as_posix()),
                                   timeout=8, encoding="utf-8").strip()
    # Doatz 与 X 的音轨占全体一半，分配给不同校验进程。任何一个包缺失、读取超时或比较失败都不通过。
    groups = [folders[:7], folders[7:14], folders[14:18], folders[18:20], folders[20:]]
    jobs = []
    with ThreadPoolExecutor(max_workers=len(groups)) as pool:
        for i, names in enumerate(groups):
            target = out / str(i)
            target.mkdir()
            request = json.dumps(dict(mods=mods, folders=names))
            (target / "request.json").write_text(request, encoding="utf-8")
            jobs.append(pool.submit(test, cfg, runner, target, {SAMPLE}, deadline))
        expected = {name: song_model.package(cfg.mods / name) for name in folders}
        (out / "expected.json").write_text(json.dumps(expected, indent=2), encoding="utf-8")
        fixed = song_model.check_counts(cfg, expected)
        for i, job in enumerate(jobs):
            job.result()
            for name in groups[i]:
                actual = json.loads((out / str(i) / (name + ".json")).read_bytes())
                compare(name, expected[name], actual, fixed)
                if name in song_model.OTHERS:
                    print(f"{name} 核对歌表 {len(actual)} 条，不计入新增歌曲", flush=True)
                    continue
                count = sum(not row["reason"] for row in expected[name].values())
                print(f"{name} 收下 {count}/{len(actual)} 首，逐档摘要、整曲修订与拒收理由一致", flush=True)


def shard(cfg, runner, folder, name):
    start = time.monotonic()
    out = folder / name
    out.mkdir(parents=True)
    if name == "fixtures":
        check_ids(cfg)
        test(cfg, runner, out, FIXTURES, start + 60)
    else:
        samples(cfg, runner, out, start + 60)
    elapsed = time.monotonic() - start
    if elapsed > 60:
        raise ValueError(f"{name} 超过 60 秒")
    print(f"{name} 通过，{elapsed:.1f} 秒，{out.relative_to(cfg.root)}", flush=True)


def build_runner(cfg):
    options = ("--build-tests", "--jobs", "6", "-Xswiftc", "-O")
    modkit.swift(cfg, "build", *options, songs=True)
    path = modkit.swift(cfg, "build", *options, "--show-bin-path", songs=True, capture=True)
    return f"{path}/PJDModKitTests-test-runner"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("shard", nargs="?", choices=("fixtures", "samples"))
    args = parser.parse_args()
    cfg = config.load()
    targets = [args.shard] if args.shard else ["fixtures", "samples"]
    runner = build_runner(cfg)
    logs = cfg.logs / "songs" / str(time.time_ns())
    with ThreadPoolExecutor(max_workers=len(targets)) as pool:
        jobs = [pool.submit(shard, cfg, runner, logs, item) for item in targets]
        for job in jobs:
            job.result()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    main()
