"""Swift 的电脑端、安卓命令行和试验应用共用的自制样本与独立对照。"""

import base64
import gzip
import hashlib
import json
import random
import struct
import subprocess
import sys
import zlib
from concurrent.futures import ThreadPoolExecutor
from zipfile import ZipFile, ZipInfo

from pjd.config import load
from pjd.toolchain import wsl_command

SEED = 20261227
VALUE = {"数值": [1e16, 5e-324, -0.0], "日本語": "自制🎵", "a": [True, None, 17]}
TEXT = "中文と日本語\n".encode()
FARC = bytes(range(256)) * 7
PLATFORMS = ("linux-debug", "linux-release", "cli-debug", "cli-release", "app-debug", "app-release")


def prepare(cfg):
    root = cfg.build / "S2/input"
    root.mkdir(parents=True, exist_ok=True)
    rng = random.Random(SEED)
    with (root / "random.bin").open("wb") as output:
        for _ in range(100):
            output.write(rng.randbytes(1_000_000))
    with ZipFile(root / "names.zip", "w") as z:
        for name in ("目录/歌曲.txt", "仮名/ひらがな.bin"):
            z.writestr(ZipInfo(name), TEXT)
    (root / "sample.7z").write_bytes(seven())
    (root / "sample.rar").write_bytes(rar())
    packed = gzip.compress(FARC, mtime=0)
    offset = 25 + len(b"item.bin")
    (root / "item.farc").write_bytes(struct.pack(">4sII9sIII", b"FArC", offset - 8, 1, b"item.bin",
                                                offset, len(packed), len(FARC)) + packed)
    (root / "trial.dsc").write_bytes(words(0x13120420, 1, 0, 2, 0, -5, 0, 0, 25, 1, 50, 0))
    (root / "base.txt").write_bytes(b"pv_001.name=A\npv_004.name=D\n")
    (root / "part.txt").write_bytes(b"pv_003.name=C\npv_002.name=B\n")
    (root / "bad.bin").write_bytes(b"sample")
    requests = {
        "json": dict(kind="json", value=VALUE),
        "digest": dict(kind="digest", path="random.bin"),
        "zip": dict(kind="archive", path="names.zip"),
        "seven": dict(kind="archive", path="sample.7z"),
        "rar": dict(kind="archive", path="sample.rar"),
        "farc": dict(kind="farc", path="item.farc"),
        "chart": dict(kind="chart", path="trial.dsc", movie=False),
        "catalog": dict(kind="catalog", path="base.txt", parts=["part.txt"]),
        "bad-farc": dict(kind="farc", path="bad.bin"),
        "bad-chart": dict(kind="chart", path="bad.bin", movie=False),
        "bad-relative": dict(kind="relative", path="a//b"),
    }
    return [(name, b"device-check\n" + canonical(value)) for name, value in requests.items()]


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def words(*values):
    return struct.pack(f"<{len(values)}i", *values)


def seven():
    """单文件 7z，Copy 编码，名称池 UTF-16LE，长度均小于 128。"""
    name = "seven.txt\0".encode("utf-16le")
    length = bytes([len(TEXT)])
    index = (b"\x01\x04\x06\0\x01\x09" + length + b"\0"
             + b"\x07\x0b\x01\0\x01\x01\0\x0c" + length
             + b"\x0a\x01" + struct.pack("<I", zlib.crc32(TEXT)) + b"\0\x08\0\0"
             + b"\x05\x01\x11" + bytes([len(name) + 1]) + b"\0" + name + bytes(2))
    start = struct.pack("<QQI", len(TEXT), len(index), zlib.crc32(index))
    return b"7z\xbc\xaf\x27\x1c\0\x04" + struct.pack("<I", zlib.crc32(start)) + start + TEXT + index


def rar():
    """自制 RAR4 的存储模式，单文件，无压缩。"""
    def header(kind, flags, body):
        data = struct.pack("<BHH", kind, flags, len(body) + 7) + body
        return struct.pack("<H", zlib.crc32(data) & 65535) + data

    name = b"rar.txt"
    row = struct.pack("<IIBIIBBHI", len(TEXT), len(TEXT), 3, zlib.crc32(TEXT), 0x50210000,
                      20, 0x30, len(name), 0o100644) + name
    return b"Rar!\x1a\x07\0" + header(0x73, 0, bytes(6)) + header(0x74, 0x8000, row) + TEXT + header(0x7b, 0, b"")


def host(cfg, requests, mode):
    work = cfg.build / "S2/input"
    dest = cfg.logs / "S2" / f"linux-{mode}" / "responses"
    dest.mkdir(parents=True, exist_ok=True)
    binary = cfg.build / "modkit/linux" / mode / "pjdmod"
    path = subprocess.check_output(wsl_command(cfg.tools, "wslpath", "-a", binary.as_posix()),
                                   timeout=10).decode().strip()
    for name, request in requests:
        operation, data = request.split(b"\n", 1)
        done = subprocess.run(wsl_command(cfg.tools, path, operation.decode()), cwd=work, input=data,
                              capture_output=True, timeout=90)
        result = bytes([done.returncode]) + (done.stderr if done.returncode else done.stdout)
        (dest / name).write_bytes(result)


def verify(cfg, requests, platforms=PLATFORMS):
    root = cfg.build / "S2/input"
    with (root / "random.bin").open("rb") as file:
        sha = hashlib.file_digest(file, "sha256").hexdigest()
    with ZipFile(root / "names.zip") as z:
        names = z.namelist()
    expected = {"json": {"hash": hashlib.sha256(canonical(VALUE)).hexdigest(), "value": VALUE},
                "digest": {"hash": sha}}
    for kind, items in (("zip", names), ("seven", ["seven.txt"]), ("rar", ["rar.txt"])):
        expected[kind] = {"files": {s: {"bytes": len(TEXT), "sha256": hashlib.sha256(TEXT).hexdigest()}
                                    for s in items}}
    expected["chart"] = {"data": base64.b64encode(words(0x13120420, 1, 0, 14, 1, 4, 0, 0, 25, 67, 1, 68, 1,
                                                        1, 50, 0)).decode()}
    expected["catalog"] = {"data": base64.b64encode(b"pv_001.name=A\npv_002.name=B\npv_003.name=C\npv_004.name=D\n").decode()}
    for name, _ in requests:
        answers = [(cfg.logs / "S2" / platform / "responses" / name).read_bytes() for platform in platforms]
        first = answers[0]
        for platform, answer in zip(platforms, answers):
            if answer != first:
                raise ValueError(f"{platform} 的 {name} 输出与 {platforms[0]} 不同")
        print(name, len(answers), hashlib.sha256(first).hexdigest(), first[0], flush=True)
        if name.startswith("bad-"):
            if first[0] != 1 or not first[1:].strip():
                raise ValueError(f"{name} 应拒收并报错")
            continue
        if first[0]:
            raise ValueError(f"{name} 返回 {first[1:256].decode('utf-8', 'replace')}")
        result = json.loads(first[1:])
        if name == "farc":
            archive = base64.b64decode(result["data"])
            if result["name"] != "item.bin" or archive[:4] != b"FArC" or gzip.decompress(archive[33:]) != FARC:
                raise ValueError("FArC 回读不同")
        elif result != expected[name]:
            raise ValueError(f"{name} 和独立结果不同，实际 {result}，期望 {expected[name]}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    cfg = load()
    requests = prepare(cfg)
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda mode: host(cfg, requests, mode), ("debug", "release")))
    verify(cfg, requests, PLATFORMS[:2])
    print("ALL PASS")
