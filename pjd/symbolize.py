"""把 Android 崩溃栈里的相对 PC 还原到未剥符号库的源码行。"""

import argparse
import re
import subprocess
import sys
from pathlib import Path

from pjd.config import load
from pjd.toolchain import LLVM, wsl_command


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path, help="logcat -b crash 的 UTF-8 文本")
    parser.add_argument("library", type=Path, help="同一构建未剥符号的 .so")
    args = parser.parse_args()
    try:
        print(resolve(load(), args.log.read_text("utf-8-sig"), args.library))
    except (OSError, ValueError) as error:
        raise SystemExit(str(error)) from error


def resolve(cfg, text, library):
    entries = list(frames(text, library.name))
    if not entries:
        raise ValueError(f"没有找到 {library.name} 的崩溃帧")
    ids = {value for _, _, value in entries if value}
    if ids:
        actual = build_id(cfg, library)
        if ids != {actual}:
            expected = ", ".join(sorted(ids))
            raise ValueError(f"{library.name} 的 build ID 不一致，崩溃栈 {expected}，符号文件 {actual or '缺失'}")
    result = lookup(cfg, library, [hex(pc) for _, pc, _ in entries])
    if not re.search(r":\d*[1-9]\d*:\d+\b", result):
        raise ValueError(f"{library} 没有可用源码行号，请指定未剥符号的同名库")
    return result.strip()


def frames(text, name):
    # Android 已将 pc 换算成库内地址。APK 后缀的 offset 不参与加减。
    for line in text.splitlines():
        row = re.search(r"#(\d+)\s+pc\s+([a-fA-F0-9]+)\s+(\S+)", line)
        if not row or re.split("[/!]", row[3])[-1] != name:
            continue
        marker = re.search(r"\(BuildId:\s*([a-fA-F0-9]+)\)", line)
        yield int(row[1]), int(row[2], 16), marker[1].lower() if marker else ""


def build_id(cfg, library):
    readelf = cfg.tools["ndkRuntime"] / LLVM / "llvm-readelf.exe"
    notes = subprocess.check_output([readelf, "-n", library], timeout=10, encoding="utf-8")
    found = re.search(r"Build ID:\s*([a-fA-F0-9]+)", notes)
    return found[1].lower() if found else ""


def lookup(cfg, library, addresses):
    llvm = cfg.tools["ndkRuntime"] / LLVM / "llvm-symbolizer.exe"
    raw = subprocess.check_output([llvm, "--addresses", "--no-demangle", "--inlines", "-e", library, *addresses],
                                  timeout=30)
    demangle = cfg.executable("swift").with_name("swift-demangle")
    command = wsl_command(cfg.tools, demangle, "--compact")
    return subprocess.check_output(command, input=raw, timeout=30).decode("utf-8")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
