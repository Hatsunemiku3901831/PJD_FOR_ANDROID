"""直接核对本机 Core 的曲表、谱面、受限归档和官方另唱。只读归档头。"""

import csv
import hashlib
import struct
import tomllib
from collections import Counter

from pjd.scene_model import check
from pjd.song_model import read_songs


def inspect_core(cfg):
    root = cfg.mods / "EdenProject_Core"
    metadata = tomllib.loads((root / "config.toml").read_text("utf-8-sig"))
    check(metadata["name"] == "Eden Project - Core", "Core 样本名称改变")
    rows = read_songs(root)
    check(len(rows) == 254, "Core 歌表行数改变")
    scripts = {file.relative_to(root).as_posix() for file in root.rglob("*.dsc")}
    matches = {(pv, path) for pv, fields in rows.items() for key, path in fields.items()
               if key.endswith(".script_file_name") and path in scripts}
    check(len(matches) == 18 and {path for _, path in matches} == scripts and
          {pv for pv, _ in matches} == {19, 27, 83, 93, 95, 207, 276, 434, 623}, "Core 自带谱改变")

    locked = set()
    groups = Counter()
    for file in root.rglob("*.farc"):
        with file.open("rb") as stream:
            tag, _, flags = struct.unpack(">4sII", stream.read(12))
        if tag == b"FARC" and flags & 4:
            path = file.relative_to(root)
            locked.add(path.as_posix())
            groups["语言" if path.parts[0].startswith("rom_steam_") else path.parent.as_posix()] += 1
    check(groups == {"rom/2d": 12, "rom/objset": 92, "语言": 7}, f"Core 加密归档分布改变 {groups}")

    table = cfg.root / "profiles" / cfg.profile.name / "core-voices.tsv"
    with table.open(encoding="utf-8") as stream:
        pins = list(csv.DictReader(stream, delimiter="\t"))
    expected = [(pv, i) for pv in (65, 219, 221, 257, 265, 268, 724)
                for i in range(1, {257: 3, 724: 2}.get(pv, 1) + 1)]
    check([(int(pin["pv"]), int(pin["index"])) for pin in pins] == expected, "Core 另唱原号或顺序改变")
    for pin, (pv, index) in zip(pins, expected):
        path = "rom/sound/song/" + pin["file"]
        check(rows[pv].get(f"another_song.{index}.song_file_name") == path, f"Core 另唱登记不符 {path}")
        with (root / path).open("rb") as stream:
            check(hashlib.file_digest(stream, "sha256").hexdigest() == pin["sha256"], f"Core 另唱摘要不符 {path}")
    return locked, rows, pins
