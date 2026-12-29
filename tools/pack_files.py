"""K11 在 Linux 库内核对发布结果、歌表引用和两轮输出的内容摘要。"""

import hashlib
import os
import re
from collections import defaultdict
from pathlib import Path

from pjd import library_check as library
from pjd.library_check import require

MAIN = "/rom_switch/rom/pv_db.txt"
SCENE = "/rom_switch_dlc/dlc_patch/rom/dlc_patch_pv_db.txt"


def verify(folder: Path, base: Path, pack_ids: list[str]):
    try:
        rows = library.verify(folder, base.name, pack_ids)
        stock = library._read_json(base / "base.json")
        if pack_ids:
            _check_songs(folder, base, stock["romfs"], rows)
        else:
            _check_mount(base / "mount", stock["mount"])
        return _summary(folder.resolve(), rows)
    except (OSError, UnicodeError) as error:
        raise ValueError(f"无法读取结果或原版底 {getattr(error, 'filename', None) or folder}") from error
    except (KeyError, TypeError, AttributeError) as error:
        raise ValueError(f"原版底清单字段缺失或格式不符 {base}") from error


def _check_mount(mount, inventory):
    # 空方案的三张空表及无 MOD 映射由 library.verify 保证。再查只挂底时实际用到的文件。
    require("files.map" in inventory, "原版底缺挂载表")
    for name, expected in inventory.items():
        file = mount / name
        require(file.is_file() and file.stat().st_size == expected["bytes"]
                and library._digest(file) == expected["sha256"], f"原版底挂载文件字节数或摘要不符 {name}")
    targets = {file for file, _ in library._read_map(mount).values()}
    require(targets == {(mount / name).resolve() for name in inventory if name != "files.map"},
            "原版底挂载表与文件清单不符")


def _songs(file):
    songs = defaultdict(dict)
    for line in file.read_text("utf-8-sig").splitlines():
        match = re.fullmatch(r"pv_(\d+)\.([^=]+)=(.*)", line)
        if match:
            songs[int(match[1])][match[2]] = match[3]
    return dict(songs)


def _logical(path):
    # 本体、各平台根与 DLC 根指向同一个 rom/ 逻辑空间。
    return "rom/" + path.split("/rom/", 1)[1] if "/rom/" in path else path


def _check_songs(folder, base, romfs, rows):
    original = _songs(base / "files/rom" / MAIN[1:])
    installed = {_logical(path) for path in romfs}
    mapped = {_logical(path) for path in rows}
    roster = {int(fields[0]) for _, fields in library._lines(folder / library.TABLES[0])}
    merged = _songs(rows[MAIN][0]) if MAIN in rows else original
    scenes = _songs(rows[SCENE][0]) if SCENE in rows else {}
    require(merged.keys() == original.keys() | roster, "主歌表缺行或多出未登记曲号")
    require(scenes.keys() <= roster, "场景歌表覆盖官方曲或含未登记曲号")
    _check_official(original, merged, installed, mapped)
    available = mapped | installed
    for number in sorted(roster):
        cover = f"rom/2d/spr_sel_pv{number:03}.farc"
        require(cover in available, f"缺封面 {cover}")
    for table in (merged, scenes):
        for number, song in table.items():
            if number in roster:
                require("song_file_name" in song and any(k.endswith(".script_file_name") for k in song),
                        f"歌表 {number} 缺主音轨或谱面")
            for key, value in song.items():
                if not key.endswith(("song_file_name", ".script_file_name", "movie_file_name")):
                    continue
                # 原版含未实装的 encore，必须与原表相同，不能给新增谱面放行。
                if number in original and key.startswith("difficulty.encore."):
                    continue
                require(value in available, f"歌表 {number} 的 {key} 缺实物 {value}")


def _check_official(original, merged, installed, mapped):
    # 本体歌表之外还要保护已装 DLC 的官方谱和音轨。
    protected = {path for path in installed if path.startswith(("rom/script/", "rom/sound/song/"))}
    protected.update(value for song in original.values() for key, value in song.items()
                     if key == "song_file_name" or key.endswith(".script_file_name"))
    for path in sorted(mapped):
        require(not re.search(r"pv_?0*70[01](?!\d)", path, re.I), f"覆盖教学曲 {path}")
        require(path not in protected, f"覆盖官方谱面或音轨 {path}")

    for number, song in original.items():
        current = merged[number]
        if number in (700, 701):
            require(current == song, f"教学曲 {number} 被改写")
            continue
        # Core 仅追加另唱和更新日期。保留官方原有另唱、谱面和主音轨。
        for key in song.keys() | current.keys():
            if key in ("date", "another_song.length") or (key.startswith("another_song.") and key not in song):
                continue
            require(current.get(key) == song.get(key), f"官方歌表 {number} 被改写 {key}")


def _summary(folder, rows):
    names = defaultdict(set)
    for game in rows:
        parent = ""
        for part in game[1:].split("/"):
            names[parent].add(part)
            parent += "/" + part

    # 以 applied/<序号> 为起点，不计两次运行不同的绝对目录。同一实物只算一次。
    files = {folder / "result.json", *(folder / path for path in library.TABLES)}
    if (folder / "files.map").is_file():
        files.add(folder / "files.map")
    files.update(path for path, _ in rows.values())
    digest = hashlib.sha256()
    total = published = 0
    for name, path in sorted((Path(os.path.relpath(p, folder)).as_posix(), p) for p in files):
        size = path.stat().st_size
        total += size
        if path.is_relative_to(folder):
            published += size
        with path.open("rb") as stream:
            digest.update(name.encode() + b"\0" + hashlib.file_digest(stream, "sha256").digest())
            # 只在核完本轮独立库的实物后释放其缓存，避免连续回读占满 WSL。
            if hasattr(os, "posix_fadvise"):
                os.posix_fadvise(stream.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
    return dict(signature=digest.hexdigest(), bytes=total, published_bytes=published,
                paths=len(rows), max_names=max(map(len, names.values()), default=0))
