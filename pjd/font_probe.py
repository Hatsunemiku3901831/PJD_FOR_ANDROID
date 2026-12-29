"""仅在电脑核对试验层及单次启动的补字日志，不连接手机。"""

import argparse
import re
from collections import Counter
from pathlib import Path

from pjd import config, font_check, glyph_list, glyphs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("layer", type=Path)
    parser.add_argument("--log", type=Path)
    parser.add_argument("--readback", action="store_true")
    args = parser.parse_args()
    table = (args.layer / "tables/font.tsv").read_bytes()
    font_check.verify(glyph_list.original(config.load()), (args.layer / "out" / font_check.FONT).read_bytes(),
                      table, set(map(ord, "见风铃")), set(map(ord, "↗█啰")))
    print("试验层 FMH3 与 font.tsv 一致，原记录未改，复制 3 格，附加 3 格")
    if args.log:
        verify(args.log.read_text("utf-8", errors="replace"), args.readback)


def verify(log, readback):
    known = re.findall(r'"([0-9a-f]{64})"', glyphs.header())
    seen = re.findall(r"\[font\] BC3 sha256=([0-9a-f]{64}) slot=([0-3])", log)
    if sorted(seen) != sorted((digest, str(i)) for i, digest in enumerate(known)):
        raise ValueError("四张图集的摘要、次数或字重不符")
    for weight in (0, 1):
        rows = re.findall(rf"\[font\] weight={weight} (.*)", log)
        expected = ["glyphs=6", "extra=U+2197", "extra=U+2588", "extra=U+5570"]
        if readback:
            expected.append("readback=ok outside=ok")
        if Counter(rows) != Counter(expected):
            raise ValueError(f"字重 {weight} 的写入或回读记录不符，实测 {rows}")
    times = re.findall(r"\[font\] slot=([0-3]) elapsed_ms=([0-9.]+)", log)
    if sorted(i for i, _ in times) != list("0123"):
        raise ValueError("缺少或重复记录用时")
    if readback:
        print("四个摘要和双字重写入、回读记录一致。回读场不计时。")
    else:
        elapsed = sum(float(ms) for _, ms in times)
        print(f"四个摘要和双字重写入记录一致，摘要与拷贝命令提交前的 CPU 用时合计 {elapsed:.3f} 毫秒")
        if elapsed > 500:
            raise ValueError("用时超过 0.5 秒")


if __name__ == "__main__":
    main()
