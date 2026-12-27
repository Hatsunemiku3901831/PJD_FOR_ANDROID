"""用 Python 的严格解码表生成 ZIP 文件名所需的 CP932、GBK。"""

import argparse
from base64 import b64encode
from pathlib import Path
from struct import pack
from textwrap import wrap

OUTPUT = Path(__file__).resolve().parents[1] / "modkit/Sources/PJDModKit/AndroidCodePages.generated.swift"
INVALID = 0xFFFF


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="只核对已生成的表")
    args = parser.parse_args()
    text = "// 由 python -B tools/make_codepages.py 生成。\nextension AndroidCodePage {\n"
    for codec in ("cp932", "gbk"):
        raw = table(codec)
        encoded = b64encode(raw).decode("ascii")
        text += f'    static let {codec} = AndroidCodePage("""\n'
        text += "".join(f"    {line}\n" for line in wrap(encoded, width=112))
        text += '    """)\n'
    text += "}\n"
    if args.check:
        if OUTPUT.read_text(encoding="utf-8") != text:
            raise SystemExit(f"{OUTPUT.name} 与 Python 编码表不一致")
    else:
        OUTPUT.write_text(text, encoding="utf-8", newline="\n")


def table(codec: str) -> bytes:
    def scalar(data: bytes) -> int:
        try:
            value = ord(data.decode(codec, errors="strict"))
        except UnicodeDecodeError:
            return INVALID
        assert value < INVALID and not 0xD800 <= value <= 0xDFFF
        return value

    # 首表有 256 项。双字节首码用 Unicode 代理区表示行号，只存有映射的行。
    values = [scalar(bytes([i])) for i in range(256)]
    for first in range(256):
        if values[first] != INVALID:
            continue
        row = [scalar(bytes([first, second])) for second in range(256)]
        if row != [INVALID] * 256:
            values[first] = 0xD800 + len(values) // 256
            values.extend(row)
    return pack(f"<{len(values)}H", *values)


if __name__ == "__main__":
    main()
