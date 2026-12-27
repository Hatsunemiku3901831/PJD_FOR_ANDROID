"""外部登记的可写观察门。复用 site_obs 的整段指令，宿主按独立类别分派。"""

import json
import struct
from pathlib import Path


def install(ctx, path):
    table = json.loads(Path(path).read_text("utf-8"))
    if ctx.NAME != table["module"]:
        return
    if ctx.BUILD_ID != table["build"]:
        raise ValueError(f"{path} {ctx.NAME} 需要 build ID {table['build']}，实际 {ctx.BUILD_ID}")
    occupied = {off: "obs" for off, *_ in ctx.obs}
    for start, original, _, reason in ctx.cuts:
        for pos in range(start, start + len(original) // 2, 4):
            occupied[pos] = reason
    for source, off, number, word, note in table["hooks"]:
        if not 0 <= number <= 65535:
            raise ValueError(f"{source} 编号 {number} 超出 0–65535")
        if off % 4 or not any(lo <= off and off + 4 <= hi for lo, hi in ctx.CODE_RANGES):
            raise ValueError(f"{source} {off:#x} 不是代码段内的指令地址")
        if off in occupied or off in ctx.kinds or off in ctx.done:
            raise ValueError(f"{source} {off:#x} 与 {occupied.get(off, '运行层改写')} 冲突")
        actual = struct.unpack_from("<I", ctx.IMG, off)[0]
        if f"{actual:08x}" != word:
            raise ValueError(f"{source} {off:#x} 需要原指令 {word}，实际 {actual:08x}")
        try:
            ctx.put_branch(off, ctx.site_obs(off, number, actual))
        except AssertionError as exc:
            raise ValueError(f"{source} {off:#x} 不能搬移原指令 {exc}") from exc
        ret, _, _, _ = ctx.gates[-1]
        ctx.gates[-1] = (ret, "hook", number, off)
        ctx.obs.append((off, number, word, note))
        occupied[off] = source
        ctx.stat("hook")
