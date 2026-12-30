"""用已核实的 DMSV 提取输入类型，按镜像中的 BNSH 位置生成翻译任务表。"""

import argparse
import hashlib
import struct
import sys

from pjd import config, romfs_image
from pjd.runtime import DM


def tasks(cfg, reference):
    sys.path.insert(0, str(DM / "android/tools"))
    try:
        from dmsv import Bundle
    finally:
        sys.path.pop(0)
    with Bundle(reference) as bundle:
        masks = {e[0]: struct.unpack_from("<I", bundle.refl(e), 16)[0] if e[1] == 0 else 0
                 for e in bundle.entries}
    image = cfg.images / "romfs.img"
    index = romfs_image.read_index(image)
    lines = (cfg.profile / "shader_map.tsv").read_text("utf8").splitlines()
    rows = []
    with image.open("rb") as stream:
        for line in lines:
            if ".bin\t" not in line:
                continue
            _, _, kind, key, source = line.split("\t")
            name = source.removeprefix("/").removesuffix("#BNSH@0x0#var0")
            _, start, size = index[name]
            stream.seek(start)
            stage = {"vertex": 0, "pixel": 1}[kind]
            offset, length, constants, early = _section(stream.read(size), stage, key)
            rows.append((key, stage, start + offset, length, constants, masks.pop(int(key, 16)), early))
    if masks:
        raise ValueError(f"拆分表中缺少着色器 {min(masks):016x}")
    header = "key\tstage\toffset\tbytes\tconstants\tuint_inputs\tearly_z\n"
    return header + "".join("\t".join(map(str, row)) + "\n" for row in sorted(rows))


def _section(data, stage, key):
    # shader_split.bnsh_shaders 的单变体图形程序。顶点和像素分别位于第 0、4 个槽。
    def pointer(at):
        return struct.unpack_from("<Q", data, at)[0]

    program = pointer(pointer(0x80) + 0x10)
    descriptor = pointer(program + 8 + stage * 32)
    control, code, size = struct.unpack_from("<QQI", data, descriptor + 8)
    begin, end = struct.unpack_from("<II", data, control + 0x700)
    actual = hashlib.sha256(data[control:control+0x880] + data[code:code+size]).hexdigest()[:16]
    if actual != key or not 0x30 <= begin <= end == size:
        raise ValueError(f"着色器 {key} 的程序或常量范围不符")
    return code + 0x30, size - 0x30, end - begin, stage & data[control + 0x718]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", help="电脑端已核实的着色器包")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf8", newline="\n")
    print(tasks(config.load(), args.reference), end="")
