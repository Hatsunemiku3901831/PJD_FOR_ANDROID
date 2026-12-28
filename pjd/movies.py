"""K8。六片分别对照 K1 成品、原件逐帧时间与载荷。只在本机留摘要。"""

import argparse
import csv
import hashlib
import json
import subprocess
import sys
import tarfile
import tempfile
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from pjd.toolchain import wsl_command
from tools import movie_frames

K1 = "04df4fbcdcf6ecc39fbe3b75dc30be502023e622"
MUST = {
    *(f"Hyperbole Song Pack/rom/movie/pv_{n}.usm" for n in (133, 136, 145, 146, 148, 914)),
    "EdenClubMixPack/rom/movie/pv_1298.usm", "EdenVibesPack/rom/movie/pv_1275.usm",
    *(f"X Song Pack/rom/movie/pvstg_{n}.usm" for n in (800, 802, 820)),
}
REJECT = ["Cabra's Song Pack/rom/movie/pv_701.usm", "Cabra's Song Pack/rom/movie/pv_721.usm"]
FIELDS = ("path", "sourceSHA256", "sourceBytes", "index", "info", "outputSHA256", "outputBytes")
LAB = Path("private/lab/K8")
BASELINE = LAB / "k1/baseline.json"


def main():
    # Windows 端读本机配置、挑样本并编译。WSL 端只需 Python 标准库。
    from pjd import config, modkit, song_model

    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--shard", choices=[f"{i}/6" for i in range(1, 7)])
    group.add_argument("--record-k1", action="store_true", help="仅首次使用，从 K1 源码生成本地基准")
    args = parser.parse_args()
    cfg = config.load()
    names = [p for p in song_model.samples(cfg) if p not in song_model.PREVIOUS]
    films = select([p.relative_to(cfg.mods).as_posix() for name in names for p in (cfg.mods / name).rglob("*.usm")])
    if not args.record_k1:
        load_baseline(films)
    kit = build_k1(cfg) if args.record_k1 else modkit.build(cfg, False, True)
    engine = digest(kit)
    version = "/".join((engine, digest(Path(__file__)), digest(Path(movie_frames.__file__))))
    mods = subprocess.check_output(wsl_command(cfg.tools, "wslpath", "-a", cfg.mods.as_posix()),
                                   timeout=8, encoding="utf-8").strip()
    numbers = [int(args.shard[0])] if args.shard else list(range(1, 7))
    run = cfg.logs / "movies" / str(time.time_ns())
    run.mkdir(parents=True)
    request = dict(kit=kit.relative_to(cfg.root).as_posix(), mods=mods, films=films, numbers=numbers, version=version,
                   run=run.relative_to(cfg.root).as_posix(), record=args.record_k1)
    library = cfg.tools["swift"] / "usr/lib/swift/linux"
    command = wsl_command(cfg.tools, "env", f"LD_LIBRARY_PATH={library}", "python3", "-B", "-u", "-m", "pjd.movies",
                          "--worker")
    subprocess.run(command, check=True, input=json.dumps(request).encode())


def measure(kit, mods, films, numbers, version, run, record):
    run = Path(run)
    reference = None if record else json.loads(BASELINE.read_bytes())["movies"]
    (LAB / "checked").mkdir(parents=True, exist_ok=True)
    begin = time.monotonic()
    with ProcessPoolExecutor(max_workers=len(numbers)) as pool:
        jobs = [pool.submit(shard, kit, Path(mods), version, i, films, reference, run) for i in numbers]
        results = [job.result() for job in jobs]
    rows = sorted([row for items, _ in results for row in items], key=lambda row: row["index"])
    report = dict(kernelSHA256=digest(Path(kit)), movies=rows, elapsed=round(time.monotonic() - begin, 3),
                  shardSeconds=[seconds for _, seconds in results])
    if record:
        with BASELINE.open("x", encoding="utf-8") as stream:
            json.dump(dict(commit=K1, **report), stream, ensure_ascii=False, indent=2)
        print(f"K1 基准 {BASELINE}，SHA-256 {digest(BASELINE)}")
    else:
        save(run / "verified.json", dict(baselineSHA256=digest(BASELINE), **report))
    sizes = Counter((r["info"]["codec"], r["info"]["width"], r["info"]["height"]) for r in rows)
    for (codec, width, height), count in sorted(sizes.items()):
        print(f"{codec} {width}×{height} {count} 部")
    frames = sum(r["info"]["frames"] for r in rows)
    peak = max(r["rssKiB"] * 1024 - r["sourceBytes"] for r in rows)
    print(f"{len(rows)} 部 {frames} 帧，RSS 峰值减输入最大 {peak / (1 << 20):.2f} MiB，详见 {run}")


def select(paths):
    if len(paths) != 157 or len(set(paths)) != 157:
        raise ValueError(f"应有 157 部不同的 USM，实际 {len(paths)} 部")
    if missing := MUST.difference(paths):
        raise ValueError(f"缺少必选影片 {sorted(missing)}")
    return sorted([*MUST, *sorted(set(paths) - MUST)[:120 - len(MUST)]])


def load_baseline(films):
    from pjd import modkit

    if not BASELINE.is_file():
        raise ValueError("本机缺 K1 基准，先执行 python -B -m pjd.movies --record-k1")
    doc = json.loads(BASELINE.read_bytes())
    rows = doc["movies"]
    if doc["commit"] != K1 or [r["path"] for r in rows] != films or [r["index"] for r in rows] != list(range(1, 121)):
        raise ValueError("基准的源码版本或 120 部样本名单与当前不符")
    with Path("tests/MovieCases.tsv").open(encoding="utf-8") as stream:
        cases = list(csv.DictReader(stream, delimiter="\t"))
    if (len(cases) != len(modkit.MOVIES) or any(not all(row.values()) for row in cases)
            or {"AndroidMovieTests/" + r["case"] for r in cases} != modkit.MOVIES):
        raise ValueError("影片用例和 MovieCases.tsv 不一致")


def build_k1(cfg):
    if BASELINE.exists():
        raise ValueError("K1 基准已存在，不能覆盖")
    folder = BASELINE.parent
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as name:
        work = Path(name).resolve().relative_to(cfg.root)
        archive = work / "k1.tar"
        subprocess.run(["git", "archive", "--format=tar", f"--output={archive}", K1, "modkit"], check=True)
        with tarfile.open(archive) as tar:
            tar.extractall(work, filter="data")
        command = wsl_command(cfg.tools, cfg.executable("swift"), "build", "--package-path", (work / "modkit").as_posix(),
                              "--scratch-path", (work / "cache").as_posix(), "--product", "pjdmod",
                              "--configuration", "release", "--jobs", "6")
        subprocess.run(command, check=True, timeout=285)
        built = subprocess.check_output([*command, "--show-bin-path"], timeout=10, encoding="utf-8").strip()
        kit = folder / "pjdmod"
        subprocess.run(wsl_command(cfg.tools, "cp", built + "/pjdmod", kit.as_posix()), timeout=10, check=True)
    return kit.resolve()


def save(path, row):
    path.write_text(json.dumps(row, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verified(row, expected, version):
    return row.get("version") == version and all(row.get(k) == expected[k] for k in FIELDS)


def check_memory(row):
    if row["rssKiB"] * 1024 > row["sourceBytes"] + (64 << 20):
        raise ValueError(f"{row['path']} 的峰值内存超过输入加 64 MiB")


def shard(kit, mods, version, number, films, reference, run):
    begin = time.monotonic()
    deadline = begin + 60 if reference else None
    rows, hits = [], 0
    # 逐帧写入不能跨 WSL 挂载点。临时成品只在本次 Linux 工作区，Windows 副本只留逐项证据。
    with tempfile.TemporaryDirectory(prefix="pjdfa-k8-") as folder:
        output = Path(folder) / LAB / "movie.mp4"
        output.parent.mkdir(parents=True)
        for i in range(number - 1, len(films), 6):
            path = films[i]
            source = mods / path
            request = json.dumps(dict(source=f"{mods}/{path}", out=output.as_posix())).encode()
            row = dict(index=i + 1, path=path, sourceBytes=source.stat().st_size, sourceSHA256=digest(source))
            cache = LAB / f"checked/{i+1:03}.json"
            if reference:
                wanted = reference[i]
                if any(wanted[key] != value for key, value in row.items()):
                    raise ValueError(f"{path} 原件与 K1 基准不同")
                if cache.exists() and verified(saved := json.loads(cache.read_bytes()), wanted, version):
                    check_memory(saved)
                    rows.append(saved)
                    hits += 1
                    continue
            call_movie(kit, request, output, row, deadline)
            if reference:
                row["version"] = version
                if not verified(row, wanted, version):
                    raise ValueError(f"{path} 成品或应答与 K1 不同，SHA-256 {row['outputSHA256']}")
                try:
                    proof = movie_frames.compare(source, output)
                except ValueError as error:
                    raise ValueError(f"{path} {error}") from error
                if any(proof[key] != value for key, value in row["info"].items()):
                    raise ValueError(f"{path} 逐帧核对与内核应答不符")
                row.update(fps=proof["fps"], duration=proof["duration"])
                check_memory(row)
                save(cache, row)
            output.unlink()
            rows.append(row)
        if reference and number <= len(REJECT):
            rejected(kit, mods, REJECT[number - 1], output, deadline, run)
    elapsed = time.monotonic() - begin
    if reference and elapsed > 60:
        raise ValueError(f"第 {number}/6 片超过 60 秒，实际 {elapsed:.3f} 秒")
    save(run / f"{number}.json", dict(elapsed=elapsed, hits=hits, movies=rows))
    print(f"第 {number}/6 片 {len(rows)} 部，复用 {hits} 部，{elapsed:.3f} 秒", flush=True)
    return rows, round(elapsed, 3)


def call_movie(kit, request, output, row, deadline):
    start = time.monotonic()
    command = ["time", "-f", "%M", kit, "device-movie"]
    response = subprocess.run(command, input=request, timeout=max(0, deadline - start) if deadline else 60,
                              capture_output=True)
    if response.returncode:
        raise ValueError(f"{row['path']} 内核拒收，{response.stderr.decode()}")
    info = json.loads(response.stdout)
    row.update(info=info, codec=info["codec"], outputBytes=output.stat().st_size, outputSHA256=digest(output),
               rssKiB=int(response.stderr), elapsed=round(time.monotonic() - start, 3))


def rejected(kit, mods, path, output, deadline, run):
    request = json.dumps(dict(source=f"{mods}/{path}", out=output.as_posix())).encode()
    response = subprocess.run([kit, "device-movie"], input=request,
                              timeout=max(0, deadline - time.monotonic()), capture_output=True)
    reason = response.stderr.decode().strip()
    if response.returncode != 1 or reason != "画面编码是 MPEG-1，只能放 VP9 和 H.264" or output.exists():
        raise ValueError(f"{path} 拒收结果不符，退出码 {response.returncode}，{reason}")
    save(run / (Path(path).stem + ".json"), dict(path=path, sourceSHA256=digest(mods / path), reason=reason))
    print(f"{path} 拒收且无输出，{reason}", flush=True)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    if sys.argv[1:] == ["--worker"]:
        measure(**json.load(sys.stdin))
    else:
        main()
