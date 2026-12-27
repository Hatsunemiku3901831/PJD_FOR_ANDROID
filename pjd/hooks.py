"""选择观察门，连同原表行号交给改写器。改写和数据行由插件装载器消费。"""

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


def observations(table: Path, enabled: set[str]):
    seen = {}
    for line, text in enumerate(table.read_text("utf-8-sig").splitlines(), 1):
        if not text.strip() or text.startswith("#"):
            continue
        fields = text.split("\t")
        where = f"{table}:{line}"
        if len(fields) != 6:
            raise ValueError(f"{where} 应有六列，实际 {len(fields)} 列")
        kind, feature, address, number, word, note = fields
        where += " " + feature
        if kind not in ("observe", "cut", "data"):
            raise ValueError(f"{where} 未知种类 {kind}")
        try:
            offset = int(address, 0)
        except ValueError:
            raise ValueError(f"{where} 地址无效 {address}") from None
        if offset in seen:
            raise ValueError(f"{where} 地址 {offset:#x} 重复，已在 {seen[offset]} 登记")
        seen[offset] = where
        if kind != "observe":
            continue
        if not re.fullmatch(r"[a-fA-F0-9]{8}", word):
            raise ValueError(f"{where} 观察点原指令必须为一个 32 位字")
        try:
            value = int(number)
        except ValueError:
            raise ValueError(f"{where} 编号无效 {number}") from None
        if feature in enabled:
            yield Observation(where, offset, value, word.lower(), note)


def write_hooks(output: Path, build_id: str, rows):
    data = {"module": "main", "build": build_id, "hooks": list(rows)}
    output.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
