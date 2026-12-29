"""Keep the two vendored code bases mergeable with their upstreams.

    python -B tools/upstream.py take  <name> <local clone> <commit>   merge a new snapshot, leave it staged
    python -B tools/upstream.py check <name> <local clone> <commit>   dry run of the same merge, changes nothing
    python -B tools/upstream.py thin  <name> <local clone>            would our changes apply to the full upstream?
    python -B tools/upstream.py delta                                 are our changes registered and within limits?

A snapshot holds the wanted files of one upstream commit, at the paths they have here. Snapshots form their own
history, so taking the next one is an ordinary three-way merge. upstream.json records the snapshot object itself;
it is an ancestor of HEAD, so a fresh clone can run every command without a side branch.
"""

import json
import os
import re
import subprocess
import sys
import tempfile
from fnmatch import fnmatchcase
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMMANDS = {"take": (3, 3), "check": (3, 3), "thin": (2, 2), "delta": (0, 0)}
AUTHOR = {"GIT_AUTHOR_NAME": "upstream", "GIT_AUTHOR_EMAIL": "upstream@localhost",
          "GIT_COMMITTER_NAME": "upstream", "GIT_COMMITTER_EMAIL": "upstream@localhost"}

# 只列应用和脚本据以判断的格式。时间、画面和影片的前缀由宏拼出，分开核对。
DM = "native/runtime/nxnative/dm"
RUNTIME_LOGS = {
    "android/front_android.c": ('"%s/log.txt"',),
    "host/dm.h": ('"[dm] %9.3fs "', 'LOG("FATAL "'),
    "host/crash.c": ('LOG("[RED] watchdog:', 'fprintf(stderr, "[dm] CRASH sig=%d"'),
    "android/gfx_vk.h": ('LOG("[vk] " __VA_ARGS__)',),
    "android/gfx_vk_present.c": ('VKLOG("replay up to present %llu: ', 'presents shown %llu,', 'no program %llu,'),
    "android/gfx_vk_tex.c": ('VKLOG("images: %llu live, %.0f MB of textures,',),
    "host/hle_fpslock.c": ('LOG("DM_CTL: peek %#llx: %g %g %g %g (%08x %08x %08x %08x)"',
                           'LOG("DM_CTL: peek %#llx: not readable"'),
    "android/ext_descriptor_pool.h": ('VKLOG("[memory] lazy=%s image_blocks=%s compact=%d sets=%u"',
                                      'VKLOG("[memory] descriptor_pool total=%u slot=%d slot_pools=%d"'),
    "host/hle_hid.c": ('LOG("DM_CTL: press ', 'LOG("DM_CTL: env %s=%s"'),
    "host/hle_fs.c": ('LOG("fs mount %s: → %s%s%s"', 'LOG("save commit #%d:', '"swapped with three plain renames"'),
    "host/hle_movie.c": ('LOG("[movie] " fmt,', 'MD_TRACE(d, 3, "Stop")'),
    "android/movie_avc.c": ('LOG("[movie] AVC: output ',),
    "host/hle_audio.c": ('LOG("audio %s"', '"suspended (background', '"resumed (foreground'),
    "gfx/nvn/hle_nvn.c": ('LOG("[nvn] on-screen up to frame ', 'LOG("[nvn] graphics suspended',
                         'LOG("[nvn] graphics resumed', 'LOG("[longframe] %s"', 'dm_longframe_note(b)',
                         '"frame %llu (%.2f s) whole frame %.1f ms'),
}
PLAY_LOGS = {
    "native/session/session.c": ('"[play] session autoplay=%s delay=%s test=%s isolated=%d pid=%d"',
                                 '"[play] controls autoplay=%s delay=%s"'),
    "features/play-events/native/events.c": (
        '"[play] begin"', '"[play] return"', '"[play] order %s"',
        '"[play] select pv=%d difficulty=%d edition=%d index=%d total=%d sort=%d"',
        '"[play] result pv=%d difficulty=%d edition=%d grade=%d notes=%d cool=%d fine=%d safe=%d ',
        'sad=%d worst=%d combo=%d score=%d achievement=%d kinds=%llx',
    ),
}


def main():
    command, args = (sys.argv[1:] or [""])[0], sys.argv[2:]
    low, high = COMMANDS.get(command, (1, 0))
    if not low <= len(args) <= high:
        raise SystemExit(__doc__)
    {"take": take, "check": check, "thin": thin, "delta": delta}[command](*args)


def take(name, clone, revision):
    if git("status", "--porcelain"):
        raise SystemExit("the working tree has changes, commit them first")
    table = load()
    row = table[name]
    snapshot, commit, count = build(name, row, clone, revision)
    merged = subprocess.run(["git", "merge", "--no-ff", "--no-commit", "--allow-unrelated-histories", snapshot], cwd=ROOT)
    if not (ROOT / git("rev-parse", "--git-path", "MERGE_HEAD").strip()).exists():
        raise SystemExit("nothing merged")
    row.update(commit=commit, snapshot=snapshot)
    (ROOT / "upstream.json").write_text(dump(table), "utf-8", newline="\n")
    git("add", "upstream.json")
    print(f"{name}: {count} files at {commit[:12]}, "
          + ("staged, run the gates and commit" if merged.returncode == 0 else "resolve the conflicts, then commit"))
    raise SystemExit(merged.returncode)


def check(name, clone, revision):
    row = load()[name]
    with tempfile.TemporaryDirectory() as folder:
        # Everything this creates lands in the temporary object store.
        env = {"GIT_OBJECT_DIRECTORY": folder,
               "GIT_ALTERNATE_OBJECT_DIRECTORIES": os.pathsep.join([objects(ROOT), objects(clone)])}
        snapshot, commit, count = build(name, row, clone, revision, env)
        done = run("merge-tree", "--write-tree", "--name-only", "--messages", "--allow-unrelated-histories",
                   "HEAD", snapshot, env=env)
        tree, _, conflicts = done.stdout.decode().partition("\n")
        print(f"{name}: {count} files at {commit[:12]}")
        errors = [conflicts or done.stderr.decode(errors="replace")] if done.returncode else []
        if name == "nx2android" and tree:
            def read(path):
                return git("cat-file", "blob", f"{tree}:{path}", env=env)

            errors.extend(runtime_issues(read))
        if errors:
            print("\n".join(errors), file=sys.stderr)
            raise SystemExit(done.returncode or 2)
    print("PASS merges without conflicts")


def runtime_issues(read):
    """试合读临时树，合入后的用例读工作树。只认登记表首列，不算注释里提到的开关。"""
    registered = {row.split("\t", 1)[0] for row in read(f"{DM}/settings.tsv").splitlines() if "\t" in row}
    for path, names in runtime_settings():
        for name in sorted(names - registered):
            yield f"settings.tsv 缺少 {name}，来自 {path.relative_to(ROOT).as_posix()}"
    logs = {f"{DM}/{path}": markers for path, markers in RUNTIME_LOGS.items()}
    logs["native/ext/input_log.h"] = ('LOG("[input] sample ns=%llu buttons=0x%x ',)
    if (ROOT / "pjd/play_device.py").is_file():
        logs.update(PLAY_LOGS)
    for path, messages in logs.items():
        source = read(path)
        for message in messages:
            if message not in source:
                yield f"{path} 缺少日志 {message}"


def runtime_settings():
    for variant in ("main", "debug", "release"):
        for path in sorted((ROOT / "android/app/src" / variant).rglob("*")):
            if path.suffix in (".kt", ".java", ".c", ".cpp"):
                yield path, set(re.findall(r'"(DM_[A-Z0-9_]+)"', path.read_text("utf-8")))
    for path in sorted((ROOT / "profiles").rglob("android.tsv")):
        yield path, {item.split("=", 1)[0] for line in path.read_text("utf-8").splitlines()
                     if line.startswith("env\t") for item in line.split()[1:] if item.startswith("DM_")}


def thin(name, clone):
    """Plan 1 replaces the vendored tree by a fork. That stays possible while our diff applies to the full upstream."""
    row = load()[name]
    failed = []
    with tempfile.TemporaryDirectory() as folder:
        env = {"GIT_INDEX_FILE": str(Path(folder, "index"))}
        git("read-tree", row["commit"], cwd=clone, env=env)
        for source, target in row["map"]:
            patch = run("diff", "--binary", f"--relative={target}", row["snapshot"], "--", target).stdout
            if patch and run("apply", "--cached", "--check", *([f"--directory={source}"] if source else []),
                             cwd=clone, env=env, feed=patch).returncode:
                failed.append(target)
    if failed:
        raise SystemExit("does not apply to the full upstream: " + " ".join(failed))
    print(f"PASS our changes to {name} apply to {row['commit'][:12]}")


def delta():
    registered = {line.split("\t")[0] for line in (ROOT / "DELTA.tsv").read_text("utf-8").splitlines()[1:]}
    changed, errors = set(), []
    for name, row in load().items():
        if "snapshot" not in row:
            continue
        files = changes(row)
        changed |= set(files)
        errors += over_limits(name, files, row.get("limits"))
    errors += [f"not registered in DELTA.tsv: {path}" for path in sorted(changed - registered)]
    errors += [f"registered but unchanged: {path}" for path in sorted(registered - changed)]
    if errors:
        raise SystemExit("\n".join(errors))
    print(f"PASS {len(changed)} files differ from their upstreams, all registered")


def changes(row):
    """path -> (is new, added lines, removed lines) for everything that differs from the snapshot."""
    targets = [target for _, target in row["map"]]
    files = {}
    for line in git("diff", "--numstat", "--no-renames", "-z", row["snapshot"], "--", *targets).split("\0")[:-1]:
        added, removed, path = line.split("\t")
        files[path] = (False, count(added), count(removed))
    for path in git("diff", "--name-only", "--no-renames", "--diff-filter=A", "-z", row["snapshot"], "--",
                    *targets).split("\0")[:-1]:
        files[path] = (True, *files[path][1:])
    for path in git("ls-files", "--others", "--exclude-standard", "-z", "--", *targets).split("\0")[:-1]:
        files[path] = (True, 0, 0)
    return files


def over_limits(name, files, limits):
    if not limits:
        return
    new = [path for path, (is_new, _, _) in files.items() if is_new]
    edited = [numbers for is_new, *numbers in files.values() if not is_new]
    yield from (f"{name}: new file {path} is not named {limits['new']}" for path in new
                if not fnmatchcase(Path(path).name, limits["new"]))
    totals = {"files": len(edited), "added": sum(row[0] for row in edited), "removed": sum(row[1] for row in edited)}
    yield from (f"{name}: {key} {total} is over the limit of {limits[key]}" for key, total in totals.items()
                if total > limits[key])


def build(name, row, clone, revision, env=None):
    commit = git("rev-parse", revision + "^{commit}", cwd=clone).strip()
    if "commit" in row:
        require_descendant(clone, row["commit"], commit)
    placed = [entry for line in git("ls-tree", "-r", "-z", commit, cwd=clone).split("\0")[:-1]
              if (entry := place(line, row))]
    parent = row.get("snapshot")
    with tempfile.TemporaryDirectory() as folder:
        # Our objects stay writable; the clone is only read, through the alternates list.
        env = {**AUTHOR, "GIT_ALTERNATE_OBJECT_DIRECTORIES": objects(clone), **(env or {}),
               "GIT_INDEX_FILE": str(Path(folder, "index"))}
        date = git("show", "-s", "--format=%ct +0000", commit, cwd=clone).strip()
        env.update(GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date)
        git("update-index", "-z", "--index-info", feed="".join(placed), env=env)
        tree = git("write-tree", env=env).strip()
        snapshot = git("commit-tree", tree, *(["-p", parent] if parent else []), env=env,
                       feed=f"上游快照 {name} {commit[:12]}\n\n{row['url']}\n").strip()
        if "GIT_OBJECT_DIRECTORY" not in env:
            wanted = git("rev-list", "--objects", snapshot, *(["^" + parent] if parent else []), env=env)
            git("pack-objects", "-q", objects(ROOT) + "/pack/pack", feed=wanted, env=env)
    return snapshot, commit, len(placed)


def require_descendant(clone, old, new):
    """快照以上一次快照为父。候选若缺基线，Git 会把漏掉的上游改动当作回退。"""
    result = run("merge-base", "--is-ancestor", old, new, cwd=clone)
    if result.returncode == 0:
        return
    if result.returncode == 1:
        left, right = git("rev-list", "--left-right", "--count", f"{old}...{new}", cwd=clone).split()
        raise SystemExit(f"候选不含当前基线。基线 {old[:12]} 独有 {left} 个提交，候选 {new[:12]} 独有 {right} 个提交。"
                         "请先在临时克隆里以 main 为第一父合入候选，再用合并后的提交号。")
    error = result.stderr.decode(errors="replace").strip()
    if run("cat-file", "-e", old + "^{commit}", cwd=clone).returncode:
        raise SystemExit(f"上游副本缺少旧提交 {old}，请补全历史。\n{error}")
    raise SystemExit(error)


def place(line, row):
    meta, path = line.split("\t", 1)
    mode, _, blob = meta.split(" ")
    target = next((target + path[len(source):] for source, target in row["map"] if path.startswith(source)), None)
    if target is None or any(fnmatchcase(path, pattern) for pattern in row["drop"]):
        return None
    return f"{mode} {blob}\t{target}\0"


def count(number):
    return 0 if number == "-" else int(number)


def load():
    return json.loads((ROOT / "upstream.json").read_text("utf-8"))


def dump(table):
    return json.dumps(table, ensure_ascii=False, indent=2) + "\n"


def objects(clone):
    return git("rev-parse", "--path-format=absolute", "--git-path", "objects", cwd=clone).strip()


def git(*args, **options):
    done = run(*args, **options)
    if done.returncode:
        raise SystemExit(f"git {args[0]} failed: {done.stderr.decode(errors='replace').strip()}")
    return done.stdout.decode()


def run(*args, cwd=None, feed=None, env=None):
    data = feed.encode() if isinstance(feed, str) else feed
    return subprocess.run(["git", *args], cwd=cwd or ROOT, input=data, capture_output=True,
                          env={**os.environ, **(env or {})})


if __name__ == "__main__":
    main()
