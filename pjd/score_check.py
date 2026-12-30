"""C2 自制成绩、歌词、表格夹具。独立 SQLite 在电脑上建旧库、校验手机回传的库。"""

import csv
import hashlib
import shlex
import shutil
import sqlite3
import struct
import subprocess
import tempfile
from contextlib import closing
from pathlib import Path

from pjd import config, runtime
from pjd.toolchain import wsl_command

RULES = "d4bcb1f3556234bfa92a6649a7ef2aff2cec2fe1dc2132ad809ec564439a56d6"
SCHEMA = ("CREATE TABLE extension_jp108(song TEXT NOT NULL, revision TEXT NOT NULL, rules TEXT NOT NULL, "
          "mode INTEGER NOT NULL, data BLOB NOT NULL CHECK(typeof(data)='blob' AND length(data)=4592),"
          "PRIMARY KEY(song,revision,rules,mode)) WITHOUT ROWID")
RECORD = ("demo/pv-1", "a"*64, RULES, 0)
PROGRAMS = ("extension", "lyrics", "upgrade", "names", "tables", "scores")


def build(cfg, cc, out, generated, run):
    root = cfg.root
    sqlite = out.parent / "sqlite3.o"
    run([*cc, "-O1", "-DSQLITE_OMIT_LOAD_EXTENSION", "-c", runtime.SQLITE / "sqlite3.c", "-o", sqlite])
    includes = ["-I", generated, "-I", root / "native/devmods/host", "-I", root / "native/devmods/nvn",
                "-I", root / "native/session"]
    lyrics, observer, extension, eden = runtime.SCORE_SOURCES
    suites = [
        ("extension/test.c", extension, sqlite),
        ("lyric_runtime/test_observer.c", lyrics, observer),
        ("upgrade/test.c", extension, sqlite),
        ("devmods/names.c",),
        ("devmods/tables.c", "-include", "score_layout.h"),
        ("session/scores.c", "-DDM_RELEASE", "-Dgate_obs_set=pjd_gate_set", "-Dgate_obs_present=pjd_gate_present",
         root / "native/session/scores.c", lyrics, observer, extension, eden, sqlite),
    ]
    for name, (test, *sources) in zip(PROGRAMS, suites, strict=True):
        run([*cc, *includes, root / "tests" / test, *sources, "-lm", "-ldl", "-pthread", "-o", out / name])


def database(path, rows, *, blocked=False):
    with closing(sqlite3.connect(path)) as db:
        db.execute(SCHEMA)
        db.executemany("INSERT INTO extension_jp108 VALUES (?,?,?,?,?)", rows)
        if blocked:
            db.execute("CREATE TRIGGER refuse BEFORE INSERT ON extension_jp108 BEGIN SELECT RAISE(ABORT,'test'); END")
        db.commit()


def read_db(file):
    with closing(sqlite3.connect(file.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        schema, = db.execute("SELECT sql FROM sqlite_schema WHERE name='extension_jp108'").fetchone()
        if schema.replace(" ", "") != SCHEMA.replace(" ", ""):
            raise ValueError(f"{file} 成绩表结构不符")
        return db.execute("SELECT * FROM extension_jp108 ORDER BY song").fetchall()


def lyrics():
    def event(kind, tick, index, text):
        return struct.pack("<BqiiH", kind, tick, index, -1, len(text)) + text

    rows = [event(0, 0, 0, b"")]
    for i, n in enumerate((75, 76, 255, 4), 1):
        rows.append(event(1, i*100, i, b"A"*n))
    rows.append(event(1, 600, 0, b""))
    return b"LYR1" + b"".join(rows)


def cases():
    with (config.ROOT / "tests/ScoreCases.tsv").open(encoding="utf-8") as file:
        return list(csv.DictReader(file, delimiter="\t"))


def session(row, path):
    tables = path / "tables"
    tables.mkdir(parents=True)
    key, rev, *_ = RECORD
    first = f"900\t{key}\t{rev}\t1\n"
    second = f"900\tother/pv-2\t{rev}\t2\n"
    data = {"malformed": first + "bad\n", "empty": "", "same-id": first + second,
            "same-key": first + first.replace("900", "901"), "song": first, "bad-names": first}
    for kind, number in (("remap", "904"), ("zero", "0"), ("overflow", "24576"), ("official", "40"),
                         ("tutorial-1", "700"), ("tutorial-2", "701"), ("leading-zero", "0900")):
        data[kind] = first.replace("900", number)
    roster = row["roster"]
    if roster != "absent":
        (tables / "roster.tsv").write_bytes(data[roster].encode())
    (tables / "names.tsv").write_bytes(b"bad\n" if roster == "bad-names" else b"1\t769\tDemo\n2\t769\tItem\n")
    (tables / "font.tsv").write_bytes(b"cell\t0\t4\t8\t12\nextra\t2197\n")
    db = path / "records.sqlite3"
    initial = row["initial"]
    if initial == "bad":
        db.write_bytes(b"not a database" * 37)
    elif initial in ("valid", "blocked"):
        database(db, [(*RECORD, b"q"*4592)], blocked=initial == "blocked")
    layer = row["layer"]
    maps = {"none": "", "stale": "", "base": "base/mount/files.map",
            "mismatch": "wrong/files.map"}.get(layer, "./files.map:base/mount/files.map")
    root = "" if layer in ("none", "base", "missing") else "."
    pv = "904" if roster == "remap" else "900" if roster == "song" else "0"
    return shlex.join(["../scores", maps, root, pv])


def upgrade(folder):
    original = [("demo-%03d/pv-1" % i, "b"*64, RULES, 0, bytes([i % 256])*4592) for i in range(130)]
    database(folder / "reference.db", original)
    lines = [f"rules\t{RULES}\n"] + [f"base\t{i}\n" for i in range(1, 222)]
    for count in (130, 299, 300, 301):
        songs = [f"song\t{i+400}\tdemo-{i:03d}/pv-1\t{'b'*64}\t{int(i<130)}\n" for i in range(count)]
        (folder / f"{count}.tsv").write_bytes("".join(lines + songs).encode())
        if count != 130:
            (folder / f"{count}.db").write_bytes((folder / "reference.db").read_bytes())


def fixtures(folder):
    upgrade(folder)
    (folder / "lyrics.bin").write_bytes(lyrics())
    steps = ["set -e", "chmod 700 " + " ".join(PROGRAMS),
             "./extension extension.db", "./lyrics lyrics.bin"]
    for n in (299, 300, 301):
        steps += [f"./upgrade {n}.tsv {n}.db reference.db add", f"./upgrade 130.tsv {n}.db reference.db old",
                  f"./upgrade {n}.tsv {n}.db reference.db verify"]
    for row in cases():
        target = folder / row["case"]
        command = session(row, target)
        steps.append(f"(cd {target.name} && {command} > result)")
    # 同一库、三个运行号，每次只移动身份，完整回读后不写回。
    high = folder / "high"
    session(dict(roster="remap", initial="valid", layer="mod"), high)
    ids = (1000, 15061, 24575)
    for active in ids:
        songs = [(pv, RECORD[0] if pv == active else f"other/pv-{pv}") for pv in ids]
        text = "".join(f"{pv}\t{key}\t{RECORD[1]}\t1\n" for pv, key in songs)
        (high / f"{active}.tsv").write_bytes(text.encode())
        steps.append(f"(cd high && cp {active}.tsv tables/roster.tsv && ../scores ./files.map . {active} >> result)")
    steps.extend(["./names fresh 1:769 2:769 1:4 > names.txt", "./tables fresh > tables.txt",
                  "./names bad-names > bad-names.txt", "./tables broken > broken.txt"])
    (folder / "run.sh").write_bytes(("\n".join(steps) + "\n").encode())


def verify(before, after):
    rows = read_db(after / "extension.db")
    if len(rows) != 350 or any(len(r[-1]) != 4592 for r in rows):
        raise ValueError("350 个自制身份的记录不符")
    original = read_db(before / "reference.db")
    for n in (299, 300, 301):
        data = read_db(after / f"{n}.db")
        if data[:130] != original or len(data) != n or any(r[-1] != b"m"*4592 for r in data[130:]):
            raise ValueError(f"{n} 首更新后的成绩不符")
    names = "names 2\nDemo\nItem\n-\n"
    tables = ("songs 4\n5 a/pv-1 a 3\n7 b/pv-2 b 0\n9 c/pv-3 c 2\n900 demo/pv-1 " + "a"*64 +
              " 1\nfont 1 1\ncell 0 4 8 12\nextra 2197\n")
    for name, expected in (("names", names), ("tables", tables), ("bad-names", "error 1\n"),
                           ("broken", "roster error 2\n")):
        if (after / f"{name}.txt").read_bytes() != expected.encode():
            raise ValueError(f"{name} 读表不符")
    for case in cases():
        name = case["case"]
        initial = before / name / "records.sqlite3"
        db = after / name / "records.sqlite3"
        log = (after / name / "result").read_text("utf-8")
        expected = case["want"]
        if expected == "ok":
            if not log.endswith("PASS session\n"):
                raise ValueError(f"{name} 启动失败 {log}")
        elif "STOP " not in log or expected not in log:
            raise ValueError(f"{name} 没有正确拒绝 {log}")
        if name in ("fresh", "resume"):
            if read_db(db) != [(*RECORD, b"B"*4592)]:
                raise ValueError(f"{name} 规则指纹、身份、模式或负载有误")
        elif digest(initial) != digest(db):
            raise ValueError(f"{name} 不应修改库")
    if (after / "high/result").read_text("utf-8").count("PASS session") != 3:
        raise ValueError("高号歌单或成绩读回失败")
    print("同一成绩在 1000、15061、24575 下逐字节读回")
    print(f"SQLite {sqlite3.sqlite_version} 回读 350 个身份及 299/300/301，{len(cases())} 组会话通过")


def digest(path):
    return hashlib.sha256(path.read_bytes()).digest() if path.exists() else None


def desktop():
    cfg = config.load(require_inputs=False)
    root = cfg.build / "score-test"
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        work = Path(tmp)
        generated = work / "include"
        generated.mkdir()
        runtime.score_headers(cfg.profile, generated)
        before = work / "before"
        before.mkdir()
        fixtures(before)
        after = work / "after"
        shutil.copytree(before, after)

        def run(args):
            params = [s.relative_to(cfg.root).as_posix() if isinstance(s, Path) else s for s in args]
            subprocess.run(wsl_command(cfg.tools, *params), cwd=cfg.root, check=True, timeout=60)

        build(cfg, ["cc", "-O2"], after, generated, run)
        run(["sh", "-c", 'cd "$1" && sh run.sh', "sh", after])
        verify(before, after)


if __name__ == "__main__":
    desktop()
