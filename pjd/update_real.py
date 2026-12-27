"""本机独立复验两份更新。仅引用指定样本，生成的旧版与增量包留在 private/lab/K12。"""

import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from pjd import config, library_check
from pjd.library_check import require

CASES = {"Restore Cut Songs": (19, 3), "Hyperbole Song Pack": (914, 6)}
DB = "rom/mod_pv_db.txt"


def samples(source, work, original):
    old, patch = work / "old", work / "patch"
    rows = (source / DB).read_bytes().splitlines(keepends=True)
    marker = f"pv_{original:03}.".encode()
    selected = [row for row in rows if row.removeprefix(b"\xef\xbb\xbf").startswith(marker)]
    changed = {row.partition(b"=")[2].strip().decode() for row in selected
               if b".script_file_name=" in row or b".song_file_name=" in row}
    require(changed and all(re.fullmatch(r"rom/(?:script/[^/\\:]+\.dsc|sound/song/[^/\\:]+\.ogg)", name)
                            for name in changed), "样本的谱或音轨路径已变")
    files = library_check._files(source)
    require(changed <= files.keys(), "样本缺少选中歌曲的文件")
    for name, path in files.items():
        require(not path.is_symlink(), "真实样本不应含链接")
        for target in (patch, old):
            if name != "config.toml" and (name == DB or name in changed) != (target == patch):
                continue
            dest = target / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.hardlink_to(path)
    # 只新建缺歌的那张表，其他输入均为只读硬链接。
    with (old / DB).open("xb") as output:
        output.writelines(row for row in rows if row not in selected)
    return len(changed)


def snapshot(library):
    return {key: library_check._digest(path) for key, path in library_check._files(library).items()}


def files(library, pack, prior=None, patch=None):
    key = pack["input"]
    index = library / "files" / key / "index.json"
    require(hashlib.sha256(index.read_bytes().removesuffix(b"\n")).hexdigest() == key, "清单摘要不符")
    records = json.loads(index.read_bytes())
    # 两份真实样本只有一个常规根，不应出现移根后的追加段。
    require(records.get("format") != "pjdfa-update/1", "单根更新出现了多余的继承项")
    for name, row in records.items():
        owner = row.pop("from", key)
        require(owner == (key if prior is None or (patch / name).is_file() else prior), "更新后的原件出处不符")
        target = library / "files" / owner / "data" / name
        require(row["bytes"] == target.stat().st_size and library_check._digest(target) == row["sha256"],
                "库中保留的实物与记录不符")
    return records


def verify(kit, base, root, source, variant, original, total):
    library = root / "direct"
    library.mkdir()
    media = root / "media"
    media.mkdir()
    identity = library_check._identity(source)
    expected, _ = library_check._charts(source, identity)

    def call(operation, **fields):
        return kit.call(operation, mods=library, base=base, **fields)

    def receive(folder, when, numbers):
        result = call("import", source=folder, available=shutil.disk_usage(root).free, media=media, imported=str(when))
        require(len(result["packs"]) == 1, "收包数量不符")
        report = result["packs"][0]
        require(report["id"] == identity and report["result"] in {"imported", "updated"}, "更新身份或状态不符")
        current, = call("list")["packs"]
        require(current["input"] == report["input"], "列表和导入报告指向不同的原件")
        for pack in report, current:
            actual = {row["original"]: row["revision"] for row in pack["songs"] if row["status"] == "ok"}
            require(len(pack["songs"]) == len(numbers) and actual == {n: expected[n][1] for n in numbers},
                    "歌单、修订或选谱与独立复算不一致")
        return report

    require(len(expected) == total and original in expected, "原始样本歌单发生了变化")
    short = set(expected) - {original}
    whole = receive(source, 0, expected)
    direct = files(library, whole)
    library_check.originals(library, source, identity)
    # 从另一个空库开始，完整包留下的登记、原件和转换缓存都不能帮助补丁通过。
    library = root / "mods"
    library.mkdir()
    prior = receive(variant / "old", 1, short)
    patch = variant / "patch"
    merged = receive(patch, 2, expected)
    require(merged["updateRule"] == "U04" and any("这是更新包" in text for text in merged["notes"]), "缺引用更新未合并")
    for field in ("original", "status", "charts", "revision"):
        require([row[field] for row in whole["songs"]] == [row[field] for row in merged["songs"]],
                "增量更新后与完整原包的歌单或谱面不同")
    require(files(library, merged, prior["input"], patch) == direct, "合成的文件记录与完整原包不同")
    before = snapshot(library)
    receive(patch, 3, expected)
    require(before == snapshot(library), "相同补丁重导更改了库")
    ledger = (library / "ledger.json").read_bytes()
    less = receive(variant / "old", 4, short)
    require("updateRule" not in less and less["input"] == prior["input"], "较小的完整版本没有整包换")
    require(f"更新后少了 {original}，旧成绩仍保留" in less["notes"], "缺少原号未列出")
    require((library / "ledger.json").read_bytes() == ledger and
            any(row["original"] == original for row in json.loads(ledger)["songs"]), "旧成绩登记没有保留")
    print(f"{source.name} 原号 {original}，{total - 1} → {total} → {total - 1}，"
          f"{len(direct)} 份记录及实物一致，重导不变，退版后登记仍在", flush=True)


def worker(request):
    kit = library_check.Kit()
    require(kit.version == request["kit"], "动态库与源码摘要不符")
    with tempfile.TemporaryDirectory(prefix="pjdfa-k12-") as temp:
        private = Path(temp) / "private"
        private.mkdir()
        result = kit.call("base", images=request["images"], profile=config.PROFILE, kit=kit.version,
                          selected=request["selected"], out=private)
        for name, (original, total) in CASES.items():
            with tempfile.TemporaryDirectory(dir=private) as root:
                verify(kit, private / result["key"], Path(root), Path(request["mods"]) / name,
                       Path(request["samples"]) / name, original, total)


def run():
    from pjd.toolchain import wsl_command

    cfg = config.load()
    lab = cfg.root / "private/lab/K12"
    lab.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="samples-", dir=lab))
    for name, (original, total) in CASES.items():
        count = samples(cfg.mods / name, work / name, original)
        print(f"{name} 由 {total} 首去掉原号 {original} 的谱与音轨 {count} 件", flush=True)
    payload, args = library_check.kernel_request(cfg, with_mods=True)
    payload["samples"] = subprocess.check_output(wsl_command(cfg.tools, "wslpath", "-a", work.as_posix()),
                                                  encoding="utf-8", timeout=10).strip()
    subprocess.run([*args, "pjd.update_real", "_worker"], cwd=cfg.root, input=json.dumps(payload).encode(),
                   timeout=260, check=True)
    print(f"内核 {payload['kit'][:12]}，样本 {work.relative_to(cfg.root)}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    if sys.argv[1:] == ["_worker"]:
        worker(json.load(sys.stdin))
    else:
        run()
