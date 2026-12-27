"""记录改写器每一类写入的来源。不保存原字，也不改变指令编码。"""

import json
from pathlib import Path


class Origins:
    def __init__(self, path, build):
        self.path = Path(path)
        self.build = build
        self.external = {}
        self.direct = {}
        self.moved = {}
        self.emitted = 0

    def register(self, module, path):
        sources = getattr(module, "RECIPE_SOURCES", {}).get(self.build, {})
        for address, _, _, reason in getattr(module, "CUTS", {}).get(self.build, ()):
            if address not in sources:
                raise ValueError(f"{path} {reason} {address:#x} 缺少改写来源")
            self.external[address] = sources[address]
        if self.build in getattr(module, "FRAME_STEP", {}):
            raise ValueError(f"{path} FRAME_STEP 缺少生成指令的来源")

    def cut(self, address, size, reason):
        cursor = address
        for length, source in self.external[address]:
            if length <= 0:
                raise ValueError(f"{reason} {address:#x} 来源长度无效")
            self.direct[cursor] = length, source
            cursor += length
        if cursor != address + size:
            raise ValueError(f"{reason} {address:#x} 来源未覆盖改写范围")

    def branch(self, put):
        def record(at, to):
            self.direct[at] = 4, None
            return put(at, to)
        return record

    def relocate(self, pc, address):
        self.moved[pc] = address

    def window(self, pc, instructions):
        for i, instruction in enumerate(instructions):
            self.relocate(pc + 4 * i, instruction.address)

    def finish(self, start, size):
        if size != self.emitted:
            raise ValueError(f"改写区有未登记写入，长度 {size}，已记录 {self.emitted}")
        body = [(offset, length, source) for offset, (length, source) in sorted(self.direct.items())]
        patch = [(pc - start, source) for pc, source in sorted(self.moved.items())]
        self.path.write_text(json.dumps([body, patch, size], separators=(",", ":")), encoding="utf-8")
