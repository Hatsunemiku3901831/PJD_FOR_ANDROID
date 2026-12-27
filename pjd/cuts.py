"""K13，使用本工程的自制底和单曲包，在独立 Linux 进程逐次中断。"""

import argparse
import hashlib
import subprocess
import sys
import tempfile
from pathlib import Path

from pjd import config, modkit
from pjd.toolchain import wsl_command


def run(selected):
    cfg = config.load()
    out = cfg.build / "cuts"
    out.mkdir(parents=True, exist_ok=True)
    directory = subprocess.check_output(wsl_command(cfg.tools, "wslpath", "-a", out.as_posix()),
                                        encoding="utf-8", timeout=10).strip()
    source = "modkit/Tests/cuts/observe.c"
    version = hashlib.sha256((cfg.root / source).read_bytes()).hexdigest()[:12]
    obj = directory + f"/observe-{version}.o"
    subprocess.run(wsl_command(cfg.tools, "cc", "-fPIC", "-Wall", "-Werror", "-c", source,
                               "-o", obj), cwd=cfg.root, check=True, timeout=15)
    flags = ("--jobs", "6", "-Xswiftc", "-O", "-Xswiftc", "-DPJD_CUTS",
             "-Xlinker", obj, "-Xlinker", "--export-dynamic")
    # 独立缓存，不影响正常的命令行、单测或 Android 库。C 观察器只链入这次验收的可执行文件。
    with tempfile.TemporaryDirectory(dir=out) as staging:
        fixture = directory + "/" + Path(staging).name
        modkit.swift(cfg, "test", *flags, "--filter", "AndroidWorkFixtureTests", cuts=True, fixture=fixture)
        modkit.swift(cfg, "build", "--product", "pjdmod", *flags, cuts=True)
        folder = modkit.swift(cfg, "build", "--show-bin-path", *flags, cuts=True, capture=True)
        subprocess.run(wsl_command(cfg.tools, "python3", "-B", "modkit/Tests/cuts/check.py", folder + "/pjdmod",
                                   fixture, *selected), cwd=cfg.root, check=True, timeout=150)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("shard", nargs="*", help="留空时并行跑全部操作")
    run(parser.parse_args().shard)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    main()
