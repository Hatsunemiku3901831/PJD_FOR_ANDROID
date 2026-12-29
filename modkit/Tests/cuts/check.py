"""独立核对每次实际文件变动后的重开。只在 Linux 临时目录使用自制包。"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import damage
import recovery

RUNNER, FIXTURE = sys.argv[1:3]
OPERATIONS = ("import", "replace", "patch", "missing-chart", "group-enable", "group-whole",
              "delete", "disable", "enable", "order", "plan-copy", "plan-rename",
              "plan-switch", "plan-delete", "apply", "apply-assigned", "base", "ledger") + recovery.CUTS
CATEGORIES = ("broken", "clean", "overlap", "reuse", "recovery", "combined") + recovery.CASES
SONG = "mods-sample-95a2f1ed"
# identity.md 的谱 A。直接核对固定值，不能用一次正常执行的修订作为所有重开的期望。
REVISION = "e9f272ab37845220ee974babaa9e85006b429b8e1af51acafc7136782e2fa818"
REVISION_B = "c49d107cdd9e3f3974d338f04eee68bdaa9551c29682a9076625ec2e3e19b82c"
ENABLE_CASES = {"group-enable": 12, "group-whole": 41}
CHART = "rom/script/pv_101_easy.dsc"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def snapshot(where):
    return {p.relative_to(where).as_posix(): digest(p) for p in sorted(where.rglob("*")) if p.is_file()}


def compare(left, right, tag):
    if left != right:
        changed = [k for k in left.keys() | right.keys() if left.get(k) != right.get(k)]
        raise AssertionError((tag, sorted(changed)[:16]))


def command(root, operation, cut=None, failure=False, pause=None, **args):
    payload = dict(base=str(root / "base"), mods=str(root / "mods"), media=str(root / "media"),
                   out=str(root), mounted=[], busy=False, imported="fixture", available=2**33)
    # 破损用例要用原件摘要定位实物。传 available 会得到省略 input 的管理器列表。
    if operation == "list":
        del payload["available"]
    payload.update(args)
    env = os.environ.copy()
    if cut is not None:
        env.update(PJD_CUT_ROOT=str(root), PJD_CUT_AT=str(cut))
    name = "debug-cut" if operation == "fixture" else "device-" + operation
    argv = [RUNNER, "call", name]
    if pause:
        reader, writer = os.pipe()
        env["PJD_CUT_PAUSE"] = str(reader)
        with subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              env=env, cwd=root, pass_fds=(reader,)) as task:
            os.close(reader)
            try:
                task.stdin.write(json.dumps(payload).encode())
                task.stdin.close()
                for i in range(-cut):
                    assert task.stderr.readline(), (operation, i)
                assert task.poll() is None
                pause()
            finally:
                os.write(writer, b"x")
                os.close(writer)
                task.wait(timeout=12)
            assert task.returncode == 0
            return json.loads(task.stdout.read())
    result = subprocess.run(argv, input=json.dumps(payload), env=env, timeout=15,
                            text=True, capture_output=True, cwd=root)
    if cut is not None and cut > 0:
        assert result.returncode == 86, (operation, cut, result.returncode, result.stdout[:200], result.stderr[-300:])
    else:
        assert result.returncode == 0, (name, result.returncode, result.stderr[-400:])
        data = json.loads(result.stdout)
        if failure:
            return data["error"]
        assert "ok" in data, (operation, data)
        if cut is None:
            return data["ok"]
    return [line.split("\t", 2)[1:] for line in result.stderr.splitlines() if line[:1].isdigit() and "\t" in line]


def pack(root, title, file, content, extra=None):
    source = root / title
    dest = source / "rom/light_param" / file
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(content, encoding="utf8")
    (source / "config.toml").write_text(f"name='{title}'\ninclude=['.']\n", encoding="utf8")
    if extra:
        (source / "extra.bin").write_bytes(extra)
    return source


def receive(root, source):
    reply = command(root, "import", source=str(source))
    assert len(reply["packs"]) == 1, reply
    row = reply["packs"][0]
    assert row["result"] in ("imported", "updated"), row
    return row


def group_source(root, op):
    config = (root / "Sample/config.toml").read_bytes()
    seed = root / "off"
    shutil.copytree(Path(FIXTURE) / "off", seed)
    (seed / "config.toml").write_bytes(config + b"enabled = false\n")
    assert not receive(root, seed)["enabled"]
    source = root / "submission"
    if op == "group-whole":
        for number in ("01", "02"):
            shutil.copytree(Path(FIXTURE) / number, source / number)
            (source / number / "config.toml").write_bytes(config)
        sound = "rom/sound/song/pv_040.ogg"
        (source / "01" / sound).rename(source / "02" / sound)
    else:
        shutil.copytree(Path(FIXTURE) / "only", source)
        (source / "config.toml").write_bytes(config)
    last = command(root, "import", source=str(source))["packs"][-1]
    assert not last["enabled"] and [song["original"] for song in last["songs"]] == [ENABLE_CASES[op]]
    ledger = root / "mods/ledger.json"
    assert not read(ledger)["songs"]
    initial = ledger.read_bytes()
    command(root, "enable", id=SONG)
    preview = command(root, "list")["packs"][0]["songs"]
    assert ledger.read_bytes() == initial
    assert [(song["original"], song["slot"]) for song in preview] == [(ENABLE_CASES[op], 983)]
    return source


def prepare(root, op):
    shutil.copytree(Path(FIXTURE) / "base", root / "base")
    shutil.copytree(Path(FIXTURE) / "Sample", root / "Sample")
    (root / "mods").mkdir()
    (root / "media").mkdir()
    if op == "base":
        return "fixture", dict(makeBase=True)
    if op == "import":
        return op, dict(source=str(root / "Sample"))
    if op in ENABLE_CASES:
        return "import", dict(source=str(group_source(root, op)), imported="次轮")
    if op == "apply":
        with (root / "Sample/config.toml").open("a") as config:
            config.write("\nenabled = false\n")
    first = receive(root, root / "Sample")
    assert first["id"] == SONG
    if op == "ledger":
        return "fixture", dict(makeBase=False)
    if op == "missing-chart":
        source = root / "incoming"
        shutil.copytree(root / "Sample", source)
        (source / CHART).unlink()
        # 新歌表仍指向原路径，缺的这一张只能从旧版取。
        table = source / "rom/mod_pv_db.txt"
        data = table.read_text(encoding="utf-8")
        assert CHART in data
        table.write_text(data.replace("song_name=甲", "song_name=乙"), encoding="utf-8")
        return "import", dict(source=str(source))
    if op == "patch":
        (root / "patch").mkdir()
        source = root / "patch/Sample"
        source.mkdir()
        shutil.copyfile(root / "Sample/config.toml", source / "config.toml")
        (source / "new.txt").write_text("patch", encoding="utf-8")
        return "import", dict(source=str(source))
    if op == "replace":
        with (root / "Sample/config.toml").open("a") as f:
            f.write("\nversion='v2'\n")
        return "import", dict(source=str(root / "Sample"))
    lamp = receive(root, pack(root, "Light", "a.txt", "甲"))
    if op == "delete":
        return op, dict(id=SONG)
    if op == "enable":
        command(root, "disable", id=SONG)
        return op, dict(id=SONG)
    if op == "disable":
        return op, dict(id=SONG)
    if op == "order":
        return op, dict(order=[lamp["id"], SONG])
    if op in ("apply", "apply-assigned"):
        if op == "apply-assigned":
            command(root, "disable", id=SONG)
        else:
            assert not first["enabled"]
        command(root, "apply")
        command(root, "enable", id=SONG)
        ledger = read(root / "mods/ledger.json")["songs"]
        assert len(ledger) == int(op == "apply-assigned")
        assert command(root, "list")["pending"]
        return "apply", {}
    if op == "plan-copy":
        return op, dict(name="甲")
    command(root, "plan-copy", name="甲")
    return op, {"plan-rename": dict(name="甲", to="乙"), "plan-switch": dict(name="默认"),
                "plan-delete": dict(name="甲")}[op]


def check_identity(root, op):
    mods = root / "mods"
    ledger = mods / "ledger.json"
    if not ledger.exists():
        return
    records = read(ledger)["songs"]
    assert len(records) == len({r["id"] for r in records}) == len({r["slot"] for r in records})
    pack = mods / "Packs" / SONG / "pack.json"
    if pack.exists():
        number = ENABLE_CASES.get(op, 101)
        revision = REVISION_B if op == "group-whole" else REVISION
        assert [(s["id"], s["revision"]) for s in read(pack)["songs"]] == [(f"{SONG}-{number}", revision)]
    if (mods / "current").exists():
        path = mods / read(mods / "current")["result"]
        for row in (path.parent / "tables/roster.tsv").read_text().splitlines():
            slot, key, revision, _ = row.split("\t")
            identity = key.split("/")[0]
            assert {r["id"]: r["slot"] for r in records}[identity] == int(slot)
            assert key == SONG + "-101/pv-101" and revision == REVISION


def verify(root, op):
    reply = command(root, "open")
    assert reply["state"] == "ready" and not reply["messages"], (op, reply)
    if op == "base":
        base = root / "sample"
        if base.exists():
            compare(snapshot(base), snapshot(root / "base"), op)
    if op == "patch":
        pack_doc = read(root / "mods/Packs" / SONG / "pack.json")
        assert pack_doc["songs"], "U05 更新淘汰了旧歌"
    assert not (root / "mods/publishing").exists()
    assert not list((root / "mods/tmp").glob("*"))


def snapshot_state(root):
    return {p.relative_to(root).as_posix(): digest(p)
            for folder in (root / "mods", root / "sample", *root.glob(".building-*"))
            for p in folder.rglob("*") if p.is_file()}


PARTS = {"apply": 12, "apply-assigned": 12, "INTERRUPT-PACK": 12, "INTERRUPT-ADD": 12, "base": 2, "import": 2, "replace": 2, "patch": 2,
         "missing-chart": 3, "group-enable": 2, "group-whole": 4}


def trial(root, label):
    start = time.monotonic()
    op, _, part = label.partition(".")
    count = PARTS.get(op, 1)
    index = int(part or 1)
    assert 1 <= index <= count
    if op in recovery.CUTS:
        result = recovery.interrupted(sys.modules[__name__], root, op, index, count)
        elapsed = time.monotonic() - start
        assert elapsed <= 60, (op, elapsed)
        print(f"{label} 核对 {len(result[3])} 处，{elapsed:.2f} 秒", flush=True)
        return result
    operation, args = prepare(root, op)
    verify(root, op)
    seed = root / "seed"
    seed.mkdir()
    for folder in ("mods", "sample"):
        if (root / folder).exists():
            shutil.copytree(root / folder, seed / folder)
    before = snapshot_state(root)
    events = command(root, operation, cut=0, **args)
    verify(root, op)
    after = snapshot_state(root)
    assert before != after, op
    if op in ("apply", "apply-assigned"):
        rows = read(root / "mods/ledger.json")["songs"]
        assert rows == [{"id": SONG + "-101", "pack": SONG, "original": 101, "slot": 983}]
        assert (before["mods/ledger.json"] != after["mods/ledger.json"]) == (op == "apply")
        switched, registered = [i for i, (call, path) in enumerate(events, 1) if call.startswith("rename")
                                and path in ("/mods/current", "/mods/ledger.json")]
        assert events[switched - 1][1] == "/mods/current" and registered > switched
        if index == 1:
            print(f"{op} 登记 {int(op == 'apply-assigned')} → 1，101→983，指针与登记改名 {switched}/{registered}", flush=True)
    if op in ENABLE_CASES:
        number = ENABLE_CASES[op]
        rows = read(root / "mods/ledger.json")["songs"]
        assert [(r["id"], r["original"], r["slot"]) for r in rows] == [(f"{SONG}-{number}", number, 983)]
        compare(after, {**before, "mods/ledger.json": after["mods/ledger.json"]}, "首次只补登记")
        command(root, operation, **args)
        compare(snapshot_state(root), after, "补号后重导")
    if op == "missing-chart":
        row = read(root / "mods/Packs" / SONG / "pack.json")
        assert row["updateRule"] == "U04" and row["songs"][0]["title"] == "乙"
        content = read(root / "mods/files" / row["input"] / "index.json")
        origin = content.get("files", content)[CHART]["from"]
        assert digest(root / "mods/files" / origin / "data" / CHART) == digest(root / "Sample" / CHART)
    check_identity(root, op)
    marker = {"base": "/sample", "ledger": "/mods/ledger.json"}.get(op, "/mods/publishing")
    commits = [i for i, (call, path) in enumerate(events, 1) if call.startswith("rename") and path == marker]
    assert len(commits) == 1 and 1 < commits[0] < len(events), (op, commits, events)
    boundary = commits[0]
    assert any(e[0] == "write" for e in events) and any(e[0] == "fsync" for e in events)
    cuts = range(index, len(events) + 1, count)
    for n in cuts:
        for folder in ("mods", "sample"):
            target = root / folder
            if target.exists():
                shutil.rmtree(target)
            if (seed / folder).exists():
                shutil.copytree(seed / folder, target)
        reached = command(root, operation, cut=n, **args)
        assert len(reached) == n, (op, n)
        assert any(name.startswith("rename") and path == marker for name, path in reached) == (n >= boundary)
        if op in ("apply", "apply-assigned") and n < boundary:
            visible = {p: v for p, v in snapshot_state(root).items() if not p.startswith("mods/tmp/")}
            compare(visible, before, (op, n, "主动应用生效前"))
        if op == "apply" and switched <= n < registered:
            assert digest(root / "mods/current") == after["mods/current"]
            assert not read(root / "mods/ledger.json")["songs"]
            assert command(root, "list", failure=True)["code"] == "busy"
        if (root / "mods/publishing").exists():
            assert command(root, "list", failure=True)["code"] == "busy"
        verify(root, op)
        state = snapshot_state(root)
        compare(state, before if n < boundary else after, (op, n, events[n-1]))
        check_identity(root, op)
        if state == before:
            command(root, operation, **args)
            verify(root, op)
            compare(snapshot_state(root), after, (op, n, "续做"))
            check_identity(root, op)
    elapsed = time.monotonic() - start
    assert elapsed <= 60, (op, elapsed)
    print(f"{label} 核对 {len(cuts)} 处，{elapsed:.2f} 秒", flush=True)
    return op, len(events), boundary, list(cuts)


def overlap(check, root):
    prepare(root, "disable")
    source = pack(root, "More", "B.txt", "另一个包")
    mods = root / "mods"
    shutil.copytree(mods, root / "seed")
    events = command(root, "import", source=str(source), cut=0)
    marker = next(i for i, row in enumerate(events, 1) if row == ["rename", "/mods/publishing"])
    for n in [2, marker - 1, marker]:
        shutil.rmtree(mods)
        shutil.copytree(root / "seed", mods)

        def toggle():
            before = snapshot(mods / "tmp")
            if n == marker:
                assert command(root, "disable", id=SONG, failure=True)["code"] == "busy"
            else:
                command(root, "disable", id=SONG)
                assert not command(root, "list")["packs"][0]["enabled"]
            compare(snapshot(mods / "tmp"), before, "短调用不能清掉长操作的暂存")

        reply = command(root, "import", source=str(source), cut=-n, pause=toggle)
        rows = command(root, "list")["packs"]
        assert rows[0]["enabled"] == (n == marker), (n, rows[0])
        if n == marker - 1:
            assert "方案已经改变" in reply["error"]["message"] and len(rows) == 2, reply
        else:
            assert "ok" in reply and len(rows) == 3, reply
    print("导入中、发布前一刻、发布落位中与短调用交错通过", flush=True)


def shard(label):
    disk = None if label in CATEGORIES else "/dev/shm"
    with tempfile.TemporaryDirectory(prefix="pjdfa-cuts-", dir=disk) as tmp:
        if label in CATEGORIES:
            start = time.monotonic()
            if label in recovery.CASES:
                recovery.exercise(sys.modules[__name__], Path(tmp), label)
                count = 0
            else:
                run = {"broken": damage.failures, "clean": damage.clean, "overlap": overlap, "reuse": damage.reuse,
                       "recovery": damage.recovery, "combined": damage.combined}[label]
                count = run(sys.modules[__name__], Path(tmp)) or 0
            assert time.monotonic() - start <= 60
            return label, count, 0, list(range(1, count + 1))
        if label.split(".")[0] not in OPERATIONS:
            raise ValueError(label)
        return trial(Path(tmp), label)


def main():
    ops = sys.argv[3:] or OPERATIONS + CATEGORIES
    targets = [f"{op}.{i}" if op in PARTS else op for op in ops for i in range(1, PARTS.get(op, 1) + 1)]
    with ProcessPoolExecutor(max_workers=min(6, len(targets))) as pool:
        results = list(pool.map(shard, targets))
    for op in ops:
        if "." in op or op in CATEGORIES:
            continue
        rows = [row for row in results if row[0] == op]
        total, boundary = rows[0][1:3]
        assert all(row[1:3] == (total, boundary) for row in rows)
        assert sorted(n for row in rows for n in row[3]) == list(range(1, total + 1))
        print(f"{op} 共 {total} 处，提交前 {boundary-1} 处，提交与之后 {total-boundary+1} 处")
    print(f"全部核对通过，共 {sum(len(row[3]) for row in results)} 处")


if __name__ == "__main__":
    main()
