"""按库格式独立计算实物引用，损坏由 Python 直接改字节。"""

from pathlib import Path
import hashlib
import json
import shutil

import recovery as cases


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
    conversion = Path("cache") / check.read(mods / "current")["cache"]
    stored = conversion / "Packs" / check.SONG / "pack.json"
    bad_sizes = check.read(mods / result)
    bad_sizes["files"][cache_path] = "x"
    incomplete = check.read(mods / conversion / "selection.json")
    del incomplete["packs"][0]["songs"]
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
        ("缺转换记录", stored, None, "MOD 结果不完整，重新应用就好"),
        ("坏转换记录", stored, b"{", "MOD 结果不完整，重新应用就好"),
        ("缺转换索引", conversion / "selection.json", None, "MOD 结果不完整，重新应用就好"),
        ("转换长度非整数", result, json.dumps(bad_sizes).encode(), "MOD 结果不完整，重新应用就好"),
        ("选择漏歌", conversion / "selection.json", json.dumps(incomplete).encode(), "MOD 结果不完整，重新应用就好"),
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
            opened = check.command(root, "open")
            assert opened["state"] == "ready"
            assert check.read(mods / opened["result"])["packs"] == [check.SONG, light["id"]]
            assert (mods / opened["result"]).parent.joinpath("tables/roster.tsv").stat().st_size
    print(f"逐件破坏 {len(cases)} 项通过", flush=True)
    for kind, change in RECORDS:
        record_case(check, root / (kind + change), kind, change)
    print(f"包记录与选择 {len(RECORDS)} 组通过", flush=True)


CHANGES = ("缺状态", "换状态", "缺路径", "改标题", "缺摘要")
RECORDS = [("对照", "不改"), ("选择", "再截短")] + [
    (kind, change) for kind in ("库内", "选择") for change in CHANGES
]


def record_case(check, root, kind, change):
    root.mkdir()
    check.prepare(root, "disable")
    mods = root / "mods"
    check.command(root, "apply")
    sample, light = check.command(root, "list")["packs"]
    ids = [check.SONG, light["id"]]
    assert sample["id"] == check.SONG and light["name"] == "Light"
    if kind == "对照":
        before = check.snapshot(mods)
        for i in range(2):
            opened = check.command(root, "open")
            assert opened["state"] == "ready" and not opened["messages"]
            assert check.command(root, "list")["packs"] == [sample, light]
            if i == 0:
                assert check.receive(root, root / "Sample")["result"] == "updated"
            check.compare(check.snapshot(mods), before, "健康记录原样重导")
        return

    index = int(change == "缺路径")
    owner = ids[index]
    where = mods / "Packs" / owner / "pack.json"
    if kind == "选择":
        where = mods / "cache" / check.read(mods / "current")["cache"] / "selection.json"
    else:
        # 在健康副本里手动停用同一个包，另行生成映射、歌单和输出。
        copy = root / "对照"
        for name in ("mods", "base", "media"):
            shutil.copytree(root / name, copy / name)
        check.command(copy, "disable", id=owner)
        control = copy / "mods" / check.command(copy, "apply")["result"]
    doc = check.read(where)
    row = doc["packs"][index] if kind == "选择" else doc
    assert row["id"] == owner
    if change == "缺摘要":
        assert "sha256" in doc, "此版没有自身摘要，无法另造缺摘要样本"
        del doc["sha256"]
    elif change == "缺路径":
        del row["resources"][0]["path"]
    else:
        song = row["songs"][0]
        assert song["status"] == "ok" and song["title"] == "甲"
        if change == "换状态":
            song["status"] = "rejected"
        elif change == "改标题":
            song["title"] = "乙"
        else:
            del song["status"]
    where.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    if change == "再截短":
        (mods / "files" / light["input"] / "data" / cases.LIGHT).write_bytes(b"")
    (mods / "tmp/不能清理").write_bytes(b"orphan")
    before = check.snapshot(mods)
    if kind == "库内":
        isolate(check, root, owner, ids[1 - index], before, control)
    else:
        opened = check.command(root, "open")
        assert opened["state"] == "base" and opened["result"] is None, (change, opened)
        assert any("MOD 结果不完整，重新应用就好" in m for m in opened["messages"])
        check.compare(check.snapshot(mods), before, change)
        if change == "再截短":
            assert check.receive(root, root / "Light")["result"] == "updated"

    check.command(root, "apply")
    opened = check.command(root, "open")
    assert opened["state"] == "ready" and not opened["messages"] and not opened["unavailable"]
    result = mods / opened["result"]
    assert check.read(result)["packs"] == ids
    assert cases.roster(result) == [["983", check.SONG + "-101/pv-101", check.REVISION, "0"]]
    repaired = check.read(where)
    expected = repaired.pop("sha256")
    encoded = json.dumps(repaired, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    assert hashlib.sha256(encoded).hexdigest() == expected
    fixed = repaired["packs"][index] if kind == "选择" else repaired
    original = (sample, light)[index]
    if index:
        assert fixed["resources"][0]["path"] == original["resources"][0]["path"]
    else:
        assert fixed["songs"][0]["status"] == "ok" and fixed["songs"][0]["title"] == "甲"
    for name in ("ledger.json", "mods.json", "library.json"):
        assert check.digest(mods / name) == before[name], (change, name)


def isolate(check, root, owner, healthy, before, control):
    mods = root / "mods"
    title = "Sample" if owner == check.SONG else "Light"
    opened = check.command(root, "open")
    assert opened["state"] == "ready" and opened["unavailable"] == [owner], opened
    assert any(f"《{title}》" in m and "pack.json" in m for m in opened["messages"])
    result = mods / opened["result"]
    assert check.read(result)["packs"] == [healthy]
    cases.comparison(check, result, control)
    after = check.snapshot(mods)
    for name in before:
        if name != "current" and not name.startswith(("cache/", "applied/")):
            assert after.get(name) == before[name], name
    assert check.command(root, "open") == opened
    packs = check.command(root, "list")["packs"]
    assert "pack.json" in next(p for p in packs if p["id"] == owner)["reason"]
    check.command(root, "apply", failure=True)
    check.compare(check.snapshot(mods), after, "再开库、列包与主动应用失败")
    updated = check.receive(root, root / title)
    assert updated["id"] == owner and updated["result"] == "updated"
    clean = check.command(root, "open")
    assert clean["state"] == "ready" and not clean["messages"] and not clean["unavailable"]
    for name in ("ledger.json", "mods.json", "library.json"):
        assert check.digest(mods / name) == before[name], name


def references(check, mods):
    expected = {"library.json", "ledger.json", "mods.json", "current"}
    plans = check.read(mods / "mods.json")["plans"]
    ids = set(check.read(mods / "library.json")["packs"])
    assert all(set(row["order"]) == ids for row in plans)
    current = check.read(mods / "current")
    result = mods / current["result"]
    selected = check.read(mods / "cache" / current["cache"] / "selection.json")
    assert [row["id"] for row in selected["packs"]] == check.read(result)["packs"]
    for pack, sha in selected["converted"].items():
        converted = mods / "cache" / current["cache"] / "Packs" / pack / "pack.json"
        if sha is not None:
            assert check.digest(converted) == sha
        else:
            assert not converted.exists()
    inputs = {row["input"] for row in selected["packs"]}
    for pack in ids:
        name = f"Packs/{pack}/pack.json"
        expected.add(name)
        inputs.add(check.read(mods / name)["input"])
    for key in inputs:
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
    expected.add(current["result"])
    doc = check.read(result)
    # 独立读路径表，不能只拿被测清单当作引用期望。两个游戏路径可以共用同一实物。
    sizes = {name: (result.parent / name).stat().st_size for name in doc["tables"]}
    if doc["packs"]:
        table = result.parent / "files.map"
        sizes[table.name] = table.stat().st_size
        previous = b""
        for line in table.read_bytes().splitlines(keepends=True):
            game, physical, number = line.removesuffix(b"\n").split(b"\t")
            assert line.endswith(b"\n") and previous < game and game.startswith(b"/")
            previous = game
            path = physical.decode()
            assert number.isdigit() and int(number) == (result.parent / path).stat().st_size
            sizes[path] = int(number)
    assert sizes == doc["files"]
    for path, size in sizes.items():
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
    extra = mods / "Packs/孤儿/pack.json"
    extra.parent.mkdir()
    shutil.copyfile(mods / "Packs" / first["id"] / "pack.json", extra)
    before = check.snapshot(mods)
    expected = references(check, mods)
    assert expected < before.keys()
    assert (len(before), len(expected)) == cases.clean_counts(), (len(before), len(expected))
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
    assert (len(before), len(after)) == cases.clean_counts(), (len(before), len(after))
    assert not extra.parent.exists(), "无引用的包记录应连同目录清掉"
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


def recovery(check, root):
    check.prepare(root, "disable")
    mods = root / "mods"
    light = next(p for p in check.command(root, "list")["packs"] if p["name"] == "Light")
    lamp = light["id"]
    old = Path(check.command(root, "apply")["result"])
    original = check.read(mods / old)
    target = f"../../files/{light['input']}/data/rom/light_param/a.txt"
    record = Path("Packs") / lamp / "pack.json"
    source = (mods / old.parent / target).resolve()
    sample = Path("Packs") / check.SONG / "pack.json"
    first = check.read(mods / sample)["input"]
    old_song = check.snapshot(mods / old.parent / "out")
    old_tables = check.snapshot(mods / old.parent / "tables")
    seed = root / "seed"
    shutil.copytree(mods, seed)
    bad_map = ("遗漏", "换目标", "错大小", "乱序", "多项", "截行")
    bad_pack = ("缺记录", "坏记录", "停用健康包", "停用坏包", "换序", "删除未应用", "更新未应用", "新增未应用")
    for label in bad_map + bad_pack:
        shutil.rmtree(mods)
        shutil.copytree(seed, mods)
        result = mods / old
        table = result.parent / "files.map"
        rows = table.read_bytes()
        assert target.encode() in rows
        if label in bad_map:
            check.command(root, "delete", id=lamp)
            doc = check.read(result)
            if label == "遗漏":
                del doc["files"][target]
            elif label == "多项":
                doc["files"][target.replace("rom/light_param/a.txt", "config.toml")] = (root / "Light/config.toml").stat().st_size
            elif label == "换目标":
                table.write_bytes(rows.replace(target.encode(), target.replace("/a.txt", "/b.txt").encode()))
            elif label == "错大小":
                table.write_bytes(rows.replace(target.encode() + b"\t3\n", target.encode() + b"\t4\n"))
            elif label == "乱序":
                table.write_bytes(b"".join(reversed(rows.splitlines(keepends=True))))
            elif label == "截行":
                table.write_bytes(rows[:-1])
                doc["files"][table.name] -= 1
            if doc != original:
                result.write_text(json.dumps(doc))
            else:
                assert table.read_bytes() != rows
            before = check.snapshot(mods)
            reply = check.command(root, "open")
            assert reply["state"] == "base" and reply["result"] is None, (label, reply)
            assert any("MOD 结果不完整，重新应用就好" in m for m in reply["messages"]), reply
            check.compare(check.snapshot(mods), before, label)
            assert source.exists()
            check.command(root, "apply")
            assert check.command(root, "open")["state"] == "ready"
            assert not source.exists()
            continue

        if label == "停用健康包":
            check.command(root, "disable", id=check.SONG)
        if label == "停用坏包":
            check.command(root, "disable", id=lamp)
        if label == "换序":
            check.command(root, "order", order=[lamp, check.SONG])
        if label == "删除未应用":
            check.command(root, "delete", id=check.SONG)
        if label == "更新未应用":
            changed = root / "changed"
            shutil.copytree(root / "Sample", changed)
            song = changed / "rom/mod_pv_db.txt"
            song.write_text(song.read_text().replace("song_name=甲", "song_name=乙"))
            newer = check.receive(root, changed)
            assert newer["id"] == check.SONG and newer["input"] != first and newer["songs"][0]["title"] == "乙"
        if label == "新增未应用":
            check.command(root, "plan-copy", name="未应用")
            check.receive(root, check.pack(root, "Extra", "b.txt", "乙"))
        if label not in ("缺记录", "坏记录"):
            assert check.command(root, "list")["pending"]
            assert check.command(root, "open")["result"] == old.as_posix(), label
            references(check, mods)
            if label in ("删除未应用", "更新未应用"):
                # 0910。前次应用的整组包都是重合所需的输入，直至玩家应用新选择。
                for path in ("index.json", "data/config.toml", "data/rom/mod_pv_db.txt"):
                    assert (mods / "files" / first / path).is_file()
            source.write_bytes(b"")
        elif label == "缺记录":
            (mods / record).unlink()
        else:
            (mods / record).write_bytes(b"{")
        (mods / "tmp/不能清理").write_bytes(b"orphan")
        before = check.snapshot(mods)
        reply = check.command(root, "open")
        assert reply["state"] == "ready" and reply["unavailable"] == [lamp], (label, reply)
        warning = "pack.json" if label in ("缺记录", "坏记录") else "a.txt"
        assert any("《Light》的文件不完整，请重新导入" in m and warning in m for m in reply["messages"]), reply
        active = mods / reply["result"]
        assert check.read(active)["packs"] == [check.SONG], (label, reply)
        check.compare(check.snapshot(active.parent / "out"), old_song, label)
        check.compare(check.snapshot(active.parent / "tables"), old_tables, label)
        assert all((active.parent / path).stat().st_size == size for path, size in check.read(active)["files"].items())
        after = check.snapshot(mods)
        for path in before:
            if path != "current" and not path.startswith(("applied/", "cache/")):
                assert after.get(path) == before[path], (label, path)
        assert check.command(root, "open") == reply
        check.compare(check.snapshot(mods), after, (label, "再次开库"))
        listing = check.command(root, "list")
        assert listing["pending"] == (label not in ("停用坏包", "缺记录", "坏记录")), label
        assert lamp in [p["id"] for p in listing["packs"]]
        if label in ("缺记录", "坏记录"):
            assert "pack.json" in next(p for p in listing["packs"] if p["id"] == lamp)["reason"]
        if label != "停用坏包":
            check.command(root, "apply", failure=True)
            check.compare(check.snapshot(mods), after, (label, "主动应用失败"))
        fixed = check.receive(root, root / "Light")
        assert fixed["result"] == "updated" and fixed["id"] == lamp and fixed["input"] == light["input"]
        assert fixed["enabled"] == (label != "停用坏包")
        assert check.digest(source) == check.digest(root / "Light/rom/light_param/a.txt")
        assert check.read(mods / record)["id"] == lamp
        for path in ("library.json", "ledger.json", "mods.json", sample.as_posix()):
            assert check.snapshot(mods).get(path) == before.get(path), (label, path)
        opened = check.command(root, "open")
        assert opened["result"] == reply["result"] and not opened["unavailable"] and not opened["messages"]
        assert check.command(root, "list")["pending"] == (label != "停用坏包"), label
        check.command(root, "apply")
        opened = check.command(root, "open")
        rows = [p for p in check.command(root, "list")["packs"] if p["enabled"]]
        assert check.read(mods / opened["result"])["packs"] == [p["id"] for p in rows]
        assert not check.command(root, "list")["pending"]
        references(check, mods)
        if label in ("删除未应用", "更新未应用"):
            assert not (mods / "files" / first).exists()
    print(f"映射与清单 {len(bad_map)} 项、坏包隔离与重导 {len(bad_pack)} 项逐件通过", flush=True)


def combined(check, root):
    check.prepare(root, "base")
    mods = root / "mods"
    movie = root / "Sample/rom/movie/pv_101.usm"
    movie.parent.mkdir()
    shutil.copyfile(Path(check.FIXTURE) / "sample.usm", movie)
    first = check.receive(root, root / "Sample")
    lamp = check.receive(root, check.pack(root, "Light", "a.txt", "甲"))
    patch = root / "patch"
    patch.mkdir()
    shutil.copyfile(root / "Sample/config.toml", patch / "config.toml")
    (patch / "benign.txt").write_bytes(b"note")
    newer = check.receive(root, patch)
    assert newer["input"] != first["input"] and newer["updateRule"] == "U05"
    applied = mods / check.command(root, "apply")["result"]
    shared = mods / "files" / first["input"] / "data/rom/movie/pv_101.usm"
    assert any((applied.parent / p).resolve() == shared for p in check.read(applied)["files"])
    check.command(root, "disable", id=check.SONG)
    assert check.command(root, "open")["result"] == applied.relative_to(mods).as_posix()
    before = check.snapshot(mods)
    cache = mods / "cache" / check.read(mods / "current")["cache"]
    converted = cache / "Packs" / check.SONG / "pack.json"
    saved = converted.read_bytes()
    old_output = {part: check.snapshot(applied.parent / part) for part in ("tables", "out")}
    (mods / "Packs" / lamp["id"] / "pack.json").unlink()
    converted.unlink()
    failed = check.snapshot(mods)
    reply = check.command(root, "open")
    assert reply["state"] == "base" and not reply["result"], reply
    assert any("MOD 结果不完整" in m and "pack.json" in m for m in reply["messages"])
    check.compare(check.snapshot(mods), failed, "转换记录丢失时不准悄悄丢掉健康歌曲")
    converted.write_bytes(saved)
    reply = check.command(root, "open")
    assert reply["state"] == "ready" and reply["unavailable"] == [lamp["id"]]
    active = mods / reply["result"]
    assert check.read(active)["packs"] == [check.SONG]
    assert any((active.parent / p).resolve() == shared for p in check.read(active)["files"])
    assert check.digest(shared) == before[shared.relative_to(mods).as_posix()]
    for folder, expected in old_output.items():
        check.compare(check.snapshot(active.parent / folder), expected, folder)
    check.receive(root, root / "Light")
    reply = check.command(root, "open")
    assert not reply["unavailable"] and not reply["messages"]
    assert not applied.exists()
    references(check, mods)
    print("坏包记录与转换记录同时缺失时保留现场，修复后沿用 U05 共用影片", flush=True)
