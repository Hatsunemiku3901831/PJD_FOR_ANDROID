"""只看 NSO 和配方，独立检查字面内容、异或指令和观察点的来源。"""

import re
from bisect import bisect_right
from itertools import accumulate, groupby
from struct import iter_unpack, pack, unpack_from

from capstone import CS_ARCH_ARM64, CS_MODE_ARM, Cs

from pjd.recipe import COPY, LITERAL, XOR, parse, unpack_nso

EXEMPT = {0, 0xD503201F}  # 全零填充和 AArch64 NOP 都中断连续匹配。
REGISTER = re.compile(r"\b([wx]\d+)\b")


def check_literals(source, literals):
    """改写前按登记行给出来源错误。成品仍独立对全部模块做一次 audit。"""
    pairs = {}
    for name, offset, block in literals:
        _index_literals(name, offset, block, source, pairs)
    _matches({"main": source}, pairs)


def audit(modules, extra_sources=None):
    """返回每个二字巧合的 (输出模块, 文件偏移, 原模块, 虚拟偏移)。"""
    sources = {name: unpack_nso(raw) for name, (raw, _) in modules.items()}
    sources.update((name, unpack_nso(raw)) for name, raw in (extra_sources or {}).items())
    decoder = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
    pairs = {}
    for name, (_, data) in modules.items():
        (_, _, records), fixups, gates = parse(data)
        _observations(name, records, fixups, gates)
        position = 0
        for literal, run in groupby(records, key=lambda r: r[0] == LITERAL):
            if literal:
                # 不能通过把同一段字面内容分成多条记录来切断匹配。
                block = b"".join(row[2] for row in run)
                _index_literals(name, position, block, sources[name], pairs)
                position += len(block)
            else:
                for kind, size, addr, mask in run:
                    if addr + size > len(sources[name]):
                        raise ValueError(f"{name} 输出 {position:#x} 的来源 {addr:#x} 越界")
                    if kind == XOR and not _permitted(decoder, sources[name], addr, mask):
                        raise ValueError(f"{name} 输出 {position:#x} 的掩码 {mask:#x} 触及操作码或不允许的字段，来源 {addr:#x}")
                    position += size
    return _matches(sources, pairs)


def _index_literals(name, start, block, source, pairs):
    first = (-start) % 4
    end = len(block) - (start + len(block)) % 4
    previous = None
    for i in range(first, end, 4):
        word = unpack_from("<I", block, i)[0]
        if word in EXEMPT:
            previous = None
            continue
        pos = start + i
        if pos + 4 <= len(source) and word == unpack_from("<I", source, pos)[0]:
            raise ValueError(f"{name} 输出 {pos:#x} 的字面指令与原模块同位置相同")
        if previous is not None:
            following = unpack_from("<I", block, i + 4)[0] if i + 4 < end else None
            pairs.setdefault(previous | (word << 32), []).append((name, pos - 4, following))
        previous = word


def _matches(sources, pairs):
    # 原模块无需另建巨大的索引。每份按 0、4 两个起点读八字节，覆盖所有对齐的相邻两字。
    results = []
    if pairs:
        for lib, raw in sources.items():
            for shift in (0, 4):
                end = len(raw) - (len(raw) - shift) % 8
                for i, (pair,) in enumerate(iter_unpack("<Q", memoryview(raw)[shift:end])):
                    if pair not in pairs:
                        continue
                    address = i * 8 + shift
                    third = unpack_from("<I", raw, address + 8)[0] if address + 12 <= len(raw) else None
                    for name, pos, following in pairs[pair]:
                        if third is not None and third not in EXEMPT and third == following:
                            raise ValueError(f"{name} 输出 {pos:#x} 的字面内容连续 3 字与 {lib} 原址 {address:#x} 相同")
                        results.append((name, pos, lib, address))
    return sorted(results)


def _observations(name, records, fixups, gates):
    lines = b"".join(r[2] for r in gates[2]).splitlines()
    sites = [(int(ret, 0), int(src, 0)) for ret, kind, _, src in (line.split(b"\t") for line in lines)
             if kind in (b"obs", b"hook")]
    if not sites:
        return
    layout = dict(line[2:].split(b"\t") for line in b"".join(r[2] for r in fixups[2]).splitlines()
                  if line.startswith(b"# "))
    patch = int(layout[b"PATCH_OFF"], 0)
    base = int(layout[b"FILE_IMAGE_LEN"], 0) if patch < 0 else patch
    starts = list(accumulate((r[1] for r in records), initial=0))
    for ret, src in sites:
        # ret 是恢复 x29、x30 的位置。下一条必须逐字复制该观察点的原指令。
        pos = base + ret - patch + 4
        idx = bisect_right(starts, pos) - 1
        if (ret < patch or idx >= len(records) or pos + 4 > starts[idx + 1] or records[idx][0] != COPY
                or records[idx][2] + pos - starts[idx] != src):
            raise ValueError(f"{name} 观察点 {src:#x} 在输出 {pos:#x} 处未从原位置复制")


def _permitted(decoder, raw, addr, mask):
    """按反汇编的操作数识别寄存器。立即数中的五个位也可能刚好等于 18。"""
    word = unpack_from("<I", raw, addr)[0]
    decoded = next(decoder.disasm_lite(pack("<I", word), 0), None)
    if not decoded:
        return False
    _, _, op, args = decoded
    if op == "b":
        return mask >> 26 == 0
    if op.startswith("b."):
        return not mask & ~(0x7FFFF << 5)
    # 先扣除各自可改的距离位。TBZ 的测试位号仍保留，ADRP 的距离分成两段。
    if op in ("cbz", "cbnz"):
        mask &= ~(0x7FFFF << 5)
    elif op in ("tbz", "tbnz"):
        mask &= ~(0x3FFF << 5)
    elif op == "adrp":
        mask &= ~((3 << 29) | (0x7FFFF << 5))
    if not mask:
        return True
    # 不同编码可能同为 mov 的别名。先限定寄存器域，再检查实际改变的操作数。
    if mask & ~0x001F7FFF or any((mask >> bit) & 31 and (word >> bit) & 31 != 18 for bit in (0, 5, 10, 16)):
        return False
    changed = next(decoder.disasm_lite(pack("<I", word ^ mask), 0), None)
    if not changed or op != changed[2] or args == changed[3]:
        return False
    before, after = REGISTER.split(args), REGISTER.split(changed[3])
    return len(before) == len(after) and all(
        a == b or (a in ("x18", "w18") and b.startswith(a[0])) for a, b in zip(before, after)
    )
