"""代表包回归的八份自制输入。独立期望见 tests/PackBad.tsv。"""

import base64
import csv
import json
import re
import subprocess
import tempfile
from collections import Counter
from pathlib import Path
from zipfile import ZipFile, ZipInfo

from pjd.device_cases import words
from pjd.manifest import digest
from pjd.scenes import wsl_path
from pjd.toolchain import wsl_command
from pjd.work_verify import require

CASES = ("truncated", "encrypted", "nested", "dll", "missing", "duplicate", "overflow", "space")
# 与 DeviceFixtureTests 一样，单个自制音符，一秒结束。
CHART = words(0x14050921, 1, 0, 25, 67, 1, 68, 1, 58, 1200, 6, 1, 120001, 86000, 0, 220000, 500, 0, 1, 100000, 32, 0)


def run(cfg, executable, base, logs):
    logs.mkdir(parents=True, exist_ok=True)
    with (cfg.root / "tests/PackBad.tsv").open(encoding="utf-8") as file:
        cases = list(csv.DictReader(file, delimiter="\t"))
    require(tuple(row["case"] for row in cases) == CASES, "坏包和边界用例未逐行登记")
    root = wsl_path(cfg, base)
    result = {}
    with tempfile.TemporaryDirectory(dir=cfg.build) as temporary:
        for row in cases:
            case = row["case"]
            folder = Path(temporary) / case
            result[case] = exercise(cfg, executable, root, logs, folder, row)
    with (logs / "bad.tsv").open("w", encoding="utf-8", newline="") as file:
        output = csv.writer(file, delimiter="\t", lineterminator="\n")
        output.writerow(["case", *result[CASES[0]]])
        for name, item in result.items():
            output.writerow([name, *item.values()])
    return result


def fixture(cfg, file, name):
    # 直接用现有自制样本的字节，不再拷一份音频或压缩包进仓库。
    source = cfg.root / "modkit/Tests/PJDModKitTests" / file
    text = source.read_text(encoding="utf-8")
    body = text.split('let ' + name + ' = Data(base64Encoded: """', 1)[1].split('"""', 1)[0]
    return base64.b64decode("".join(body.split()), validate=True)


def song(pv, missing):
    audio = "absent" if missing else "test"
    values = ("song_name=甲", "song_name_reading=A", "bpm=120", "date=20261201",
              f"song_file_name=rom/sound/song/{audio}.ogg", "difficulty.easy.length=1",
              "difficulty.easy.0.edition=0", "difficulty.easy.0.level=PV_LV_01_0",
              "difficulty.easy.0.version=1", "difficulty.easy.0.script_format=0x14050921",
              "difficulty.easy.0.script_file_name=rom/script/test.dsc")
    return "".join(f"pv_{pv}.{entry}\n" for entry in values)


def make(cfg, folder, case):
    if case == "encrypted":
        path = folder / "encrypted.7z"
        path.write_bytes(fixture(cfg, "ArchiveTests.swift", "encrypted"))
        return path
    path = folder / (case + ".zip")
    audio = fixture(cfg, "MediaTests.swift", "sine")
    numbers = {"overflow": range(20585, 19999, -1), "missing": (20000, 20001), "space": (20002,)}
    rows = "".join(song(n, case == "missing" and n == 20000) for n in numbers.get(case, (20000,)))
    packs = {"duplicate": ["01/", "02/"], "nested": ["Outer/Full/"]}
    with ZipFile(path, "w") as archive:
        if case == "nested":
            archive.writestr(ZipInfo("Outer/config.toml"), 'name="空壳"\n')
        for prefix, name in zip(packs.get(case, [""]), ("甲", "乙")):
            config = f'name="{name}"\ninclude=["."]\n'
            if case == "dll":
                config += 'dll=[""]\n'
            archive.writestr(ZipInfo(prefix + "config.toml"), config)
            archive.writestr(ZipInfo(prefix + "rom/mod_pv_db.txt"), rows)
            archive.writestr(ZipInfo(prefix + "rom/script/test.dsc"), CHART)
            archive.writestr(ZipInfo(prefix + "rom/sound/song/test.ogg"), audio)
    if case == "truncated":
        with path.open("r+b") as file:
            file.truncate(path.stat().st_size // 2)
    return path


def exercise(cfg, executable, base, logs, folder, row):
    case = row["case"]
    mods = folder / "mods"
    media = folder / "media"
    mods.mkdir(parents=True)
    media.mkdir()
    metrics = []
    paths = dict(base=base, mods=mods.relative_to(cfg.root).as_posix(), media=media.relative_to(cfg.root).as_posix())

    def call(tag, op, **args):
        timing = folder / "time"
        cmd = wsl_command(cfg.tools, "/usr/bin/time", "-f", "%e %M", "-o", timing.relative_to(cfg.root).as_posix(),
                          executable, "call", op)
        body = json.dumps(dict(paths, **args)).encode()
        run = subprocess.run(cmd, cwd=cfg.root, input=body, timeout=60, capture_output=True)
        (logs / f"bad-{case}-{tag}.json").write_bytes(run.stdout)
        require(run.returncode == 0, f"{case} {op} 退出码 {run.returncode}，{run.stderr.decode('utf-8', 'replace')[:256]}")
        seconds, peak = timing.read_text("ascii").split()
        require(0 < int(peak) <= 512 * 1024, f"{case} 单进程峰值 {peak} KiB 不合要求")
        metrics.append((float(seconds), int(peak)))
        return json.loads(run.stdout)

    def load(name, available):
        source = make(cfg, folder, name).relative_to(cfg.root).as_posix()
        return call(name, "device-import", source=source, available=available, imported="2026-12-29T00:00:00Z")

    def files():
        return {file.relative_to(mods): digest(file) for file in mods.rglob("*") if file.is_file()}

    if case == "space":
        initial = load("dll", 1 << 30)
        require(initial["ok"]["packs"][0]["result"] == "imported", "空间反例的原库未就绪")
    before = files()
    response = load(case, 0 if case == "space" else 1 << 30)
    after = files()
    if case == "space":
        error = response.get("error", {})
        with ZipFile(folder / "space.zip") as archive:
            needed = sum(item.file_size for item in archive.infolist())
        expected = f"{row['detail']}，需要 {needed} 字节，可用 0 字节"
        require(error == {"code": "space", "message": expected}, f"空间预估或可用量不符，{error}")
        require(before and before == after, "空间不足时改写了原库")
    else:
        require("ok" in response, f"{case} 调用失败，{response.get('error')}")
        check(cfg, row, response["ok"], before == after)
    if case == "overflow":
        listing = call("list", "device-list")["ok"]
        songs = response["ok"]["packs"][0]["songs"]
        require(listing["shortage"] == 1 and listing["deferred"] == [songs[-1]["id"]], "重开后待用歌曲不符")
        require(listing["packs"][0]["songs"] == songs, "重开后歌单与收包回执不同")
    return dict(seconds=round(sum(s for s, _ in metrics), 3), peak_kib=max(k for _, k in metrics),
                files=len(after), bytes=sum((mods / name).stat().st_size for name in after))


def check(cfg, row, result, unchanged):
    case, detail = row["case"], row["detail"]
    packs = result["packs"]
    require(len(packs) == int(row["packs"]) and all(p["result"] == "imported" for p in packs),
            f"{case} 收下的包数不符，{result.get('rejected')}")
    archive = case + (".7z" if case == "encrypted" else ".zip")
    require(result["source"] == archive, f"{case} 没有点名输入")
    if not packs:
        require(unchanged and detail in (result["rejected"] or ""), f"{case} 未按原因拒收或改动原库")
        return
    songs = [song for pack in packs for song in pack["songs"]]
    numbers = {"missing": [20000, 20001], "duplicate": [20000, 20000], "overflow": list(range(20000, 20586))}
    require([s["original"] for s in songs] == numbers.get(case, [20000]), f"{case} 原号不符")
    notes = result["notes"] + [note for p in packs for note in p["notes"]]
    messages = notes + [s["reason"] for s in songs if s.get("reason")]
    for message in messages:
        require("其他原因" not in message and re.search("[一-鿿]", message), f"{case} 提示不具体或非中文，{message}")
    counts = Counter(s["status"] for s in songs)
    expected = Counter({name: int(row[name]) for name in ("ok", "rejected", "covered", "deferred")})
    require(counts == expected, f"{case} 各状态数量不符，实际 {counts}，期望 {expected}")
    require(all((s.get("slot") is not None) == (s["status"] == "ok") for s in songs), f"{case} 发号对象不符")
    if case == "nested":
        require(packs[0]["folder"] == "Outer/Full" and any(detail in s for s in result["notes"]), "未跳过外层空壳")
    elif case == "dll":
        require(not any(re.search(r"插件|dll", note, re.I) for note in notes), f"空声明误报插件，{notes}")
    elif case == "duplicate":
        require([p["name"] for p in packs] == ["甲", "乙"] and songs[1].get("winner") == packs[0]["id"]
                and detail in songs[1]["reason"], "同号下包没有指出实际胜者")
    elif case == "missing":
        require(songs[0]["status"] == "rejected" and detail in songs[0]["reason"]
                and "absent.ogg" in songs[0]["reason"], "缺主音轨未点名歌曲和文件")
    elif case == "overflow":
        pool = json.loads((cfg.profile / "modkit.json").read_bytes())["pools"]["SONG"]
        used = {n for low, high in pool["occupied"] for n in range(low, high + 1)}
        with (cfg.root / "profiles" / cfg.profile.name / "eden144.tsv").open(encoding="utf-8-sig") as file:
            fixed = {int(r["slot"]) for r in csv.DictReader(file, delimiter="\t")}
        slots = set(range(pool["min"], pool["max"] + 1)) - used - set(pool["reserved"]) - fixed
        assigned = {s["slot"] for s in songs if s["status"] == "ok"}
        require(slots == assigned and songs[-1]["status"] == "deferred" and detail in songs[-1]["reason"],
                "普通号池或最后一首待用歌不符")
