"""逐包、全开、换序与坏包回归。只读原始文件，实际导入和应用在 WSL 独立目录运行。"""

import argparse
import hashlib
import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pjd import base, config, inputs, modules, scenes
from pjd.toolchain import wsl_command
from tools import pack_expect


def partition(sizes):
    groups = [["EdenProject_Core"], ["X Song Pack"], [], [], [], [], [], []]
    for name in sorted(sizes, key=sizes.get, reverse=True):
        if name not in ("EdenProject_Core", "X Song Pack"):
            min(groups[2:], key=lambda part: sum(sizes[key] for key in part)).append(name)
    return groups


def cache_key(kernel, sources, expected):
    data = json.dumps([kernel, sources, expected], ensure_ascii=False).encode()
    return hashlib.sha256(data).hexdigest()


def identical(before, after):
    if before != after:
        changed = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
        raise ValueError("两次独立应用的结果不同，涉及 " + "、".join(changed))


def workspace(cfg):
    # 与 Swift 编译缓存同一文件系统。各副本独立，内核对大量小文件的读写不穿过挂载点。
    owner = hashlib.sha256(str(cfg.root).encode()).hexdigest()[:16]
    home = subprocess.check_output(wsl_command(cfg.tools, "printenv", "HOME"), encoding="utf-8").strip()
    return f"{home}/.cache/pjdfa/{owner}/private/lab/K11"


def stage(cfg, source, scratch, logs):
    signature = scenes.source_fingerprint(source)
    record = logs / "sources" / (signature + ".json")
    directory = f"{scratch}/input/{signature}"
    target = f"{directory}/{source.name}"
    if record.exists() and json.loads(record.read_bytes()) == target:
        exists = subprocess.run(wsl_command(cfg.tools, "test", "-d", target))
        if exists.returncode == 0:
            return signature, target
    started = time.monotonic()
    modules.transfer(cfg, source, directory)
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text(json.dumps(target), "utf-8")
    print(f"{source.name} 传入用时 {time.monotonic()-started:.1f} 秒", flush=True)
    return signature, target


def execute(cfg, folder, task, logs, scratch):
    logs.mkdir(parents=True)
    params = dict(task, sources=folder, work=f"{scratch}/runs/{logs.name}", logs=logs.relative_to(cfg.root).as_posix())
    store(logs / "input.json", params)
    with (logs / "worker.log").open("wb") as output:
        result = subprocess.run(wsl_command(cfg.tools, "python3", "-B", "tools/pack_run.py"), cwd=cfg.root,
                                input=json.dumps(params).encode(), stdout=output, stderr=subprocess.STDOUT)
    if result.returncode:
        details = (logs / "worker.log").read_text("utf-8", errors="replace").strip().splitlines()
        raise ValueError(f"{'、'.join(folder) if len(folder)==1 else '全开'} 未完成，见 {logs.name}/worker.log " +
                         (details[-1] if details else str(result.returncode)))
    return json.loads((logs / "results.json").read_bytes())


def store(file, data):
    file.write_text(json.dumps(data, ensure_ascii=False), "utf-8")



def replay(cfg, task, scratch, sources, logs, index, key, clean):
    # 原始应答和核验结论分开存。即使核验脚本改了，也能重新读取同一组输出。
    saved = logs / "runs" / f"{key}-{index}.json"
    if not clean and saved.is_file():
        folder = logs / json.loads(saved.read_bytes())
        if (folder / "results.json").is_file():
            return folder
    folder = logs / f"run-{time.time_ns()}-{key[:12]}-{index}"
    execute(cfg, sources, task, folder, scratch)
    saved.parent.mkdir(parents=True, exist_ok=True)
    store(saved, folder.name)
    return folder


def check_run(cfg, directory, expected):
    from tools.pack_verify import verify
    command = wsl_command(cfg.tools, "python3", "-B", "tools/pack_run.py", "check",
                          directory.relative_to(cfg.root).as_posix())
    status = subprocess.run(command, cwd=cfg.root, capture_output=True, timeout=240)
    if status.returncode:
        (directory / "paths.log").write_bytes(status.stderr)
        reason = (status.stderr.decode("utf-8", "replace").splitlines() or ["子进程未返回错误说明"])[-1]
        raise ValueError(f"回读 {directory.name} 失败，{reason}")
    reports = json.loads(status.stdout)
    for mode, report in reports.items():
        listing = json.loads((directory / f"{mode}.json").read_bytes())
        roster = (directory / f"{mode}.tsv").read_bytes()
        report["checked"] = verify(expected, listing, roster, mode)
    if "swap" in reports:
        previous = reports["no-core"]["checked"]["covered"]
        current = reports["swap"]["checked"]["covered"]
        for pv, pair in previous.items():
            if current[pv] != dict(visible=pair["hidden"], hidden=pair["visible"]):
                raise ValueError(f"原号 {pv} 换序后没有保留原来两个成绩键")
    store(directory / "verified.json", reports)
    return reports


def pair(cfg, task, scratch, logs, staged, expected, names, version, clean):
    sources = {name: staged[name][1] for name in names}
    hashes = {name: staged[name][0] for name in names}
    rows = {name: expected[name] for name in names}
    key = cache_key(version, hashes, rows)
    result = logs / "passed" / f"{key}.json"
    label = names[0] if len(names) == 1 else "全开与换序"
    if not clean and result.is_file():
        print(f"{label} 沿用已核对的两轮", flush=True)
        return json.loads(result.read_bytes())
    record = []
    for index in (1, 2):
        folder = replay(cfg, task, scratch, sources, logs, index, key, clean)
        checked = check_run(cfg, folder, expected)
        if len(names) == 1 and list(checked["single"]["checked"]["packs"]) != names:
            raise ValueError(f"{label} 单包身份不符")
        record.append(dict(folder=folder.name, modes=checked))
    signatures = [{mode: info["signature"] for mode, info in run["modes"].items()} for run in record]
    identical(*signatures)
    result.parent.mkdir(parents=True, exist_ok=True)
    store(result, record)
    print(f"{label} 两次通过，峰值 {max(m['peak_kib'] for r in record for m in r['modes'].values())} KiB", flush=True)
    return record


def run_group(cfg, task, scratch, logs, staged, expected, group, version, clean):
    return {name: pair(cfg, task, scratch, logs, staged, expected, [name], version, clean)
            for name in group}



def check_bad(cfg, tool, original, logs, clean):
    from tools import pack_bad
    fixtures = (cfg.root / "tests/PackBad.tsv").read_bytes() + Path(pack_bad.__file__).read_bytes()
    key = hashlib.sha256(original.name.encode() + fixtures).hexdigest()
    saved = logs / "passed" / f"bad-{key}.json"
    if not clean and saved.is_file():
        return json.loads(saved.read_bytes())
    checked = pack_bad.run(cfg, tool, original, logs / f"bad-{time.time_ns()}")
    saved.parent.mkdir(parents=True, exist_ok=True)
    store(saved, checked)
    return checked


def inspect_other(cfg, source, task, logs, scratch):
    if not source.is_dir():
        raise ValueError("请指定一个解压好的 MOD 目录")
    folder = logs / f"other-{time.time_ns()}"
    _, target = stage(cfg, source, scratch, logs)
    try:
        execute(cfg, {source.name: target}, task, folder, scratch)
    except ValueError:
        if (folder / "import-01.json").is_file():
            print((folder / "import-01.json").read_text("utf-8"))
        raise
    listing = json.loads((folder / "single.json").read_bytes())
    for item in listing["packs"]:
        print(item["name"], item["id"], "已收下")
        for note in item.get("notes", []):
            print(note)
        for song in item["songs"]:
            print(song["original"], song.get("reason") or "已收下")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    part = parser.add_mutually_exclusive_group()
    part.add_argument("--shard", choices=[f"{i}/8" for i in range(1, 9)])
    part.add_argument("--combined", action="store_true", help="单独跑全开、停用 Core、换序、全停用")
    part.add_argument("--any", type=Path, help="额外抽查一个目录")
    parser.add_argument("--clean", action="store_true", help="用两份新空库重做，不复用已有结果")
    opts = parser.parse_args()
    cfg = config.load()
    scratch = workspace(cfg)
    logs = cfg.logs / "K11"
    logs.mkdir(parents=True, exist_ok=True)
    tool = base.prepare(cfg)
    selected = [r["name"] for r in inputs.image_rows(cfg.profile) if r["name"] != "romfs"]
    original, _ = base.make(cfg, tool, selected, cfg.build / "base")
    task = dict(executable=tool[0], base=scenes.stage_base(cfg, original, scratch))
    if opts.any:
        return inspect_other(cfg, opts.any.resolve(), task, logs, scratch)
    expected = pack_expect.expectations(cfg)
    table = pack_expect.serialize(expected)
    (logs / "expect.tsv").write_text(table, encoding="utf-8", newline="")
    version = original.name + hashlib.sha256(b"".join(
        p.read_bytes() for p in sorted(Path(__file__).parent.glob("pack*.py")))).hexdigest()
    groups = partition({name: row["bytes"] for name, row in expected.items()})
    if opts.shard:
        groups = [groups[int(opts.shard[0]) - 1]]
    if opts.combined:
        groups = []
    targets = [n for group in groups for n in group] if opts.shard else list(expected)
    with ThreadPoolExecutor(4) as pool:
        staged = dict(zip(targets, pool.map(lambda n: stage(cfg, cfg.mods / n, scratch, logs), targets)))
    args = (cfg, task, scratch, logs, staged, expected)
    report = {}
    with ThreadPoolExecutor(9) as pool:
        jobs = [pool.submit(run_group, *args, group, version, opts.clean) for group in groups]
        if not opts.shard:
            combined = pool.submit(pair, *args, list(expected), version, opts.clean)
            report["坏包"] = check_bad(cfg, tool[0], original, logs, opts.clean)
        for job in jobs:
            report.update(job.result())
        if not opts.shard:
            report["组合"] = combined.result()
    summary = logs / f"summary-{time.time_ns()}.json"
    store(summary, report)
    print(f"核对通过，见 {summary.relative_to(cfg.root)}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        main()
    except ValueError as problem:
        raise SystemExit(str(problem))
