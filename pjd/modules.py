"""衣装和资源验收。真包留在本机，Python 直接读交给游戏的挂载结果。"""

import argparse
import csv
import json
import os
import re
import subprocess
import sys
import tarfile
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from pjd import config, inputs, modkit, module_verify as verify, scenes
from pjd.scene_model import check
from pjd.toolchain import WSL_DISTRO, wsl_command

GREEN = "Green Peony"
X = "X Song Pack"
SEGA = "Miku sings SEGA"
SECOND = "EdenF2ndPack"
SAMPLES = {
    "costumes": {"together": [("green", GREEN), ("x", X)], "miku": [("miku", X)]},
    "resources": {"audio": [("sega", SEGA)], "song": [("second", SECOND)]},
}


def expectations(root, kind):
    def read(file):
        with (root / "tests" / (file + ".tsv")).open(encoding="utf8") as stream:
            return list(csv.reader(stream, delimiter="\t"))[1:]

    cases = read("CostumeCases" if kind == "costumes" else "ResourceCases")
    required = modkit.MODULES[kind]
    check(len(cases) == len(required) and {row[0] for row in cases} == {s.split("/")[1] for s in required}
          and all(len(r) == 4 and all(r) for r in cases), "固定期望未逐条登记")
    rows = read("ModuleSamples")
    counts = {r[0]: tuple(map(int, r[1:4])) for r in rows}
    check(len(rows) == 4 and set(counts) == {GREEN, X, SEGA, SECOND}, "代表包登记不全")
    return counts


def invoke(cfg, runner, logs, cases, variable, request=None):
    logs.mkdir(parents=True, exist_ok=True)
    relative = logs.relative_to(cfg.root).as_posix()
    setting = relative
    if request:
        (logs / "request.json").write_text(json.dumps(request), "utf8")
        setting += "/request.json"
    query = r"^PJDModKitTests\.(?:" + "|".join(map(re.escape, sorted(cases))) + r")\("
    cmd = wsl_command(cfg.tools, "/usr/bin/time", "-o", relative + "/metrics.txt", "-f", "%e %U %S %P %M",
                      "timeout", "-k", "2s", "60s", "env", variable + "=" + setting,
                      runner, "--testing-library", "swift-testing", "--filter", query,
                      "--xunit-output", relative + "/tests.xml")
    with (logs / "swift.log").open("wb") as output:
        status = subprocess.run(cmd, cwd=cfg.root, stdout=output, stderr=subprocess.STDOUT, timeout=65)
    check(status.returncode == 0, f"测试退出 {status.returncode}，见 {relative}/swift.log")
    modkit.check_report(logs / "tests.xml", len(cases), required=cases)


def fixture(cfg, runner, logs, kind):
    cases = modkit.MODULES[kind]
    invoke(cfg, runner, logs, cases, "PJD_RESOURCE_CASE")
    if kind == "resources":
        verify.check_pixels(logs / "atlas.farc")
        verify.check_pair(logs / "pair.farc")
    print(f"{kind} 自制 {len(cases)} 组通过", flush=True)


def prepare(cfg, runner, logs, kind, start):
    target = cfg.build / kind / "base"
    request = dict(target=target.relative_to(cfg.root).as_posix(), profile=cfg.profile.relative_to(cfg.root).as_posix(),
                   kit=modkit.kernel_digest(cfg), images=scenes.wsl_path(cfg, cfg.images),
                   selected=[r["name"] for r in inputs.image_rows(cfg.profile) if r["name"] != "romfs"])
    invoke(cfg, runner, logs, scenes.SAMPLE, "PJD_SCENE_SAMPLE", request)
    base = target / json.loads((logs / "request.json.answer").read_bytes())["key"]
    assets = json.loads((base / "files/assets.json").read_bytes())
    check(len(set(assets["modules"])) == 631 and 0 in assets["modules"], "日版原表的 0 号或衣装总数改变")
    check(len(set(assets["customs"])) == 846, "日版发型与配饰原表总数改变")
    print(f"{kind} 从开测到备妥日版底 {time.monotonic() - start:.3f} 秒", flush=True)
    return scenes.stage_base(cfg, base, runner.rsplit("/", 1)[0] + "/private/lab/" + kind), assets


def separate(source, target):
    # 只把 X 附带的衣装和依赖单列为包。按原件硬链接，不能把歌曲、谱、舞台一起带过来。
    target.mkdir(parents=True)
    (target / "config.toml").write_text("name='自用衣装'\ninclude=['.']\n", "utf8")
    groups = [
        "mod_gm_module_tbl.farc", "mod_gm_customize_item_tbl.farc", "mod_chritm_prop.farc",
        "objset/mod_*_db.bin", "objset/mikitm*.farc", "skin_param/*", "lang2/mod_str_array.toml",
        "2d/spr_sel_md*cmn.farc", "2d/spr_cmnitm_thmb*.farc", "material_adjust_param/mikitm*/*",
    ]
    for group in groups:
        for path in (source / "rom").glob(group):
            if path.is_file():
                result = target / path.relative_to(source)
                result.parent.mkdir(parents=True, exist_ok=True)
                os.link(path, result)


def check_x(pack, result):
    accepted = sum(row["status"] == "ok" for row in pack["songs"])
    check(accepted == 30 and pack["scene"] and result["scene"] == 30, "X 应一次收下 30 首，应用后全是 3D")


def check_miku(pack, result, folder):
    # 有模型登记就能提供场景素材。独立衣装以实际应用的歌、场景和挂载增量为准。
    check(not pack["songs"] and result["scene"] == 0
          and not any(Path(path).name.startswith("dlc_patch_") for path in verify.mapped(folder)),
          "没有单独使用衣装")


def workspace(cfg, runner):
    # 与场景门共用编译产物，每个样本用新库。Python 直接经 WSL 共享名读结果，不搬整库。
    directory = runner.rsplit("/", 1)[0]
    tmp = subprocess.check_output(wsl_command(cfg.tools, "mktemp", "-d", directory + "/K10.XXXXXXXXXX"),
                                  timeout=10, encoding="utf8").strip()
    check(re.fullmatch(re.escape(directory) + r"/K10\.[a-zA-Z0-9]{10}", tmp), "临时目录不在编译目录内")
    target = tmp + "/private/lab/K10/sample"
    return target, Path(r"\\wsl.localhost") / WSL_DISTRO / target.lstrip("/")


def add_source(bundle, source, items=None):
    # 完整保留目录中的相对路径和原名。连收包时应忽略的项一起传，不能先做内容筛选。
    for item in source.rglob("*") if items is None else items:
        check(not item.is_symlink(), "样本目录中存在链接")
        if item.is_file():
            name = item.relative_to(source).as_posix()
            bundle.add(item, arcname=source.name + "/" + name, recursive=False)


def transfer(cfg, source, directory, items=None):
    command = wsl_command(cfg.tools, "sh", "-c", 'mkdir -p "$1" && exec timeout 60s tar --no-same-owner -xf - -C "$1"',
                          "sample", directory)
    with subprocess.Popen(command, stdin=subprocess.PIPE) as process:
        with tarfile.open(mode="w|", fileobj=process.stdin, bufsize=1 << 20, copybufsize=1 << 20) as bundle:
            add_source(bundle, source, items)
        process.stdin.close()
        check(process.wait(timeout=10) == 0, "样本传入 WSL 失败")


def transfer_x(cfg, source, directory, marker):
    # 交错取件，两路都关闭并核过退出码才发信号。标记在收包目录外，提前出现也要失败。
    start = time.monotonic()
    items = list(source.rglob("*"))
    with ThreadPoolExecutor(max_workers=2) as pool:
        lanes = [pool.submit(transfer, cfg, source, directory, items[i::2]) for i in range(2)]
        for lane in lanes:
            lane.result()
    marker.touch(exist_ok=False)
    return round(time.monotonic() - start, 3)


def sample(cfg, runner, root, prepared, rows, counts, full_x, pool):
    started = time.monotonic()
    target, out = workspace(cfg, runner)
    directory = target.rsplit("/", 1)[0] + "/input"
    sources, sending_x = [], None
    sending = time.monotonic()
    for label, name in rows:
        path = cfg.mods / name
        if label == "miku":
            separate(path, root / "miku")
            path = root / "miku"
        source = dict(label=label, input=directory + "/" + path.name)
        if label == "x":
            # Green 已经传完。造好底即可先导入 Green，不等完整 X 到齐。
            marker = out.parent / "x.ready"
            source.update(ready=target.rsplit("/", 1)[0] + "/" + marker.name, files=verify.X_FILES)
            sending_x = pool.submit(transfer_x, cfg, path, directory, marker)
        else:
            transfer(cfg, path, directory)
        sources.append(source)
    sent = time.monotonic()
    base, assets = prepared.result()
    request = dict(target=target, base=base, sources=sources)
    ready = time.monotonic()
    timing = {"source": "tar", "prepare": round(sending - started, 3),
              "transfer": round(sent - sending, 3), "wait": round(ready - sent, 3)}
    print(f"{rows[0][0]} 传入用时 {timing['transfer']} 秒", flush=True)
    try:
        invoke(cfg, runner, root, {"AndroidModuleSamplesTests/sample"}, "PJD_MODULE_SAMPLE", request)
    finally:
        checking = time.monotonic()
        timing["kernel"] = round(checking - ready, 3)
        if sending_x is not None:
            timing["x-transfer"] = sending_x.result()
            print(f"X 双路传入用时 {timing['x-transfer']} 秒，与造底、Green 重叠", flush=True)
        for name in [label for label, _ in rows] + ["disabled"]:
            for step in ("wait", "import", "preview", "apply", "read"):
                path = out / f"{name}-{step}.json"
                if path.is_file():
                    timing[f"{name}-{step}"] = json.loads(path.read_bytes())["elapsed"] / 1000
        (root / "phases.json").write_text(json.dumps(timing, ensure_ascii=False, indent=2), "utf8")
    check_samples(cfg, root, out, assets, rows, counts, full_x)
    timing["verify"] = round(time.monotonic() - checking, 3)
    (root / "phases.json").write_text(json.dumps(timing, ensure_ascii=False, indent=2), "utf8")


def check_samples(cfg, root, out, assets, rows, counts, full_x):
    wanted, originals = full_x.result() if full_x else (None, None)
    titles = []
    for label, name in rows:
        titles.append(name)
        pack = json.loads((out / (label + "-import.json")).read_bytes())
        result = json.loads((out / (label + ".json")).read_bytes())
        folder = out / "library/applied" / result["layer"]
        if label == "green":
            verify.opd(cfg.mods / GREEN)
            check(sum("osage_play_data/" in path.lower() for path in pack["omitted"]) == 2, "未排除两个 OPD 文件")
            check(any("OPD" in note and "2" in note for note in pack["notes"]), "漏报两个 OPD 文件")
        if label == "x":
            check_x(pack, result)
            index = out / "library/files" / pack["input"] / "index.json"
            verify.check_index(json.loads(index.read_bytes()), wanted)
        if label == "miku":
            check_miku(pack, result, folder)
        if label == "sega":
            verify.audio(folder, assets, cfg.mods / SEGA)
        if label == "second":
            check(any(s["original"] == 701 and s["status"] == "ok" for s in pack["songs"]), "未收下自带谱的 701")
            verify.second(folder)
        if label in ("miku", "green", "x"):
            measured = verify.verify(folder, assets, [originals[t] for t in titles], result["selection"],
                                     scene=label == "x")
            check(measured == tuple(map(sum, zip(*(counts[title] for title in titles)))), "菜单件数与期望不符")
        else:
            check(not verify.names(folder), "无衣装的包写入名称表")
        skipped = Counter()
        for group in pack["skipped"]:
            skipped[group["reason"]] += len(group["paths"])
        (root / (label + "-reasons.json")).write_text(json.dumps(skipped, ensure_ascii=False, indent=2), "utf8")
        print(f"{label} 衣装、发型、配饰 {counts[name]}，资源 {len(pack['resources'])}，"
              f"跳过 {sum(skipped.values())}，毫秒计，收包 {pack['elapsed']}、预览 {result['preview']}、"
              f"应用 {result['elapsed']}、回读 {result['read']}", flush=True)
    disabled = json.loads((out / "disabled.json").read_bytes())
    empty = out / "library/applied" / disabled["layer"]
    check(not disabled["selection"] and not verify.mapped(empty)
          and not (empty / "tables/names.tsv").read_bytes(), "全部关闭后仍有输出")


def x_inventory(cfg, logs):
    start = time.monotonic()
    kept = verify.complete_x(cfg.mods / X)
    size = sum(row[0] for row in kept.values())
    elapsed = time.monotonic() - start
    stats = {"files": len(kept), "bytes": size, "seconds": round(elapsed, 3)}
    (logs / "x-index.json").write_text(json.dumps(stats), "utf8")
    print(f"完整 X 逐件摘要 {len(kept)} 件、{size} 字节，用时 {elapsed:.3f} 秒", flush=True)
    # 从本机原件先取两包名称和预览图，独立 Miku 与联合导入用同一组期望。
    titles = [GREEN, X]
    return kept, dict(zip(titles, verify.source_names(cfg.mods, titles), strict=True))


def suite(cfg, runner, logs, kind, start):
    logs.mkdir(parents=True)
    counts = expectations(cfg.root, kind)
    print(logs.relative_to(cfg.root), flush=True)
    with ThreadPoolExecutor(max_workers=6) as pool:
        prepared = pool.submit(prepare, cfg, runner, logs / "base", kind, start)
        jobs = [pool.submit(fixture, cfg, runner, logs / "cases", kind)]
        full_x = pool.submit(x_inventory, cfg, logs) if kind == "costumes" else None
        for name, rows in SAMPLES[kind].items():
            jobs.append(pool.submit(sample, cfg, runner, logs / name, prepared, rows, counts, full_x, pool))
        for job in jobs:
            job.result()
    elapsed = time.monotonic() - start
    check(elapsed <= 60, f"{kind} 验收用时 {elapsed:.2f} 秒，超过一分钟")
    print(f"{kind} 通过，{elapsed:.2f} 秒")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=SAMPLES)
    args = parser.parse_args()
    cfg = config.load()
    logs = cfg.logs / args.kind / str(time.time_ns())
    opts = scenes.BUILD_TESTS
    folder = modkit.swift(cfg, "build", *opts, "--show-bin-path", scenes=True, capture=True)
    runner = folder + "/PJDModKitTests-test-runner"
    start = time.monotonic()
    modkit.swift(cfg, "build", *opts, scenes=True)
    compiled = time.monotonic()
    print(f"编译用时 {compiled - start:.2f} 秒", flush=True)
    suite(cfg, runner, logs, args.kind, compiled)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    main()
