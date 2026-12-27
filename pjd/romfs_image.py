"""DMROMFS1 的顺序写入和索引读取，布局沿用 PJDIOS。"""

import os
import shutil
import struct
from pathlib import Path

MAGIC = b"DMROMFS1"
HEAD = struct.Struct("<8sQQQ")
ENT = struct.Struct("<QQIHBB")


def entries(src):
    """按广度优先展开，子项按 UTF-8 字节排序。采集长度时一并排定文件偏移。"""
    items = [[b"", src, True, 0, 0]]
    offset = HEAD.size
    for item in items:
        _, path, directory, _, _ = item
        if not directory:
            item[3] = offset
            offset += item[4]
            continue
        start = len(items)
        with os.scandir(path) as scan:
            for child in sorted(scan, key=lambda entry: entry.name.encode()):
                is_dir = child.is_dir()
                if not is_dir and child.name == ".listing":
                    continue
                name = child.name.encode()
                if len(name) > 768:
                    raise ValueError(f"{child.path} 名字超过 768 字节")
                items.append([name, child.path, is_dir, 0, 0 if is_dir else child.stat().st_size])
        item[3:] = start, len(items) - start
    return items


def layout(items, end):
    pool, index = bytearray(), bytearray()
    for name, _, directory, a, b in items:
        index += ENT.pack(a, b, len(pool), len(name), 0 if directory else 1, 0)
        pool += name
    index += pool
    return HEAD.pack(MAGIC, end, len(index), len(items)), bytes(index)


def copy_file(path, out):
    with open(path, "rb") as src:
        shutil.copyfileobj(src, out, 8 << 20)


def pack(src, dst, verify=None):
    """先写临时文件。若提供清单检查，检查通过后才替换目录项。"""
    items = entries(src)
    end = HEAD.size + sum(size for _, _, directory, _, size in items if not directory)
    head, index = layout(items, end)
    dst = Path(dst)
    part = dst.with_name(dst.name + ".part")
    try:
        with part.open("wb") as out:
            out.write(head)
            for _, path, directory, offset, size in items:
                if not directory:
                    copy_file(path, out)
                    if out.tell() != offset + size:
                        raise ValueError(f"{path} 写入时大小变化，需要 {size} 字节，实际 {out.tell() - offset}")
            out.write(index)
        if verify:
            verify(part)
        part.replace(dst)
    finally:
        part.unlink(missing_ok=True)
    return len(items)


def read_table(path):
    with path.open("rb") as src:
        head = src.read(HEAD.size)
        if len(head) != HEAD.size:
            raise ValueError(f"{path} 镜像头截断，只有 {len(head)} 字节")
        magic, offset, size, count = HEAD.unpack(head)
        if magic != MAGIC:
            raise ValueError(f"{path} 魔数错误，需要 {MAGIC!r}，实际 {magic!r}")
        length = os.fstat(src.fileno()).st_size
        if offset < HEAD.size or offset + size != length or count == 0 or count * ENT.size > size:
            raise ValueError(f"{path} 索引越界，偏移 {offset}，大小 {size}，条目 {count}，文件长度 {length}")
        src.seek(offset)
        return head, src.read(size)


def read_index(path):
    """展开为相对路径到 (是否目录, 数据起点, 长度) 的映射，不读取文件内容。"""
    head, raw = read_table(Path(path))
    _, end, _, count = HEAD.unpack(head)
    pool = raw[count * ENT.size:]
    paths = [""]
    result = {}
    for key in range(count):
        if key >= len(paths):
            raise ValueError(f"{path} 索引第 {key} 项不属于任何目录")
        start, size, _, length, kind, flags = ENT.unpack_from(raw, key * ENT.size)
        name = paths[key]
        if key == 0 and (kind or length):
            raise ValueError(f"{path} 索引第 0 项不是空名根目录")
        if kind == 1:
            if start < HEAD.size or start + size > end or flags > 1:
                raise ValueError(f"{path} 第 {key} 项 {name} 文件数据或标志错误")
            result[name] = False, start, size
            continue
        if kind or flags or start != len(paths) or start + size > count:
            raise ValueError(f"{path} 第 {key} 项 {name} 目录类型或子项范围错误")
        if name:
            result[name] = True, 0, 0
        previous = b""
        for child in range(start, start + size):
            _, _, pos, length, _, _ = ENT.unpack_from(raw, child * ENT.size)
            value = pool[pos:pos + length]
            if (not 1 <= length <= 768 or len(value) != length or value in (b".", b"..") or
                    b"/" in value or b"\0" in value or value <= previous):
                raise ValueError(f"{path} 第 {child} 项名字范围、内容或次序错误")
            try:
                paths.append((name + "/" if name else "") + value.decode())
            except UnicodeDecodeError as error:
                raise ValueError(f"{path} 第 {child} 项名字不是 UTF-8") from error
            previous = value
    return result
