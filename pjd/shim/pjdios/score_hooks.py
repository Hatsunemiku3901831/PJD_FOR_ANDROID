"""与 PJDIOS 的 verify_words 一样，核观察点、传参和全段登记调用集合。"""

import struct as _struct

from . import common as _common


def sites():
    return _common.hook_rows("observe", "song-limit")


def verify_words(text):
    rows = _common._rows["observe", "song-limit"]
    for row in rows:
        expected = int(row.b, 16).to_bytes(4, "little")
        actual = text[row.offset:row.offset + 4]
        _common.require(actual == expected,
                        f"{row.source} main +{row.offset:#x} 需要 {expected.hex()}，实际 {actual.hex()}")
    # 加载循环在第十三个观察点的前一条指令登记。前十一处先按原字还原传参次序。
    calls = [rows[12].offset - 4]
    for row in rows[:11]:
        word = int(row.b, 16)
        pv, pointer = word & 31, word >> 5 & 31
        moves = ([0x2A0103E0] if pv else []) + ([0xAA0003E1 | pointer << 16] if pointer != 1 else [])
        start = row.offset + 4
        calls.append(start + 4 * len(moves))
        _common.require(text[start:calls[-1]] == _struct.pack(f"<{len(moves)}I", *moves),
                        f"{row.source} main +{start:#x} 寄存器传参变化")
    first = calls[0]
    target = first + _distance(int.from_bytes(text[first:first + 4], "little"))
    actual = [i * 4 for i, (word,) in enumerate(_struct.iter_unpack("<I", text))
              if word >> 26 in (0b100101, 0b000101) and i * 4 + _distance(word) == target]
    _common.require(sorted(calls) == actual,
                    f"{rows[12].source} 登记调用集合变化，差异 {[hex(x) for x in sorted(set(calls) ^ set(actual))]}")
    return sorted(calls)


def _distance(word):
    return 4 * ((word & 0x1FFFFFF) - (word & 0x2000000))
