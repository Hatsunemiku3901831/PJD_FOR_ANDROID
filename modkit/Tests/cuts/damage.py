"""按库格式独立计算实物引用，损坏由 Python 直接改字节。"""

from pathlib import Path
import hashlib
import json
import shutil


def failures(check, root):
    check.prepare(root, "disable")
    check.command(root, "apply")
    mods = root / "mods"
    light = next(p for p in check.command(root, "list")["packs"] if p["name"] == "Light")
    source = Path("files") / light["input"] / "data/rom/light_param/a.txt"
    result = Path(check.read(mods / "current")["result"])
    names = result.parent / "tables/names.tsv"
    cache_path = next(p for p in check.read(mods / result)["files"] if p.startswith("../../cache/"))
    cache = (mods / result.parent / cache_path).resolve().relative_to(mods)
    cases = [
        ("缺结果", result, None, "MOD 结果不完整，重新应用就好"),
        ("坏结果", result, b"{", "MOD 结果不完整，重新应用就好"),
        ("缺表", names, None, "MOD 结果不完整，重新应用就好"),
        ("缺转换件", cache, None, "MOD 结果不完整，重新应用就好"),
        ("截短转换件", cache, b"", "MOD 结果不完整，重新应用就好"),
        ("坏指针", Path("current"), b"{", "MOD 结果不完整，重新应用就好"),
        ("截短", source, b"", "《Light》的文件不完整，请重新导入"),
        ("缺件", source, None, "《Light》的文件不完整，请重新导入"),
        ("缺库", Path("library.json"), None, "MOD 库读不出来，请重新导入 MOD。成绩不受影响"),
        ("坏库", Path("library.json"), b"{", "MOD 库读不出来，请重新导入 MOD。成绩不受影响"),
        ("格式", Path("library.json"), b'{"format":"pjdfa-library/9"}', "版本更新了，请重新导入 MOD。成绩不受影响"),
        ("坏登记", Path("ledger.json"), b"[", "ledger.json"),
        ("缺登记", Path("ledger.json"), None, "ledger.json"),
    ]
    seed = root / "source"
    shutil.copytree(mods, seed)
    for label, name, value, message in cases:
        shutil.rmtree(mods)
        shutil.copytree(seed, mods)
        (mods / "tmp/keep").write_bytes(b"orphan")
        path = mods / name
        if value is None:
            path.unlink()
        else:
            path.write_bytes(value)
        before = check.snapshot(mods)
        reply = check.command(root, "open")
        assert any(message in m for m in reply["messages"]), (label, reply)
        if name == source:
            assert reply["state"] == "ready" and reply["unavailable"] == [light["id"]], reply
            assert check.read(mods / reply["result"])["packs"] == [check.SONG]
            assert check.digest(mods / "mods.json") == before["mods.json"]
            assert check.digest(mods / "ledger.json") == before["ledger.json"]
            assert check.command(root, "open") == reply
            continue
        assert reply["state"] == "base" and reply["result"] is None
        if name.name in ("ledger.json", "library.json"):
            check.command(root, "import", failure=True, source=str(root / "Sample"))
            check.command(root, "apply", failure=True)
            check.command(root, "disable", failure=True, id=light["id"])
        check.compare(check.snapshot(mods), before, label)
        if name.name not in ("ledger.json", "library.json"):
            check.command(root, "apply")
            assert check.command(root, "open")["state"] == "ready"
    print(f"逐件破坏 {len(cases)} 项通过", flush=True)


def references(check, mods):
    expected = {"library.json", "ledger.json", "mods.json", "current"}
    plans = check.read(mods / "mods.json")["plans"]
    ids = set(check.read(mods / "library.json")["packs"])
    assert all(set(row["order"]) == ids for row in plans)
    for pack in ids:
        name = f"Packs/{pack}/pack.json"
        expected.add(name)
        key = check.read(mods / name)["input"]
        index = f"files/{key}/index.json"
        expected.add(index)
        doc = check.read(mods / index)
        if doc.get("format") == "pjdfa-update/1":
            entries = list(doc["files"].items()) + [(r["path"], r["file"]) for r in doc["inherited"]]
        else:
            entries = doc.items()
        for original, row in entries:
            path = f"files/{row.get('from', key)}/data/{original}"
            assert check.digest(mods / path) == row["sha256"]
            assert (mods / path).stat().st_size == row["bytes"]
            expected.add(path)
    current = check.read(mods / "current")
    result = mods / current["result"]
    expected.add(current["result"])
    for path, size in check.read(result)["files"].items():
        file = (result.parent / path).resolve()
        expected.add(file.relative_to(mods).as_posix())
        assert file.is_file() and file.stat().st_size == size, file
    for path in (mods / "cache" / current["cache"]).rglob("*"):
        if path.is_file():
            expected.add(path.relative_to(mods).as_posix())
    return expected


def clean(check, root):
    check.prepare(root, "base")
    mods = root / "mods"
    movie = "rom/movie/pv_101.usm"
    source = root / "Sample" / movie
    source.parent.mkdir()
    shutil.copyfile(Path(check.FIXTURE) / "sample.usm", source)
    first = check.receive(root, root / "Sample")
    lamp = check.receive(root, check.pack(root, "Light", "a.txt", "旧结果"))
    old = check.command(root, "apply")["result"]
    actual = mods / "files" / first["input"] / "data" / movie
    assert check.digest(actual) != check.digest(source)
    check.command(root, "plan-copy", name="第二套")
    patch = root / "patch"
    patch.mkdir()
    shutil.copyfile(root / "Sample/config.toml", patch / "config.toml")
    (patch / "new.txt").write_bytes(b"note")
    changed = check.receive(root, patch)
    assert first["input"] != changed["input"] and first["id"] == changed["id"]
    # 0721。独立计算补丁原始清单的摘要。它只标识重导，实际存放依据合成后的 input 和 from。
    index = {p.name: {"bytes": p.stat().st_size, "sha256": check.digest(p)} for p in patch.iterdir()}
    canonical = json.dumps(index, sort_keys=True, separators=(",", ":")).encode()
    raw = hashlib.sha256(canonical).hexdigest()
    assert changed["inputs"] == {"accepted": 1, "hashes": [raw]} and changed["updateRule"] == "U05"
    assert raw not in (changed["input"], first["input"])
    orphan = mods / "files" / raw
    assert not orphan.exists(), "原始补丁不应有独立存放目录"
    opened = check.command(root, "open")
    assert opened["result"] == old and not opened["messages"] and not opened["unavailable"]
    assert actual.relative_to(mods).as_posix() in references(check, mods)
    assert any((mods / old).parent.joinpath(name).resolve() == actual
               for name in check.read(mods / old)["files"]), "影片必须同时被旧结果和新包引用"
    check.command(root, "disable", id=first["id"])
    check.command(root, "delete", id=lamp["id"])
    other = check.receive(root, check.pack(root, "Other", "B.txt", "另一个方案"))
    off = check.receive(root, check.pack(root, "Off", "a.txt", "停用"))
    check.command(root, "disable", id=off["id"])
    check.command(root, "plan-switch", name="默认")
    packs = {p["id"]: p for p in check.command(root, "list")["packs"]}
    assert not packs[other["id"]]["enabled"] and not packs[off["id"]]["enabled"]
    for path in ("files/orphan/data/a", "cache/orphan/b", "tmp/abandoned/in", "applied/901/result.json",
                 f"files/{first['input']}/data/other.mp4"):
        target = mods / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"unused")
    # 再造一个同名但无任何实物引用的目录，连内容与索引都有效，仍应清掉。
    shutil.copytree(patch, orphan / "data")
    (orphan / "index.json").write_bytes(canonical + b"\n")
    before = check.snapshot(mods)
    expected = references(check, mods)
    assert expected < before.keys()
    for flags in (dict(mounted=["901"]), dict(busy=True)):
        assert check.command(root, "open", **flags)["state"] == "busy"
        check.compare(check.snapshot(mods), before, "使用时不清理")
    check.command(root, "list")
    check.compare(check.snapshot(mods), before, "列表不清理")
    reply = check.command(root, "open")
    assert reply["result"] == old and not reply["messages"], reply
    after = check.snapshot(mods)
    check.compare(after, {p: before[p] for p in expected}, "按引用清理")
    assert expected == references(check, mods)
    assert not orphan.exists(), "清理错误地把 inputs.hashes 当成了引用"
    assert check.command(root, "open") == reply
    again = check.command(root, "import", source=str(patch), imported="原始摘要目录清理后")["packs"][0]
    assert again["input"] == changed["input"] and again["inputs"] == changed["inputs"]
    assert again["updateRule"] == "U05" and not orphan.exists()
    assert expected == references(check, mods)
    check.compare(check.snapshot(mods), after, "清理后重导")
    print(f"原始摘要 {raw[:12]} 无目录可开库，同名孤儿清理后重导不变", flush=True)
    print(f"清理 {len(before)} → {len(after)} 个文件，旧挂载、共用影片、停用和跨方案实物均可读", flush=True)

def reuse(check, root):
    check.prepare(root, "disable")
    check.command(root, "apply")
    mods = root / "mods"
    sample = root / "Sample"
    before = check.snapshot(mods)
    live = references(check, mods)
    inodes = {f: (mods / f).stat().st_ino for f in live if f.startswith("files/")}
    events = check.command(root, "import", cut=0, source=str(sample))
    check.compare(check.snapshot(mods), before, "相同包重导")
    for n in range(1, len(events) + 1):
        check.command(root, "import", cut=n, source=str(sample))
        # 先检查运行中游戏实际会打开的文件，再重开工作进程。
        assert live == references(check, mods)
        assert all((mods / f).stat().st_ino == i for f, i in inodes.items())
        check.verify(root, "reuse")
        check.compare(check.snapshot(mods), before, ("重导", n))

    # 缺失、截短与相同长度的内容损坏各一份。其余正确原件不能被替换。
    source = check.read(mods / "Packs" / check.SONG / "pack.json")
    data = mods / "files" / source["input"] / "data"
    broken = [data / name for name in ("config.toml", "rom/mod_pv_db.txt", "rom/2d/spr_sel_pvtmb.farc")]
    broken[0].unlink()
    broken[1].write_bytes(b"x")
    damaged = bytearray(broken[2].read_bytes())
    damaged[-1] ^= 1
    broken[2].write_bytes(damaged)
    check.receive(root, sample)
    check.compare(check.snapshot(mods), before, "补缺修坏")
    assert all((mods / f).stat().st_ino == i for f, i in inodes.items() if mods / f not in broken)
    print(f"同包重导 {len(events)} 处中断，重开前可读，补缺修坏三件通过", flush=True)
    return len(events)
