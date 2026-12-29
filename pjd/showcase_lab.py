"""只在本机造三种坏影片，走完整收包和应用入口，不转码。"""

import json
import struct
import time

from pjd import base, inputs, kit_check, library_check, song_layer, work_verify
from pjd.manager_compare import IMPORTED
from pjd.showcase_cases import BAD, CASES, REASONS, locate
from pjd.work_verify import require


def prepare(cfg):
    lab = cfg.root / "private/lab/D2" / str(time.time_ns())
    lab.mkdir(parents=True)
    package = lab / BAD
    song_layer.prepare(cfg, package, list(REASONS), "影片回退测试")
    folder = package / "rom/movie"
    folder.mkdir()
    for number in REASONS:
        (folder / f"pv_{number}.mp4").write_bytes(sample(number))
    executable, stock = original(cfg)
    call = computer(cfg, lab, executable, stock)
    pack = library_check._identity(package)
    result = call("import", source=package, imported=IMPORTED)
    require(not result["rejected"] and [p["id"] for p in result["packs"]] == [pack], "测试包导入失败")
    current = library_check._published(call, lab / "mods", stock, [pack])
    listing = call("list")
    receipt = result["packs"][0]
    for row in receipt["songs"]:
        require(REASONS[row["original"]] in "\n".join(row["pv"]["movie"]), "导入回执缺影片拒收原因")
    slots = {locate(CASES[str(n)], pack, listing, receipt)[0] for n in REASONS}
    require(len(slots) == 3, "三首试验曲发号重复")
    require(not any(p.endswith(".mp4") for p in library_check._read_map(current)), "坏影片进入路径表")
    print(f"电脑应用通过，三首均退回封面。样本目录 {lab}")
    return lab


def original(cfg):
    tool = base.prepare(cfg)
    selected = [row["name"] for row in inputs.image_rows(cfg.profile) if row["name"] != "romfs"]
    stock, _ = base.make(cfg, tool, selected, cfg.build / "base")
    return tool[0], stock


def computer(cfg, lab, executable, stock):
    for name in ("mods", "media"):
        (lab / name).mkdir()

    def call(op, **params):
        request = dict(params, mods=lab / "mods", media=lab / "media", base=stock, available=16 << 30)
        data = json.dumps(request, default=lambda p: p.relative_to(cfg.root).as_posix()).encode()
        raw = kit_check.invoke(cfg, [executable, "call", "device-" + op], data, timeout=180)
        (lab / f"{time.time_ns()}-{op}.json").write_bytes(raw)
        return work_verify.reply(raw, "ok")

    return call


def sample(number):
    # 与 DeviceMovieTests 同一组自制头。只构造导入器要检查的容器元数据。
    def words(*values):
        return struct.pack(f">{len(values)}I", *values)

    def box(tag, body):
        return words(8 + len(body)) + tag + body

    def track(kind, entry, times=b""):
        table = box(b"stsd", words(0, 1) + entry) + times
        header = box(b"mdhd", words(1 << 24, 0, 0, 0, 0, 12800)) + box(b"hdlr", words(0, 0) + kind)
        return box(b"trak", box(b"mdia", header + box(b"minf", box(b"stbl", table))))

    times = box(b"stts", words(0, 2, 2, 512, 1, 500))
    if number == 902:
        times += box(b"ctts", words(1 << 24, 1, 3, 0))
    sps = bytes.fromhex("014d001effe10007 674d001ef42132")
    tracks = track(b"vide", box(b"avc1", bytes(78) + box(b"avcC", sps)), times)
    if number == 900:
        entry = words(0, 1, 0, 0, 0x20010, 0, 44100 << 16)
        desc = bytes.fromhex("0319000100 04116b15") + bytes(11) + bytes.fromhex("05021210 060102")
        tracks += track(b"soun", box(b"mp4a", entry + box(b"esds", words(0) + desc)))
    brand = b"qt  " if number == 901 else b"isom"
    return box(b"ftyp", brand + words(0)) + box(b"moov", tracks)
