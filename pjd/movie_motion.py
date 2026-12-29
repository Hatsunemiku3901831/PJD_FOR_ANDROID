"""按相邻截图的灰度差核对影片画面；截图按时间先后传入。"""

import argparse
import statistics
from pathlib import Path

from PIL import Image, ImageChops

# C9 静图对照为 0，独立的 VP9 标定场为 27。后续场次沿用中点。
THRESHOLD = 13.5


def difference(paths):
    frames = []
    for path in paths:
        with Image.open(path) as image:
            frames.append(image.resize((64, 36), Image.Resampling.LANCZOS).convert("L"))
    if len(frames) < 2:
        raise ValueError("至少需要两张截图")
    counts = [0] * 256
    for first, second in zip(frames, frames[1:]):
        counts = [a + b for a, b in zip(counts, ImageChops.difference(first, second).histogram())]
    count = sum(counts)
    middle = (count // 2 - 1, count // 2) if count % 2 == 0 else (count // 2, count // 2)
    values, total = [], 0
    for value, n in enumerate(counts):
        total += n
        while len(values) < 2 and total > middle[len(values)]:
            values.append(value)
    return statistics.mean(values)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("images", nargs="+", type=Path)
    args = parser.parse_args()
    value = difference(args.images)
    print(f"相邻截图全部像素差中位数 {value:g}，门槛 {THRESHOLD:g}")
    print("动" if value > THRESHOLD else "不动")


if __name__ == "__main__":
    main()
