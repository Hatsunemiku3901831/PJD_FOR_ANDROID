"""Core 的自制包、两包场景和日版另唱。与 scenes 共用同一套编译目录、底和场景缓存。"""

import argparse
import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from pjd import config, core_inputs, core_verify, library_check, modkit, modules, scenes, scene_model as model
from pjd.scene_model import check
from pjd.toolchain import wsl_command

EDITS = {"edit": "EdenEditPVPack", "masochist": "EdenMasochistEditPack"}
SHARDS = ("fixtures", *EDITS, "official")


def check_sample(cfg, runner, folder, base, facts, title, locked, expected, sources):
    on, off = expected["on"], expected["off"]
    ordinary = model.cases(cfg.root, "SceneSamples.tsv")
    scenes.sample(cfg, runner, folder / "off", base, facts, title, ordinary[title])
    target = cfg.build / "scenes/samples/core" / folder.parent.name / title
    metrics = scenes.convert(cfg, runner, folder / "on", sources[title], target, base, on,
                             provider=sources["EdenProject_Core"])
    report = core_verify.scene_result(target, facts, on, locked)
    provider = json.loads((target / "provider.json").read_bytes())
    part = target / "ready/scenes" / provider / "part.json"
    doc = json.loads(part.read_bytes())
    prefix = f"ready/scenes/{provider}/files/"
    used = [p for p in report["files"].values() if p.startswith(prefix)]
    check(used and {p.removeprefix(prefix) for p in used} == doc["files"].keys(),
          f"{title} 没有借到 Core 实物或转换了未用的素材")
    size = sum((target / name).stat().st_size for name in used)
    print(f"{title} 共 {len(off)} 首，使用 Core 转换件 {len(used)} 件，{size} 字节，"
          f"Core 缓存 {len(doc['files'])} 件", flush=True)
    return metrics


def shard(cfg, runner, logs, key, base, facts, inputs, expected, sources):
    folder = logs / key
    start = time.monotonic()
    if key == "fixtures":
        cases = model.cases(cfg.root, "CoreCases.tsv")
        check(cases.keys() == {"mini", "similar", "badPins", "toggle", "remove", "official"}, "Core 期望缺项")
        names = {"AndroidCoreTests/" + name for name in cases if name != "official"}
        metrics = scenes.invoke(cfg, runner, folder, cases=names)
    elif key == "official":
        locked, rows, pins = inputs
        original = (base / "files/rom" / model.SONGS / "pv_db.txt").read_bytes()
        wanted = core_verify.official_database(original, rows, pins)
        request = dict(base=scenes.stage_base(cfg, base, runner.rsplit("/", 1)[0] + "/private/lab/K15"),
                       source=sources["EdenProject_Core"], paired=[sources[title] for title in EDITS.values()])
        metrics = scenes.invoke(cfg, runner, folder, request, cases={"AndroidCoreTests/official"})
        core_verify.official_result(folder, wanted, locked, pins)
        core_verify.paired_result(cfg, folder, expected, original, locked)
    else:
        title = EDITS[key]
        metrics = check_sample(cfg, runner, folder, base, facts, title, inputs[0], expected[title], sources)
    check(metrics["rss"] <= 512 * 1024, f"{key} 内核峰值超过 512 MiB")
    print(f"{key} 通过，内核 {metrics['seconds']} 秒，峰值 {metrics['rss']} KiB，"
          f"分片共 {time.monotonic() - start:.2f} 秒", flush=True)


def source_directories(cfg, runner, titles):
    # 原件按完整内容复用 WSL 侧输入。每轮仍用空库，通过正常收包入口读全包并核对摘要。
    root = runner.rsplit("/", 1)[0] + "/private/lab/K15"
    start = time.monotonic()
    sources = {}
    for title in titles:
        path = cfg.mods / title
        stamp = scenes.source_fingerprint(path)
        folder = root + "/" + stamp
        ready = folder + "/ready"
        if subprocess.run(wsl_command(cfg.tools, "test", "-f", ready), timeout=10).returncode:
            modules.transfer(cfg, path, folder)
            subprocess.run(wsl_command(cfg.tools, "touch", ready), check=True, timeout=10)
        sources[title] = folder + "/" + title
    print(f"完整输入核摘要和传入 WSL {time.monotonic() - start:.2f} 秒", flush=True)
    return sources


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("shard", nargs="?", choices=SHARDS)
    args = parser.parse_args()
    cfg = config.load(require_inputs=args.shard != "fixtures")
    logs = cfg.logs / "core" / str(time.time_ns())
    keys = [args.shard] if args.shard else SHARDS
    opts = scenes.BUILD_TESTS
    modkit.swift(cfg, "build", *opts, scenes=True)
    path = modkit.swift(cfg, "build", *opts, "--show-bin-path", scenes=True, capture=True)
    runner = f"{path}/PJDModKitTests-test-runner"
    base, facts, inputs = None, None, None
    expected, sources = {}, {}
    if args.shard != "fixtures":
        inputs = core_inputs.inspect_core(cfg)
        base, facts = scenes.prepare(cfg, runner, logs, modkit.kernel_digest(cfg))
        for key, title in EDITS.items():
            if "official" in keys or key in keys:
                on, off = core_verify.modes(cfg, facts, title, inputs[0])
                expected[title] = dict(on=on, off=off, pack=library_check._identity(cfg.mods / title))
        sources = source_directories(cfg, runner, ["EdenProject_Core", *expected])
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs = [pool.submit(shard, cfg, runner, logs, key, base, facts, inputs, expected, sources) for key in keys]
        for job in jobs:
            job.result()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    main()
