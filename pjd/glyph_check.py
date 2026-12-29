"""独立解码每个 BC3 字形，检查方向、墨迹和边界，输出抽样拼图。"""

from PIL import Image, ImageChops, ImageFont

from pjd import config, glyphs


def decode(data, size=40):
    pixels = bytearray(size * size)
    for i in range(0, len(data), 16):
        a, b = data[i:i + 2]
        if a <= b or data[i + 8:i + 16] != bytes.fromhex("ffffffff00000000"):
            raise ValueError("BC3 白色平面或 alpha 端点不符")
        palette = [a, b] + [(a * (7 - j) + b * j) // 7 for j in range(1, 7)]
        bits = int.from_bytes(data[i + 2:i + 8], "little")
        by, bx = divmod(i // 16, size // 4)
        for k in range(16):
            row = size - 1 - (by * 4 + k // 4)
            pixels[row * size + bx * 4 + k % 4] = palette[bits & 7]
            bits >>= 3
    return Image.frombytes("L", (size, size), bytes(pixels))


def verify(data, original):
    image = decode(data)
    if not (box := image.getbbox()):
        raise ValueError("空白字形")
    if 0 in box[:2] or 40 in box[2:]:
        raise ValueError("字形碰边")
    if ImageChops.difference(image, original).getextrema()[1] > 19:
        raise ValueError("字形方向或透明度错误")
    return image


def main():
    data = glyphs.assets()[glyphs.PACKAGE].read_bytes()
    points = glyphs.characters()
    if len(data) != len(points) * 3200:
        raise ValueError("字形包长度错误")
    cfg = config.load(require_inputs=False)
    sheet = Image.new("L", (10 * 40, 6 * 40))
    sample = sorted({points.index(c) for c in "↗█嚕樑啰阇"} | {i * len(points) // 24 for i in range(24)})
    sample += [i for i in range(len(points)) if i not in sample][:30 - len(sample)]
    for weight, path in enumerate(glyphs.fonts(cfg)):
        face = ImageFont.truetype(path, 35)
        for i, c in enumerate(points):
            start = (weight * len(points) + i) * 1600
            try:
                image = verify(data[start:start + 1600], glyphs.render(face, c))
            except ValueError as e:
                raise ValueError(f"{path.name} U+{ord(c):04X} {e}") from e
            if i in sample:
                y, x = divmod(sample.index(i), 10)
                sheet.paste(image, (40 * x, 40 * (2 * y + weight)))
    out = cfg.logs / "C8"
    out.mkdir(exist_ok=True, parents=True)
    sheet.resize((1200, 720), Image.Resampling.NEAREST).save(out / "glyphs.png")
    print(f"{len(points) * 2} 格回读正确。抽样 {''.join(points[i] for i in sample)}，见 {out}/glyphs.png")


if __name__ == "__main__":
    main()
