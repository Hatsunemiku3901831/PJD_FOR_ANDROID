"""只按公开格式拆本机歌表和谱面，独立核算各档、修订及主音轨。"""

import csv
import hashlib
import json
import re
import struct
import tomllib
import zlib
from collections import defaultdict

from pjd.eden import DOUBLE, TRIM, revision

# docs/formats/dsc.md 的参数表，指令 0 至 106。不能扫描数值来猜结束、按键或时点。
ARGUMENTS = (
    0, 1, 4, 2, 2, 2, 7, 4, 2, 6, 2, 1, 6, 2, 1, 1, 3, 2, 3, 5,
    5, 4, 4, 5, 2, 0, 2, 4, 2, 2, 1, 21, 0, 3, 2, 5, 1, 1, 7, 1,
    1, 2, 1, 2, 1, 2, 3, 3, 1, 2, 2, 3, 6, 6, 1, 1, 2, 3, 1, 2,
    2, 4, 4, 1, 2, 1, 2, 1, 1, 3, 3, 3, 2, 1, 9, 3, 2, 4, 2, 3,
    2, 24, 1, 2, 1, 3, 1, 3, 4, 1, 2, 6, 3, 2, 3, 3, 4, 1, 1, 3,
    3, 4, 1, 3, 3, 8, 2,
)
HEADERS = {0x11062018, 0x12020220, 0x13013121, 0x13081522, 0x13122519, 0x14012316,
           0x14031318, 0x14050921, 0x15021718, 0x15122517, 0x16030121}
KEYS = {0, 6, 24, 25, 26, 28, 32, 58, 65, 73, 83}
BUTTONS = {*range(8), 12, 13, 15, 16, 18, 19, 20, 21, 23, 24}
LEVELS = ("easy", "normal", "hard", "extreme")
GROUPS = {"X Song Pack": (32, 30), "Restore Cut Songs": (3, 3),
          "Hyperbole Song Pack": (6, 6), "For The Sky mod": (1, 1)}
PREVIOUS = ["Doatz Song Pack", "Dingzhen Song Pack"]
CORE = "EdenProject_Core"
OTHERS = (CORE, "Green Peony", "Miku sings SEGA")
REVERSED = bytes(int(f"{i:08b}"[::-1], 2) for i in range(256))


def page_crc(page):
    # Ogg 按高位在前算，zlib 按低位在前算。逐字节翻位，抵消初、终异或。
    payload = (page[:22] + bytes(4) + page[26:]).translate(REVERSED)
    crc = zlib.crc32(payload, 0xffffffff) ^ 0xffffffff
    return crc.to_bytes(4, "big").translate(REVERSED)


def vorbis(data):
    """S16。逐页验长度、流号、CRC、识别头和最后的采样位置。"""
    serial, position = None, 0
    while position + 27 <= len(data):
        size = 27 + data[position + 26]
        body = position + size
        end = body + sum(data[position + 27:body])
        if end > len(data) or data[position:position + 5] != b"OggS\0":
            return False
        page = data[position:end]
        flags, index = page[5], page[14:18]
        if position == 0:
            if not flags & 2 or page[size:size + 7] != b"\x01vorbis" or len(page) < size + 16:
                return False
            serial = index
            if not int.from_bytes(page[size + 12:size + 16], "little"):
                return False
        elif flags & 2 or serial != index:
            return False
        if page_crc(page) != page[22:26]:
            return False
        if flags & 4:
            return end == len(data) and int.from_bytes(page[6:14], "little", signed=True) > 0
        position = end
    return False


def commands(data):
    if not 8 <= len(data) <= 180000 or len(data) % 4:
        raise ValueError("T04")
    words = struct.unpack(f"<{len(data) // 4}i", data)
    if words[0] not in HEADERS:
        raise ValueError("T10")
    pos, events = 1, []
    while pos < len(words):
        op = words[pos]
        if not 0 <= op < len(ARGUMENTS):
            raise ValueError("T04")
        stop = pos + ARGUMENTS[op] + 1
        if stop > len(words) or (op == 0 and stop < len(words)):
            raise ValueError("T04")
        events.append(words[pos:stop])
        pos = stop
    return events


def digest(data):
    return hashlib.sha256(data).hexdigest()


def inspect_chart(data, exceptions=None):
    stream = commands(data)
    if exceptions in TRIM:
        if [op[0] for op in stream[-18:]] != [32, *([1, 6] * 8), 0]:
            raise ValueError("T12")
        stream = stream[:-17] + stream[-1:]
        data = data[:-324] + data[-4:]
    tick = peak = 0
    times, play, end, targets = 0, [], [], []
    for op, *args in stream:
        if op == 1:
            times += 1
            tick = args[0]
            if tick < 0:
                raise ValueError("T06")
            peak = max(peak, tick)
        elif tick < peak and op in KEYS:
            raise ValueError("T07")
        elif op == 6:
            targets.append(args[0])
        elif op == 25:
            play.append(tick)
        elif op == 32:
            end.append(tick)
    if not times or len(play) != 1 or len(end) != (2 if exceptions in DOUBLE else 1):
        raise ValueError("T05")
    if play[0] >= end[0] or stream[-1] != (0,):
        raise ValueError("T05")
    if not targets or not set(targets) <= BUTTONS:
        raise ValueError("T11")
    return digest(data)


def read_songs(folder):
    # 这组本机输入都恰好只有当前根。与配置不符就报出更换的样本。
    config = tomllib.loads((folder / "config.toml").read_text("utf-8-sig"))
    if config.get("include") != ["."]:
        raise ValueError(f"{folder.name} 的 include 已改变")
    table = folder / "rom/mod_pv_db.txt"
    if folder.name in OTHERS[1:] and not table.exists():
        return {}
    songs = defaultdict(dict)
    for line in table.read_bytes().splitlines():
        m = re.fullmatch(rb"pv_(\d+)\.([A-Za-z0-9._]+)=(.*)", line.removeprefix(b"\xef\xbb\xbf"))
        if m:
            number, key, value = m.groups()
            songs[int(number)][key.decode()] = value.decode()
    return songs


def select(fields, files, doatz=None):
    charts, rejected, supplied = [], {}, False
    for level in LEVELS:
        prefix = f"difficulty.{level}."
        length = int(fields.get(prefix + "length", "0"))
        editions = set()
        for index in range(length):
            stem = prefix + str(index) + "."
            if not any(key.startswith(stem) for key in fields):
                continue
            name = fields.get(stem + "script_file_name", "").lower()
            try:
                if not name or name not in files:
                    raise ValueError("S07")
                supplied = True
                raw = fields.get(stem + "edition", "")
                edition = int(raw) if raw.isdecimal() else -1
                if edition in editions and fields.get(stem + "attribute.extra") == "1":
                    edition = 1
                if edition not in (0, 1) or edition in editions:
                    raise ValueError("T02")
                sha = inspect_chart(files[name].read_bytes(), (doatz, level))
            except ValueError as exc:
                rejected[f"{level}.{index}"] = str(exc)
                continue
            editions.add(edition)
            charts.append((level, edition, sha))
    return charts, rejected, supplied


def package(folder):
    songs = read_songs(folder)
    if not songs:
        return {}
    files = {p.relative_to(folder).as_posix().lower(): p for p in (folder / "rom/script").iterdir() if p.is_file()}
    files.update({p.relative_to(folder).as_posix().lower(): p
                  for p in (folder / "rom/sound/song").iterdir() if p.is_file()})
    report = {}
    for pv, fields in sorted(songs.items()):
        if any(not fields.get(k) for k in ("song_name", "song_name_reading", "song_file_name", "date", "bpm")):
            raise ValueError(f"{folder.name} 原号 {pv} 缺必需键")
        int(fields["date"])
        if any(k.endswith(".script_format") and int(v, 0) > 0x16030121 for k, v in fields.items()):
            raise ValueError(f"{folder.name} 原号 {pv} 声明版本过高")
        charts, rejected, supplied = select(fields, files, pv if folder.name == "Doatz Song Pack" else None)
        audio = files.get(fields["song_file_name"].lower())
        reason = None
        if not charts:
            reason = "S08" if supplied else "S09"
        elif not audio or not vorbis(audio.read_bytes()):
            reason = "S16"
        report[str(pv)] = {
            "charts": {f"{d}.{e}": sha for d, e, sha in charts},
            "discarded": rejected, "reason": reason, "revision": None if reason else revision(charts),
        }
    return report


def samples(cfg):
    eden = sorted(p.name for p in cfg.mods.glob("Eden*Pack") if p.is_dir())
    if len(eden) != 14:
        raise ValueError(f"应有 14 个 Eden 曲包，实际 {len(eden)}")
    return [*eden, *GROUPS, *PREVIOUS, *OTHERS]


def check_counts(cfg, rows):
    eden = {pv: row for name in rows if name.startswith("Eden") and name != CORE for pv, row in rows[name].items()}
    missing = {pv for pv, row in eden.items() if row["reason"]}
    partial = {pv: len(row["discarded"]) for pv, row in eden.items() if not row["reason"] and row["discarded"]}
    core = rows[CORE]
    if len(core) != 254 or sum(r["reason"] == "S09" for r in core.values()) != 245:
        raise ValueError("Core 的 254 条歌表记录和 245 条无自带谱记录已变")
    if any(rows[name] for name in OTHERS[1:]):
        raise ValueError("衣装与资源样本多出了歌表记录")
    if len(eden) != 182 or missing != {"1206", "1224", "1312", "1375"}:
        raise ValueError(f"Eden 应有 182 首，收下 178 首。实际 {len(eden)} 首，拒收 {sorted(missing)}")
    if partial != {"1007": 2, "1122": 2, "1144": 1, "1255": 1, "1289": 1}:
        raise ValueError(f"Eden 部分谱面损坏的歌曲已变 {partial}")
    with (cfg.root / "profiles" / cfg.profile.name / "eden144.tsv").open(encoding="utf-8-sig") as stream:
        fixed = {r["id"].rsplit("-", 1)[1]: r["id"] for r in csv.DictReader(stream, delimiter="\t")}
    if len(fixed) != 144 or not fixed.keys() <= eden.keys() - missing:
        raise ValueError("Eden 144 首固定歌没有全部收下")
    for name, (total, count) in GROUPS.items():
        pack = rows[name]
        actual = sum(row["reason"] is None for row in pack.values())
        if len(pack) != total or actual != count:
            raise ValueError(f"{name} 收下 {actual}/{len(pack)}，应为 {count}/{total}")
    x = rows["X Song Pack"]
    bad = {pv: row["reason"] for pv, row in x.items() if row["reason"]}
    lost = {pv: row["discarded"] for pv, row in x.items() if row["discarded"]}
    if bad != {"807": "S16", "817": "S16"} or lost != {"809": {"easy.0": "T11"}}:
        raise ValueError(f"X 音轨或谱面异常不同 {bad} {lost}")
    return fixed
