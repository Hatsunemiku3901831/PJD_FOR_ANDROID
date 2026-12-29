"""场景验收。自制包、X 与 Eden X、Restore Cut 与 F 2nd 各是一片，最后一片另查不带 Core 的两包。"""

import argparse
import hashlib
import json
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from pjd import config, inputs, manifest, modkit, scene_model as model, scene_verify
from pjd.toolchain import wsl_command

BUILD_TESTS = ("--build-tests", "--jobs", "6", "-Xswiftc", "-O", "-Xcc", "-O2")
SAMPLE = {"AndroidSceneSamplesTests/convert"}
SHARDS = {
    "fixtures": (),
    "x": ("X Song Pack", "EdenXPack"),
    "other": ("Restore Cut Songs", "EdenF2ndPack", "EdenEditPVPack", "EdenMasochistEditPack"),
}


def wsl_path(cfg, path):
    return subprocess.check_output(wsl_command(cfg.tools, "wslpath", "-a", path.as_posix()),
                                   timeout=10, encoding="utf-8").strip()


def stage_base(cfg, base, scratch):
    # 与空库放在同一文件系统，每次重新传入刚核对的底。
    target = scratch + "/base/" + base.name
    script = 'set -e; mkdir -p "$1"; cp -r "$2/." "$1/"; test -f "$1/base.json"'
    subprocess.run(wsl_command(cfg.tools, "sh", "-c", script, "base", target, base.relative_to(cfg.root).as_posix()),
                   check=True, cwd=cfg.root, timeout=35)
    return target


def invoke(cfg, runner, folder, request=None, *, cases=None):
    relative = folder.relative_to(cfg.root).as_posix()
    if cases is None:
        cases = SAMPLE if request else modkit.SCENE_CASES
    query = r"^PJDModKitTests\.(?:" + "|".join(map(re.escape, sorted(cases))) + r")\("
    folder.mkdir(parents=True, exist_ok=True)
    if request:
        (folder / "request.json").write_text(json.dumps(request), "utf-8")
        setting = f"PJD_SCENE_SAMPLE={relative}/request.json"
    else:
        setting = f"PJD_SCENE_CASE={relative}"
    cmd = wsl_command(cfg.tools, "timeout", "-k", "3s", "240s", "/usr/bin/time", "-o", relative + "/metrics.txt",
                      "-f", "%e %M", "env", setting, runner, "--testing-library", "swift-testing",
                      "--filter", query, "--xunit-output", relative + "/tests.xml")
    with (folder / "swift.log").open("wb") as log:
        status = subprocess.run(cmd, cwd=cfg.root, stdout=log, stderr=subprocess.STDOUT, timeout=246)
    model.check(status.returncode == 0, f"内核退出 {status.returncode}，见 {relative}/swift.log")
    modkit.check_report(folder / "tests.xml", len(cases), required=cases)
    seconds, rss = (folder / "metrics.txt").read_text().split()
    return {"seconds": float(seconds), "rss": int(rss)}


def prepare(cfg, runner, logs, kit):
    folder = cfg.build / "scenes/base"
    request = dict(target=folder.relative_to(cfg.root).as_posix(), profile=cfg.profile.relative_to(cfg.root).as_posix(),
                   kit=kit, images=wsl_path(cfg, cfg.images),
                   selected=[r["name"] for r in inputs.image_rows(cfg.profile) if r["name"] != "romfs"])
    invoke(cfg, runner, logs / "base", request)
    base = folder / json.loads((logs / "base/request.json.answer").read_bytes())["key"]
    facts = json.loads((base / "files/scenes.json").read_bytes())
    assets = json.loads((base / "files/assets.json").read_bytes())
    facts["objects"] = {name for _, _, _, meshes in assets["sets"].values() for _, name in meshes}
    model.check(facts["bones"] == model.official_bones(cfg.images), "底与本体骨名逐项不一致")
    return base, facts


def fingerprint(cfg, source, base):
    digest = hashlib.sha256(base.name.encode())
    tests = cfg.root / "modkit/Tests/PJDModKitTests"
    for name in ("AndroidSceneTests.swift", "AndroidSceneSamplesTests.swift", "AndroidSongSamplesTests.swift"):
        digest.update((tests / name).read_bytes())
    return source_fingerprint(source, digest)


def source_fingerprint(source, digest=None):
    if digest is None:
        digest = hashlib.sha256()
    for file in sorted(source.rglob("*")):
        if file.is_file():
            digest.update(file.relative_to(source).as_posix().encode() + b"\0")
            digest.update(bytes.fromhex(manifest.digest(file)))
    return digest.hexdigest()


def convert(cfg, runner, folder, source, target, base, wanted, *, provider=None):
    # 大量归档在同一内核进程中先写后读。先放 WSL 构建目录，完毕后整份移回本轮私有目录复核。
    root = runner.rsplit("/", 1)[0]
    tmp = subprocess.check_output(wsl_command(cfg.tools, "mktemp", "-d", root + "/scene.XXXXXXXXXX"),
                                  timeout=10, encoding="utf-8").strip()
    model.check(re.fullmatch(re.escape(root) + r"/scene\.[a-zA-Z0-9]{10}", tmp), "临时目录不在编译目录内")
    target.resolve().relative_to((cfg.build / "scenes/samples").resolve())
    target.parent.mkdir(parents=True, exist_ok=True)
    relative = target.relative_to(cfg.root).as_posix()
    request = dict(target=tmp, source=source, base=base.relative_to(cfg.root).as_posix(), numbers=sorted(wanted))
    if provider is not None:
        request["core"] = provider
    try:
        stats = invoke(cfg, runner, folder, request)
    finally:
        start = time.monotonic()
        subprocess.run(wsl_command(cfg.tools, "mv", "-T", "--", tmp, relative), cwd=cfg.root,
                       check=True, timeout=120)
    stats.update(folder=target.name, transfer=round(time.monotonic() - start, 2),
                 bytes=sum(f.stat().st_size for f in target.rglob("*") if f.is_file()))
    return stats


def sample(cfg, runner, logs, base, facts, title, expected, single=None):
    source = cfg.mods / title
    model.check(source.is_dir(), f"缺少本机输入 {title}")
    wanted = model.original_modes(source, facts, expected)
    folder = logs / title
    key = fingerprint(cfg, source, base)
    if single is not None:
        wanted = {single: wanted[single]}
        key = hashlib.sha256(f"{key}/single/{single}".encode()).hexdigest()
    # 完整摘要写在清单文件名上，归档成员所在的目录保留足够的 Windows 路径长度。
    store = cfg.build / "scenes/samples" / key[:16]
    stamp = store / (key + ".json")
    reused = stamp.is_file()
    folder.mkdir(parents=True)
    (folder / "expected.json").write_text(json.dumps(wanted, indent=2), "utf-8")
    if reused:
        stats = json.loads(stamp.read_bytes())
        target = store / stats["folder"]
    else:
        target = store / str(time.time_ns())
        stats = convert(cfg, runner, folder, wsl_path(cfg, source), target, base, wanted)
    model.check(stats["rss"] <= 512 * 1024, f"{title} 内核峰值 {stats['rss']} KiB，超过 512 MiB")
    report, _, _ = scene_verify.declarations(target, facts, wanted)
    [part] = (target / "ready/scenes").glob("*/part.json")
    scene_rows = json.loads(part.read_bytes())["songs"]
    rows = []
    for row in report["songs"]:
        state = report["after"][row["id"]]
        issues = list(state["notes"])
        if title == "X Song Pack" and row["original"] in (809, 829):
            issues.append("交 D2 核对 C++ 异常")
        usage = scene_rows.get(row["id"], {}).get("usage", {})
        if state["shown"] == "3d":
            model.check("bytes" in usage, "未提供该曲的场景素材字节数")
        rows.append(dict(original=row["original"], slot=row["slot"], mode=state["shown"], notes=issues, usage=usage))
    details = dict(key=key, reused=reused, rows=rows, **stats)
    (folder / "report.json").write_text(json.dumps(details, ensure_ascii=False, indent=2), "utf-8")
    if not reused:
        stamp.write_text(json.dumps(stats), encoding="utf-8")
    counts = [sum(r["mode"] == mode for r in rows) for mode in ("3d", "movie", "cover")]
    name = title if single is None else f"单曲 {title} {single}"
    print(f"{name} 3D、影片、静态各 {counts}，{'复用' if reused else '首次'}，"
          f"内核 {stats['seconds']:.2f} 秒，移回 {stats.get('transfer', 0):.2f} 秒，"
          f"{stats['bytes']} 字节，峰值 {stats['rss']} KiB", flush=True)
    return [(r["usage"]["bytes"], title, r["original"], r["slot"]) for r in rows if r["mode"] == "3d"]


def shard(cfg, runner, logs, key, base, facts, expected):
    start = time.monotonic()
    folder = logs / key
    sizes = []
    if key == "fixtures":
        invoke(cfg, runner, folder)
        scene_verify.fixtures(cfg.root, folder)
    else:
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(sample, cfg, runner, folder, base, facts, name, expected[name]) for name in SHARDS[key]]
            for job in jobs:
                sizes.extend(job.result())
    print(f"{key} 通过，{time.monotonic() - start:.2f} 秒，{folder.relative_to(cfg.root)}", flush=True)
    return sizes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("shard", nargs="?", choices=SHARDS)
    args = parser.parse_args()
    cfg = config.load(require_inputs=args.shard != "fixtures")
    targets = [args.shard] if args.shard else list(SHARDS)
    expected = model.cases(cfg.root, "SceneSamples.tsv")
    model.check(expected.keys() == {n for names in SHARDS.values() for n in names}, "真实输入期望与分片不一致")
    logs = cfg.logs / "scenes" / str(time.time_ns())
    path = modkit.swift(cfg, "build", *BUILD_TESTS, "--show-bin-path", scenes=True, capture=True)
    build = time.monotonic()
    modkit.swift(cfg, "build", *BUILD_TESTS, scenes=True)
    print(f"编译场景用例 {time.monotonic() - build:.2f} 秒", flush=True)
    runner = f"{path}/PJDModKitTests-test-runner"
    base, facts = None, None
    if any(SHARDS[name] for name in targets):
        base, facts = prepare(cfg, runner, logs, modkit.kernel_digest(cfg))
    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs = [pool.submit(shard, cfg, runner, logs, key, base, facts, expected) for key in targets]
        sizes = [row for job in jobs for row in job.result()]
    if sizes:
        size, title, pv, slot = max(sizes)
        print(f"最大场景素材 {title} {pv}，整包分摊 {size} 字节", flush=True)
        [one] = sample(cfg, runner, logs / "largest", base, facts, title, expected[title], single=pv)
        model.check(one[3] == slot, "单曲的运行号与整包不符")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    main()
