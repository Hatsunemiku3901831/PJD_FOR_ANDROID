"""在 WSL2 里从指定的 DMROMFS1 镜像做原版底。"""

import hashlib
import json
import subprocess

from pjd import config, inputs, manifest, modkit
from pjd.toolchain import wsl_command


def kernel_digest(cfg):
    """只收内核源码和会改变底的版本事实。镜像由 Swift 按实际选择的清单行另算。"""
    root = cfg.root / "modkit"
    files = [root / "Package.swift", cfg.profile / "game.tsv", cfg.profile / "modkit.json"]
    for sub in ("Sources", "Vendor"):
        files.extend(p for p in (root / sub).rglob("*") if p.is_file())
    sha = hashlib.sha256()
    for path in sorted(files, key=lambda p: p.relative_to(cfg.root).as_posix()):
        sha.update(path.relative_to(cfg.root).as_posix().encode() + b"\0")
        sha.update(bytes.fromhex(manifest.digest(path)))
    return sha.hexdigest()


def prepare(cfg):
    executable = modkit.build(cfg, android=False, release=True)
    images = subprocess.check_output(wsl_command(cfg.tools, "wslpath", "-a", cfg.images.as_posix()),
                                     timeout=10, encoding="utf-8").strip()
    request = dict(images=images, profile=cfg.profile.relative_to(cfg.root).as_posix(), kit=kernel_digest(cfg))
    return executable.relative_to(cfg.root).as_posix(), request


def make(cfg, tool, selection, out):
    executable, request = tool
    data = dict(request, selected=selection, out=out.relative_to(cfg.root).as_posix())
    command = wsl_command(cfg.tools, "/usr/bin/time", "-f", "%e s, %M KiB RSS", executable, "device-base")
    result = subprocess.run(command, cwd=cfg.root, input=json.dumps(data).encode(), capture_output=True, timeout=120)
    details = result.stderr.decode("utf-8", "replace").strip()
    if result.returncode:
        raise ValueError(f"生成原版底失败，{details}")
    root = out / json.loads(result.stdout)["key"]
    return root, details


def run(args):
    cfg = config.load()
    selected = [r["name"] for r in inputs.image_rows(cfg.profile) if r["name"] != "romfs"]
    root, metrics = make(cfg, prepare(cfg), selected, cfg.build / "base")
    print(f"原版底 {root}，{metrics}")
