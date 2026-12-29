"""从固定的两份思源黑体 OTF 离线生成两种字重的 BC3 字格。"""

import hashlib
import re
from pathlib import Path

from fontTools.ttLib import TTFont
from PIL import Image, ImageFont

from pjd import config

SOURCE = config.ROOT / "features/zh-hans"
FONTS = {
    "SourceHanSansSC-Regular.otf": "f1d8611151880c6c336aabeac4640ef434fa13cbfbf1ffe82d0a71b2a5637256",
    "SourceHanSansSC-Bold.otf": "df2b90f5bcc6d01dfc964cec5f6d535d6b6aebd26ed7fd79a9c1b3f2112fcb6b",
}
PACKAGE = "font/glyphs.bc3"
SIZE = 40


def assets():
    cfg = config.load(require_inputs=False)
    target = cfg.build / PACKAGE
    points = characters()
    if len(points) * 3200 > 8 << 20:
        raise ValueError(f"{len(points)} 个双字重字形超过 8 MiB")
    paths = list(fonts(cfg))
    stamp = hashlib.sha256(Path(__file__).read_bytes() + points.encode()).hexdigest()
    record = target.with_suffix(".sha256")
    if not (target.is_file() and record.is_file() and record.read_text() ==
            stamp + " " + hashlib.sha256(target.read_bytes()).hexdigest()):
        data = bytearray()
        for path in paths:
            with TTFont(path) as font:
                missing = set(map(ord, points)) - font.getBestCmap().keys()
            if missing:
                raise ValueError(f"{path.name} 缺字 " + " ".join(f"U+{x:04X}" for x in sorted(missing)))
            face = ImageFont.truetype(path, 35)
            for char in points:
                data.extend(bc3(render(face, char).tobytes(), SIZE))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        record.write_text(stamp + " " + hashlib.sha256(data).hexdigest(), "ascii")
    return {PACKAGE: target, "font/OFL.txt": SOURCE / "OFL.txt",
            "font/Unicode.txt": SOURCE / "Unicode.txt"}


def characters():
    text = (SOURCE / "glyphs.txt").read_text("utf-8").strip()
    if not text or text != "".join(sorted(set(text))) or "\u200b" in text:
        raise ValueError("字形名单应按码位升序、不重复、不含零宽空格")
    return text


def fonts(cfg):
    folder = cfg.root / "private/lab/C8"
    if not (folder / next(iter(FONTS))).is_file():
        folder = cfg.main / "private/lab/C8"
    for name, digest in FONTS.items():
        path = folder / name
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"{path} 缺失或摘要不同，按 docs/SETUP.md 准备字体")
        yield path


def header():
    # 四个摘要共用上游原文，安卓不编入 Apple 的实现。
    hashes = re.findall(r'"[0-9a-f]{64}"', (SOURCE / "native/JP108.inc").read_text("utf-8"))
    if len(hashes) != 4:
        raise ValueError("JP108.inc 的图集摘要数有变")
    codes = [f"0x{ord(c):x}" for c in characters()]
    return ('#pragma once\nstatic const char *const font_hashes[] = {' + ',\n'.join(hashes) +
            '};\nstatic const uint32_t font_codes[] = {' + ','.join(codes) + '};\n')


def render(face, char):
    mask = face.getmask(char, mode="L")
    ink = Image.frombytes("L", mask.size, bytes(mask))
    if not (box := ink.getbbox()):
        raise ValueError(f"空白字形 U+{ord(char):04X}")
    ink = ink.crop(box)
    ink.thumbnail((34, 34), Image.Resampling.LANCZOS)
    image = Image.new("L", (SIZE, SIZE))
    image.paste(ink, (19 - ink.width // 2, 19 - ink.height // 2))
    return image


def bc3(alpha, width):
    # PIL 第一行在上，游戏图集的第一行在下。白色平面加 8 档透明度。
    output = bytearray()
    for top in range(width - 1, 0, -4):
        for x in range(0, width, 4):
            bits = 0
            for y in range(top - 3, top + 1):
                end = y * width + x
                for a in alpha[end:end + 4][::-1]:
                    q = ((255 - a) * 7 + 127) // 255
                    bits = bits << 3 | (1 if q == 7 else q + 1 if q else 0)
            output.extend(b"\xff\x00" + bits.to_bytes(6, "little") + b"\xff" * 4 + bytes(4))
    return bytes(output)


if __name__ == "__main__":
    path = assets()[PACKAGE]
    print(f"{len(characters())} 个双字重字形，{path.stat().st_size} 字节，"
          f"SHA-256 {hashlib.sha256(path.read_bytes()).hexdigest()}")
