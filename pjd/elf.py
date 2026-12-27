"""从 Android 动态库的 ELF 程序头核对 NDK 和 16 KiB 页对齐。"""

import struct
from pathlib import Path

LOAD, NOTE, GNU_RELRO = 1, 4, 0x6474E552
PAGE = 0x4000


def check_elf(path: Path, ndk: str | None) -> None:
    """ndk 使用 source.properties 的 Pkg.Revision，传 None 时仅查架构和对齐。"""
    try:
        with path.open("rb") as stream:
            errors = list(_problems(stream, ndk))
    except (OSError, struct.error) as error:
        raise ValueError(f"{path} 读取 ELF 失败，{error}") from error
    if errors:
        raise ValueError(f"{path} " + "，".join(errors))


def _problems(stream, ndk):
    header = stream.read(64)
    if header[:6] != b"\x7fELF\x02\x01" or struct.unpack_from("<HH", header, 16) != (3, 183):
        yield "需要 AArch64 小端 ELF64 动态库"
        return
    table, size, count = struct.unpack_from("<Q14xHH", header, 32)
    if size != 56:
        yield f"ELF 程序头长度错误 {size}"
        return
    stream.seek(table)
    segments = list(struct.iter_unpack("<II6Q", stream.read(size * count)))
    if len(segments) != count:
        yield "ELF 程序头截断"
        return
    ident = None
    for index, (kind, _, offset, addr, _, filesz, memsz, align) in enumerate(segments):
        if kind == LOAD and align != PAGE:
            yield f"LOAD[{index}] 对齐 {align:#x}，需要 {PAGE:#x}"
        elif kind == GNU_RELRO and (addr + memsz) % PAGE:
            yield f"GNU_RELRO[{index}] 末尾 {addr + memsz:#x} 未按 {PAGE:#x} 对齐"
        elif kind == NOTE and ndk is not None:
            stream.seek(offset)
            ident = _android_note(stream.read(filesz)) or ident
    for kind, name in ((LOAD, "LOAD"), (GNU_RELRO, "GNU_RELRO")):
        if not any(segment[0] == kind for segment in segments):
            yield f"缺少 {name} 段"
    if ndk is not None:
        major, minor, build = ndk.split(".")
        release = "r" + major + (chr(ord("a") + int(minor)) if minor != "0" else "")
        expected = f"{release} {build}"
        if ident != expected:
            yield f".note.android.ident 需要 {expected}，实际为 {ident or '未找到'}"


def _android_note(data):
    """同一 PT_NOTE 可有多条记录，名称和描述分别向上补齐到四字节。"""
    pos = 0
    while pos < len(data):
        namesz, descsz, kind = struct.unpack_from("<III", data, pos)
        name = pos + 12
        desc = name + ((namesz + 3) & ~3)
        if kind == 1 and data[name:name + namesz] == b"Android\0" and descsz >= 132:
            fields = struct.unpack_from("<4x64s64s", data, desc)
            return " ".join(field.rstrip(b"\0").decode("ascii", "replace") for field in fields)
        pos = desc + ((descsz + 3) & ~3)
