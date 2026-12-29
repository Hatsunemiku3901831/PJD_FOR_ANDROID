"""D4 坏包和号池，全部用自制数据。"""

import csv
from zipfile import ZIP_DEFLATED, ZipFile

from tools.pack_bad import CHART, fixture, make, song


def create(cfg, root):
    with (cfg.root / "tests/Stress.tsv").open(encoding="utf-8") as stream:
        cases = list(csv.DictReader(stream, delimiter="\t"))
    tone = fixture(cfg, "MediaTests.swift", "sine")
    for row in cases:
        key = row["case"]
        if key in ("write", "kill30", "kill70", "publish", "cancel"):
            continue
        directory = root / key
        directory.mkdir()
        file = directory / (key + ".zip")
        if key in ("parent", "absolute"):
            file.write_bytes(fixture(cfg, "ArchiveTests.swift", key))
        elif key == "volumes":
            file = directory / "sample.7z.001"
            seven = fixture(cfg, "ArchiveTests.swift", "seven")
            file.write_bytes(seven[:64])
            (directory / "sample.7z.002").write_bytes(seven[64:])
        elif key in ("truncated", "locked"):
            file = make(cfg, directory, key)
            if key == "locked":
                data = bytearray(file.read_bytes())
                for marker, flag in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):
                    data[data.index(marker) + flag] |= 1
                file.write_bytes(data)
        else:
            write(file, key, tone)
        row["path"] = file.relative_to(root).as_posix()
    return cases


def write(file, case, tone):
    with ZipFile(file, "w", compression=ZIP_DEFLATED) as out:
        if case != "config":
            out.writestr("config.toml", f'name="试验 {case}"\ninclude=["."]\n')
        out.writestr("rom/script/test.dsc", CHART)
        out.writestr("rom/sound/song/test.ogg", tone)
        if case == "chart":
            main, levels = song(20000, False).split("pv_20000.difficulty.easy.length")
            levels = "pv_20000.difficulty.easy.length" + levels
            table = main + "".join(levels.replace(".easy.", "." + name + ".").replace(
                "test.dsc", "bad.dsc" if name == "hard" else "test.dsc") for name in ("easy", "normal", "hard", "extreme"))
            out.writestr("rom/script/bad.dsc", CHART[:5])
        elif case == "audio":
            table = song(20000, False).replace("test.ogg", "bad.ogg") + song(20001, False)
            out.writestr("rom/sound/song/bad.ogg", tone[:32])
        elif case == "overflow":
            table = "".join(song(pv, False) for pv in range(20599, 19999, -1))
        else:
            table = song(20000, False)
        if case == "small":
            out.writestr("rom/large.dat", bytes(2 << 20))
        out.writestr("rom/mod_pv_db.txt", table)
