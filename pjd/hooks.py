"""读两端共用的六列登记表。给改写器的观察点另带原表行号。"""

import json
import re
from pathlib import Path
from typing import NamedTuple


class Observation(NamedTuple):
    source: str
    offset: int
    number: int
    word: str
    note: str


class Row(NamedTuple):
    source: str
    kind: str
    feature: str
    offset: int
    a: str | int
    b: str
    note: str

    @property
    def fields(self):
        return self.offset, self.a, self.b, self.note

    @property
    def number(self):
        return self.a

    def observation(self):
        return Observation(self.source, *self.fields)


def rows(table: Path):
    for line, text in enumerate(table.read_text("utf-8-sig").splitlines(), 1):
        if not text.strip() or text.startswith("#"):
            continue
        fields = text.split("\t")
        where = f"{table}:{line} {fields[1] if len(fields) > 1 else '缺插件名'}"
        if len(fields) != 6:
            raise ValueError(f"{where} 应有六列，实际 {len(fields)} 列")
        kind, feature, address, a, b, note = fields
        if kind not in ("observe", "cut", "data"):
            raise ValueError(f"{where} 未知种类 {kind}")
        if not note.strip():
            raise ValueError(f"{where} 缺少说明")
        try:
            offset = int(address, 0)
        except ValueError:
            raise ValueError(f"{where} 地址无效 {address}") from None
        if offset < 0 or offset % 4:
            raise ValueError(f"{where} 地址 {address} 应为非负的 4 的倍数")
        if kind == "observe":
            if not re.fullmatch(r"[a-fA-F0-9]{8}", b):
                raise ValueError(f"{where} 观察点原指令必须为一个 32 位字")
            try:
                a = int(a)
            except ValueError:
                raise ValueError(f"{where} 编号无效 {a}") from None
        elif kind == "cut":
            if not re.fullmatch(r"[a-fA-F0-9]+", b) or not re.fullmatch(r"[a-fA-F0-9]*", a):
                raise ValueError(f"{where} 改写值应为十六进制字节")
            if len(b) % 8 or (a and len(a) != len(b)):
                raise ValueError(f"{where} 改写前后长度应相同且为整字")
        elif a or b:
            raise ValueError(f"{where} 数据行的两列改写值应为空")
        yield Row(where, kind, feature, offset, a, b.lower(), note)


def observations(table: Path, enabled: set[str]):
    """独立观察门用例只提供一张表，完整装载由 features.arm 处理。"""
    seen = {}
    for row in rows(table):
        if row.offset in seen:
            raise ValueError(f"{row.source} 地址 {row.offset:#x} 重复，已在 {seen[row.offset]} 登记")
        seen[row.offset] = row.source
        if row.kind == "observe" and row.feature in enabled:
            yield row.observation()


def write_hooks(output: Path, build_id: str, rows):
    data = {"module": "main", "build": build_id, "hooks": list(rows)}
    output.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
