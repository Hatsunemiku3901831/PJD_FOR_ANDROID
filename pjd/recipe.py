"""只读配方，用用户给的 NSO 在内存中复原三份产物。格式见 docs/formats/recipe.md。"""

from hashlib import sha256
from struct import Struct, pack, unpack_from

import lz4.block

MAGIC = b"NXRCP001"
VERSION = 1
FILES = ("patched.bin", "fixups.tsv", "gates.tsv")
HEADER = Struct("<8sI32s16s")
SECTION = Struct("<II32s")
RECORD = Struct("<BI")
LITERAL, COPY, XOR = 1, 2, 3


def apply(raw, data):
    sections = parse(data)
    _, _, expected, build = HEADER.unpack_from(data)
    if sha256(raw).digest() != expected:
        raise ValueError("输入 NSO 的 SHA-256 不符")
    if raw[64:80] != build:
        raise ValueError(f"输入 build ID 不符，需要 {build.hex()}，实际 {raw[64:80].hex()}")
    source = unpack_nso(raw)
    return tuple(_render(name, section, source) for name, section in zip(FILES, sections))


def _render(name, section, source):
    _, digest, records = section
    output = bytearray()
    for kind, size, value, mask in records:
        if kind == LITERAL:
            output.extend(value)
            continue
        if value + size > len(source):
            raise ValueError(f"{name} 输出 {len(output):#x} 的来源 {value:#x}+{size} 越界")
        if kind == COPY:
            output.extend(source[value:value + size])
        else:
            word = unpack_from("<I", source, value)[0]
            verify_xor(word, mask, value)
            output.extend(pack("<I", word ^ mask))
    if sha256(output).digest() != digest:
        raise ValueError(f"{name} 输出 SHA-256 不符")
    return bytes(output)


def verify_xor(word, mask, address):
    # 普通指令只替换 x18/w18，其他可变位限于对应寻址形式的距离域。
    if word & 0xfc000000 == 0x14000000:  # B
        allowed = 0x03ffffff
    elif word & 0x9f000000 == 0x90000000:  # ADRP
        allowed = 0x60ffffe0 | (31 if word & 31 == 18 else 0)
    elif word & 0xff000010 == 0x54000000:  # B.cond
        allowed = 0xffffe0
    elif word & 0x7e000000 in (0x34000000, 0x36000000):  # CBZ/CBNZ 或 TBZ/TBNZ
        allowed = (0x7ffe0 if word & 0x02000000 else 0xffffe0) | (31 if word & 31 == 18 else 0)
    else:
        allowed = sum(31 << bit for bit in (0, 5, 10, 16) if (word >> bit) & 31 == 18)
    if mask & ~allowed:
        raise ValueError(f"输入 {address:#x} 的掩码 {mask:#x} 触及操作码或不允许的字段")


def parse(data):
    cursor = 0

    def take(size):
        nonlocal cursor
        if cursor + size > len(data):
            raise ValueError(f"配方在 {cursor:#x} 截断，需要 {size} 字节")
        cursor += size
        return data[cursor - size:cursor]

    magic, version, _, _ = HEADER.unpack(take(HEADER.size))
    if magic != MAGIC or version != VERSION:
        raise ValueError(f"配方魔数或版本不认，版本 {version}")
    sections = []
    for name in FILES:
        length, count, digest = SECTION.unpack(take(SECTION.size))
        records = []
        written = 0
        for _ in range(count):
            at = cursor
            kind, size = RECORD.unpack(take(RECORD.size))
            if kind not in (LITERAL, COPY, XOR) or (name != FILES[0] and kind != LITERAL):
                raise ValueError(f"配方 {at:#x} 不支持的记录种类 {kind}")
            if not size or written + size > length:
                raise ValueError(f"{name} 在配方 {at:#x} 的输出长度为零或越界")
            source = take(size) if kind == LITERAL else int.from_bytes(take(4), "little")
            if kind == XOR and (size != 4 or source % 4 or written % 4):
                raise ValueError(f"配方 {at:#x} 的异或记录不是对齐的一个字")
            mask = int.from_bytes(take(4), "little") if kind == XOR else 0
            records.append((kind, size, source, mask))
            written += size
        if written != length:
            raise ValueError(f"{name} 输出只有 {written} 字节，需要 {length}")
        sections.append((length, digest, records))
    if cursor != len(data):
        raise ValueError(f"配方 {cursor:#x} 后有多余内容")
    return sections


def unpack_nso(raw):
    """解压到相对于模块基址的虚拟偏移。段间隙补零，末段以后不分配 BSS。"""
    if len(raw) < 256 or raw[:4] != b"NSO0":
        raise ValueError("输入 NSO 头截断或魔数不对")
    source = bytearray()
    for i in range(3):
        offset, address, size = unpack_from("<III", raw, 16 + i * 16)
        compressed = raw[12] & (1 << i)
        length = unpack_from("<I", raw, 96 + i * 4)[0] if compressed else size
        if address < len(source) or offset + length > len(raw):
            raise ValueError(f"NSO 第 {i} 段重叠或越界，文件偏移 {offset:#x}，内存偏移 {address:#x}")
        block = raw[offset:offset + length]
        if compressed:
            try:
                block = lz4.block.decompress(block, uncompressed_size=size)
            except lz4.block.LZ4BlockError as error:
                raise ValueError(f"NSO 第 {i} 段 LZ4 解压失败") from error
            if len(block) != size:
                raise ValueError(f"NSO 第 {i} 段解压长度错误")
        source.extend(bytes(address - len(source)))
        source.extend(block)
    return bytes(source)
