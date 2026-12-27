"""按先行表复算上次应用去掉坏包后的歌单、映射与登记，全部输入都是自制夹具。"""

import csv
import json
import re
import shutil
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
A, B, C = "mods-a-559aead0", "mods-b-df7e70e5", "mods-c-6b23c0d5"
EDEN = "edenclubmixpack-1369"
LIGHT = "rom/light_param/a.txt"
CHART = "rom/script/pv_101_easy.dsc"
AUDIO = "rom/sound/song/pv_101.ogg"
DAMAGES = {"LIGHT": LIGHT, "CHART": CHART, "AUDIO": AUDIO}
EDITS = ("NONE", "ORDER", "OFF-A", "OFF-B", "PLAN", "UPDATE-B", "DELETE-B")
MATRIX = tuple(f"{kind}-{edit}" for kind in DAMAGES for edit in EDITS)
EXTRA = ("ASSIGNED", "FULL", "UPDATE-A", "DELETE-A", "NEW-BROKEN", "COSTUME", "TWO-BROKEN", "EDEN")
CASES = MATRIX + EXTRA
CUTS = ("INTERRUPT-ADD", "INTERRUPT-PACK")


def clean_counts():
    with (ROOT / "tests/RecoveryCases.tsv").open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    assert [r["编号"] for r in rows] == [*MATRIX, "CONTROL", *EXTRA, "CLEAN", *CUTS]
    counts = re.match(r"清理前 (\d+) 件，清理后 (\d+) 件，", rows[-3]["期望"])
    assert counts
    return tuple(map(int, counts.groups()))


def source(check, root, name, fixture, *, eden=False, update=False):
    folder = root / (name + ("2" if update else ""))
    title = {"A": "甲", "B": "乙", "C": "丙"}[name]
    if fixture == "light":
        file = folder / (LIGHT if name != "C" else "rom/light_param/B.txt")
        file.parent.mkdir(parents=True)
        file.write_text(("新版" if update else "旧版") + title, encoding="utf8")
    else:
        shutil.copytree(Path(check.FIXTURE) / fixture, folder)
        table = folder / "rom/mod_pv_db.txt"
        if table.exists() and (name == "B") != update:
            table.write_text(table.read_text().replace("song_name=甲", "song_name=乙"))
    config = f"id='{name}'\nname='{title}'\ninclude=['.']\n"
    if eden:
        config += "author='Eden Project Team'\n"
    if update:
        config += "version='2'\n"
    (folder / "config.toml").write_text(config)
    row = check.receive(root, folder)
    assert row["id"] == {"A": A, "B": B, "C": C}[name]
    return row


def seed(check, root, case):
    check.prepare(root, "base")
    first, second = "Sample", "B"
    if case.startswith("LIGHT-"):
        first = second = "light"
    if case == "COSTUME":
        first, second = "suit", "bound"
    if case == "EDEN":
        first, second = "eden-A", "eden-B"
    a = source(check, root, "A", first, eden=case == "EDEN")
    b = source(check, root, "B", second, eden=case == "EDEN")
    if case in ("TWO-BROKEN", "FULL"):
        source(check, root, "C", "C" if case == "TWO-BROKEN" else "light")
    active = root / "mods" / check.command(root, "apply")["result"]
    if first == "light":
        prior = []
        assert light(active) == "旧版甲".encode()
        assert not roster(active)
    elif case == "COSTUME":
        prior = [book(B, 983)]
        assert costume(active) == "2"
        assert roster(active) == [["983", B + "-101/pv-101", check.REVISION_B, "0"]]
    else:
        prior = [book(A, 900, 1369)] if case == "EDEN" else [book(A, 983)]
        if case == "TWO-BROKEN":
            prior.append(book(C, 984, 102))
        assert roster(active) == [[str(r["slot"]), r["id"] + "/pv-" + str(r["original"]), check.REVISION, "0"]
                                  for r in prior]
        assert b["songs"][0]["revision"] == check.REVISION_B
        assert b["songs"][0]["status"] == "covered" and b["songs"][0]["slot"] is None
    assert check.read(root / "mods/ledger.json")["songs"] == prior
    return a, b, active


def light(result, filename="a.txt"):
    rows = (result.parent / "files.map").read_text().splitlines()
    paths = [line.split("\t")[1] for line in rows if line.split("\t")[0].endswith("/light_param/" + filename)]
    assert len(paths) == 1, ("灯光映射数量", len(paths))
    return (result.parent / paths[0]).read_bytes()


def costume(result):
    database = result.parent / "out/rom_switch/rom/pv_db.txt"
    rows = [line.rsplit("=", 1)[1] for line in database.read_text().splitlines()
            if line.startswith("pv_983.performer.0.pv_costume=")]
    assert len(rows) == 1, ("衣装绑定", rows)
    return rows[0]


def roster(result):
    return [line.split("\t") for line in (result.parent / "tables/roster.tsv").read_text().splitlines()]


def full(check, root):
    # 夹具的两首官方歌、固定表和版本保留号都不可用，剩余每个号均有一条旧登记。
    profile, = ROOT.glob("profiles/*/*/modkit.json")
    eden, = ROOT.glob("profiles/*/eden144.tsv")
    blocked = set(check.read(root / "base/base.json")["occupied"]) | set(check.read(profile)["pools"]["SONG"]["reserved"])
    with eden.open(encoding="utf8") as f:
        blocked.update(int(r["slot"]) for r in csv.DictReader(f, delimiter="\t"))
    ledger = root / "mods/ledger.json"
    doc = check.read(ledger)
    for slot in sorted(set(range(1, 1000)) - blocked - {983}):
        name = f"old-{slot}"
        doc["songs"].append(dict(id=name, pack=name, slot=slot, original=None))
    ledger.write_text(json.dumps(doc, sort_keys=True, separators=(",", ":")) + "\n")
    assert check.command(root, "list")["packs"][0]["songs"][0]["slot"] == 983


def edit(check, root, action):
    if action == "ORDER":
        check.command(root, "order", order=[B, A])
    elif action in ("OFF-A", "OFF-B"):
        check.command(root, "disable", id=A if action == "OFF-A" else B)
    elif action == "PLAN":
        check.command(root, "plan-copy", name="不启用乙")
        check.command(root, "disable", id=B)
        check.command(root, "plan-switch", name="默认")
        check.command(root, "plan-switch", name="不启用乙")
    elif action in ("DELETE-A", "DELETE-B"):
        check.command(root, "delete", id=A if action == "DELETE-A" else B)
    elif action == "ASSIGNED":
        source(check, root, "C", "C")
    elif action == "FULL":
        full(check, root)


def original(root, pack, path):
    return root / "mods/files" / pack["input"] / "data" / path


def break_input(check, root, case, a, b, old):
    kind, action = case.split("-", 1) if case in MATRIX else ("CHART", case)
    edit(check, root, action)
    if action in ("UPDATE-A", "UPDATE-B", "NEW-BROKEN"):
        name = "B" if action == "UPDATE-B" else "A"
        update = source(check, root, name, "light" if kind == "LIGHT" else "B" if name == "A" else "Sample",
                        update=True)
        assert update["input"] != (b if name == "B" else a)["input"]
    if action in ("UPDATE-A", "UPDATE-B", "DELETE-A", "DELETE-B", "NEW-BROKEN"):
        opened = check.command(root, "open")
        assert opened["state"] == "ready" and root / "mods" / opened["result"] == old
    path = {"COSTUME": "rom/mod_chritm_prop.farc", "EDEN": "rom/script/pv_1369_easy.dsc"}.get(case, DAMAGES[kind])
    if action in ("UPDATE-A", "DELETE-A"):
        path = AUDIO
    file = original(root, update if action == "NEW-BROKEN" else a, path)
    assert file.stat().st_size > 0, file
    file.write_bytes(b"")
    if case == "TWO-BROKEN":
        original(root, b, AUDIO).write_bytes(b"")


def book(owner, slot, number=101):
    return dict(id=EDEN if number == 1369 else f"{owner}-{number}", pack=owner, slot=slot, original=number)


def expected(check, case):
    if case.startswith("LIGHT-") or case == "FULL":
        return [], []
    if case == "COSTUME":
        return [book(B, 983)], [(983, B + "-101/pv-101", check.REVISION_B)]
    if case == "EDEN":
        return [book(B, 900, 1369)], [(900, EDEN + "/pv-1369", check.REVISION_B)]
    if case == "NEW-BROKEN":
        return [book(A, 983)], [(983, A + "-101/pv-101", check.REVISION)]
    if case == "TWO-BROKEN":
        return [book(A, 983), book(C, 984, 102)], [(984, C + "-102/pv-102", check.REVISION)]
    slot = 985 if case == "ASSIGNED" else 984
    prior = [book(A, 983)] + ([book(C, 984, 102)] if case == "ASSIGNED" else [])
    return prior + [book(B, slot)], [(slot, B + "-101/pv-101", check.REVISION_B)]


def songs(check, mods, result, case, before):
    ledger = mods / "ledger.json"
    records = check.read(ledger)["songs"]
    assert len(records) == len({r["id"] for r in records}) == len({r["slot"] for r in records})
    fixed, wanted = expected(check, case)
    if case == "FULL":
        assert ledger.read_bytes() == before, "号满时回收了旧号"
    else:
        assert records == fixed, ("登记", records, fixed)
    actual = [(int(slot), key, revision) for slot, key, revision, _ in roster(result)]
    assert actual == wanted, ("歌表", actual, wanted)
    for slot, key, _ in actual:
        assert {r["id"]: r["slot"] for r in records}[key.split("/")[0]] == slot


def control(check, root):
    copy = root / "control"
    copy.mkdir()
    for folder in ("mods", "base", "media"):
        shutil.copytree(root / folder, copy / folder)
    check.command(copy, "disable", id=A)
    return copy / "mods" / check.command(copy, "apply")["result"]


def comparison(check, result, other):
    for path in ("out", "tables"):
        check.compare(check.snapshot(result.parent / path), check.snapshot(other.parent / path), ("CONTROL", path))
    assert (result.parent / "files.map").read_bytes() == (other.parent / "files.map").read_bytes(), "CONTROL 文件映射"


def exercise(check, root, case):
    mods = root / "mods"
    a, b, old = seed(check, root, case)
    other = control(check, root) if case in MATRIX else None
    if case == "NEW-BROKEN":
        shutil.copytree(old.parent, root / "saved")
    break_input(check, root, case, a, b, old)
    before = check.snapshot(mods)
    ledger = (mods / "ledger.json").read_bytes()
    reply = check.command(root, "open")
    assert reply["state"] == "ready" and reply["result"], (case, reply)
    result = mods / reply["result"]
    if case.startswith("LIGHT-"):
        assert light(result) == "旧版乙".encode(), case
    if case == "FULL":
        assert light(result, "B.txt") == "旧版丙".encode()
    if case == "COSTUME":
        assert costume(result) == "1", "仍指向已失效衣装"
    if case == "NEW-BROKEN":
        assert result == old and check.digest(mods / "current") == before["current"]
        assert any("未应用" in text and "新版" in text for text in reply["messages"]), reply
        check.compare(check.snapshot(result.parent), check.snapshot(root / "saved"), case)
    if case in ("DELETE-A", "UPDATE-A"):
        assert any("已应用的旧版" in text for text in reply["messages"]), reply
        assert not any("重新导入" in text for text in reply["messages"]), reply
    if case not in ("DELETE-A", "UPDATE-A"):
        assert set(reply["unavailable"]) == ({A, B} if case == "TWO-BROKEN" else {A}), reply
    songs(check, mods, result, case, ledger)
    if case == "FULL":
        assert any("曲号" in text and ("待用" in text or "用完" in text) for text in reply["messages"]), reply
    if other:
        comparison(check, result, other)
    active = check.read(result)["packs"]
    wanted = {"NEW-BROKEN": [A, B], "TWO-BROKEN": [C], "FULL": [B, C]}.get(case, [B])
    assert active == wanted, ("实际包", active, wanted)
    for path in ("library.json", "mods.json"):
        assert check.digest(mods / path) == before[path], (case, path)
    after = check.snapshot(mods)
    again = check.command(root, "open")
    assert again["state"] == "ready" and again["result"] == reply["result"]
    if case in ("UPDATE-A", "DELETE-A"):
        assert not again["messages"]
    check.compare(check.snapshot(mods), after, (case, "重开"))
    print(case, "通过，CONTROL 逐字节相同" if other else "通过", flush=True)


def interrupted(check, root, case, index, count):
    mods = root / "mods"
    add = case == "INTERRUPT-ADD"
    if add:
        a, b, old = seed(check, root, "CHART-NONE")
        break_input(check, root, "CHART-NONE", a, b, old)
        missing = A
        source_path = root / "A"
    else:
        check.prepare(root, "disable")
        missing = check.command(root, "list")["packs"][1]["id"]
        old = mods / check.command(root, "apply")["result"]
        check.command(root, "disable", id=check.SONG)
        (mods / "Packs" / missing / "pack.json").unlink()
        source_path = root / "Light"
    owner = A if add else check.SONG
    assert check.read(mods / "ledger.json")["songs"] == [book(owner, 983)]
    assert roster(old) == [["983", owner + "-101/pv-101", check.REVISION, "0"]]
    pristine = root / "seed"
    shutil.copytree(mods, pristine)
    start = check.snapshot(mods)
    events = check.command(root, "open", cut=0)
    markers = [i for i, (call, path) in enumerate(events, 1) if call.startswith("rename") and path == "/mods/publishing"]
    assert len(markers) == 1 and 1 < markers[0] < len(events)
    marker = markers[0]
    after = check.command(root, "open")
    assert after["state"] == "ready" and after["unavailable"] == [missing]
    result = mods / after["result"]
    assert result != old and check.read(result)["packs"] == [B if add else check.SONG]
    if add:
        songs(check, mods, result, "CHART-NONE", (pristine / "ledger.json").read_bytes())
        switched, registered = [i for i, (op, name) in enumerate(events, 1) if op.startswith("rename")
                                and name in ("/mods/current", "/mods/ledger.json")]
        assert events[switched - 1][1] == "/mods/current" and registered > switched
    else:
        assert check.digest(mods / "ledger.json") == start["ledger.json"]
        assert roster(result) == [["983", check.SONG + "-101/pv-101", check.REVISION, "0"]]
    repaired = check.snapshot(mods)
    for path in ("mods.json", "library.json"):
        assert start[path] == repaired[path]
    check.receive(root, source_path)
    assert not check.command(root, "open")["messages"]
    complete = check.snapshot(mods)
    assert not list((mods / "tmp").iterdir())
    cuts = range(index, len(events) + 1, count)
    for n in cuts:
        shutil.rmtree(mods)
        shutil.copytree(pristine, mods)
        reached = check.command(root, "open", cut=n)
        assert len(reached) == n
        assert any(call.startswith("rename") and path == "/mods/publishing" for call, path in reached) == (n >= marker)
        if (mods / "publishing").exists():
            assert check.command(root, "list", failure=True)["code"] == "busy"
        if n < marker:
            visible = {p: v for p, v in check.snapshot(mods).items() if not p.startswith("tmp/")}
            check.compare(visible, start, (case, "重合生效前", n))
        else:
            # 提交改名后只有这份结果和登记能落位，未落位时普通读取必须报忙。
            for path in ("current", "ledger.json", after["result"],
                         (Path(after["result"]).parent / "tables/roster.tsv").as_posix()):
                staged = mods / "publishing/data" / path
                assert check.digest(staged if staged.exists() else mods / path) == repaired[path], (case, n, path)
            if add and switched <= n < registered:
                assert check.digest(mods / "current") == repaired["current"]
                assert check.digest(mods / "ledger.json") == start["ledger.json"]
                assert check.command(root, "list", failure=True)["code"] == "busy"
        assert check.command(root, "open") == after, (case, n)
        # 记录损坏时不假定暂存内容可清，修好后再逐件核全目录。
        visible = {p: v for p, v in check.snapshot(mods).items() if not p.startswith("tmp/")}
        check.compare(visible, repaired, (case, "重合后", n))
        check.receive(root, source_path)
        assert not check.command(root, "open")["messages"]
        check.compare(check.snapshot(mods), complete, (case, "修复后", n))
        assert not list((mods / "tmp").iterdir())
    return case, len(events), marker, list(cuts)
