"""调试部署。电脑做底，应用私有目录核对全部文件后才发布。"""

import argparse
import json
import shlex
import tarfile
import tempfile
import time
from pathlib import Path

from pjd import base, config, inputs, library_check, manifest, phone
from pjd.apk import PACKAGE
from pjd.play_device import as_app


def prepare(cfg, body=False):
    dlc = [] if body else [row["name"] for row in inputs.image_rows(cfg.profile) if row["name"] != "romfs"]
    root, metrics = base.make(cfg, base.prepare(cfg), dlc, cfg.build / "base")
    print(f"底 {root.name}，{len(dlc)} 份 DLC，{metrics}")
    return root


def publish(target, work, source, destination):
    files = {path.relative_to(source).as_posix(): path for path in source.rglob("*") if path.is_file()}
    expected = {name: manifest.digest(path) for name, path in files.items()}
    if target.shell(as_app(f"if [ -e {destination} ]; then echo present; fi")).strip():
        _check(target, destination, expected)
        return
    target.cool()
    serial = time.time_ns()
    staged = f"{destination}.part-{serial}"
    remote = f"/data/local/tmp/pjdfa-mount-{serial}.tar"
    with tempfile.TemporaryDirectory(dir=work) as temp:
        bundle = Path(temp) / "mount.tar"
        with tarfile.open(bundle, "w", format=tarfile.GNU_FORMAT, dereference=True) as archive:
            for name, path in files.items():
                archive.add(path, arcname=name, recursive=False)
        try:
            target.push(bundle, remote)
            target.shell(f"cat {remote} | " + as_app(f"mkdir -p {staged} && cd {staged} && tar -xf -"), timeout=90)
        finally:
            target.shell(f"rm -f {remote}")
    _check(target, staged, expected)
    target.shell(as_app(f"mv {staged} {destination}"))


def _check(target, directory, expected):
    command = f"cd {directory} && find . -type f -print0 | xargs -0 -r -n 64 sha256sum"
    output = target.shell(as_app(command), timeout=90)
    found = {}
    for line in output.splitlines():
        digest, path = line.split(maxsplit=1)
        found[path.removeprefix("./")] = digest
    for name in sorted(found.keys() | expected.keys()):
        if found.get(name) != expected.get(name):
            raise ValueError(f"{directory}/{name} 缺失、多余或 SHA-256 不符，保留现场")
    print(f"已核对 {directory} 的 {len(found)} 份文件")


def stage_layer(layer, folder, key):
    """只接自包含的试验层。用硬链接按发布布局核对底键、清单、路径和三表。"""
    doc = json.loads((layer / "result.json").read_text("utf-8"))
    folder.mkdir(parents=True)
    for name in ["result.json", *doc["files"]]:
        if ":" in name or "\\" in name or name.startswith("/") or ".." in name.split("/"):
            raise ValueError(f"测试层须自带全部实物，路径不符 {name}")
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.hardlink_to(layer / name)
    library_check.verify(folder, key, doc["packs"])


def main():
    from pjd.deploy import pending_thumbnail, push

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--body", action="store_true", help="仅挂本体的底")
    parser.add_argument("--layer", type=Path, help="含 result.json 的独立试验层")
    args = parser.parse_args()
    cfg = config.load()
    root = prepare(cfg, args.body)
    target = phone.connect(cfg, log_card="C7")
    with target.stage("部署原版底与测试层", 300):
        if target.shell(f"pidof {PACKAGE}:game {PACKAGE}:work", check=False).strip():
            raise ValueError("游戏或工作进程仍在运行，保留现场")
        if args.body:
            empty = f"{phone.ROOT}/game/empty-aoc"
            if target.shell(f"mkdir -p {empty} && ls -A {empty}").strip():
                raise ValueError(f"临时 DLC 目录非空，保留现场 {empty}")
        thumbnail = pending_thumbnail(target, root)
        publish(target, cfg.build, root, f"files/base/{root.name}")
        if args.layer:
            mods = "files/test/mods-body" if args.body else "files/test/mods"
            relative = f"applied/{time.time_ns()}"
            with tempfile.TemporaryDirectory(dir=cfg.build) as temp:
                folder = Path(temp) / relative
                stage_layer(args.layer, folder, root.name)
                publish(target, cfg.build, folder, f"{mods}/{relative}")
        if thumbnail:
            push(target, cfg.build, thumbnail)
        if args.layer:
            current = json.dumps({"result": relative + "/result.json"})
            target.shell(as_app(f"cd {mods} && printf %s {shlex.quote(current)} > current.new && mv current.new current"))
            print(f"测试层 {mods}/{relative}")


if __name__ == "__main__":
    main()
