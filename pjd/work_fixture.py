"""用内核现有的自制原版底和单曲包验证工作进程。"""

import shutil
import subprocess
import tempfile
from pathlib import Path
from zipfile import ZipFile, ZipInfo

from pjd import modkit
from pjd.toolchain import wsl_command


def prepare(cfg, out: Path):
    """生成 base/ 和 pack.zip。长应答和大包按需另做。"""
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        root = Path(tmp).resolve()
        folder = subprocess.check_output(wsl_command(cfg.tools, "wslpath", "-a", root.as_posix()),
                                         timeout=10, encoding="utf-8").strip()
        modkit.swift(cfg, "test", "--filter", "AndroidWorkFixtureTests", fixture=folder)
        with ZipFile(root / "pack.zip", "w") as archive:
            for path in sorted((root / "Sample").rglob("*")):
                if path.is_file():
                    archive.writestr(_entry(path.relative_to(root).as_posix()), path.read_bytes())
        shutil.copytree(root / "base", out / "base", dirs_exist_ok=True)
        (root / "pack.zip").replace(out / "pack.zip")


def _entry(name):
    # 固定 ZIP 时间、文件类型和权限，不写机器目录。
    info = ZipInfo(name)
    info.create_system = 3
    info.external_attr = 0o100644 << 16
    return info


def large_pack(out: Path):
    """在已生成的包中追加不压缩的 1 GiB 文件。解包和校验会读完它，转制只取单曲。"""
    path = out / "large.zip"
    shutil.copyfile(out / "pack.zip", path)
    with ZipFile(path, "a") as archive, archive.open(_entry("Sample/padding.bin"), "w") as member:
        block = bytes(1 << 20)
        for _ in range(1024):
            member.write(block)
    return path


def large_reply(out: Path):
    """返回独立的 mods 目录，用 device-list 取得超过 256 KiB 的 UTF-8 应答。"""
    mods = out / "reply-mods"
    mods.mkdir(parents=True, exist_ok=True)
    (mods / "boot-error.txt").write_bytes("自制长应答\U0001f3b5\n".encode() * 16384)
    return mods
