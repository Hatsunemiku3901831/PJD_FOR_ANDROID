"""D2 乙的本机样本。只改新写入的文件，包原件保持只读。"""

import re
import tomllib
from pathlib import Path

from pjd import library_check, manifest, song_model
from pjd.showcase_cases import GREEN, HYPER, RESTORE
from pjd.work_verify import require
from tools.pack_bad import fixture

SEGA = "Miku sings SEGA"
LOGO = Path("rom/sound/bgm/SEGAlogo_Attack_White_Ver.4.ogg")
DB = Path("rom/mod_pv_db.txt")
NAMES = Path("rom/lang2/mod_str_array.toml")
IDS = {
    HYPER: "mods-hyperbole-song-pack-t-keikei-041a180d",
    RESTORE: "mods-restore-cut-songs-m-m-swigz-keik-1ace20ee",
    GREEN: "mods-green-peony-green-peony-project-120e525f",
    SEGA: "mods-vocaloid-sings-sega-sh1r8-871d23f7",
}
REMOVED = {HYPER: 914, RESTORE: 207}


def make(cfg, lab):
    tone = fixture(cfg, "MediaTests.swift", "sine")
    quiet = silence(tone)
    require(manifest.digest(cfg.mods / SEGA / LOGO).startswith("5fe951bf"), "标志声音原件变化")
    for index, (name, identity) in enumerate(IDS.items(), 1):
        source = cfg.mods / name
        require(library_check._identity(source) == identity, f"{name} 原包身份变化")
        for variant in ("old", "other", "new"):
            folder = lab / f"{variant}-{index}"
            folder.mkdir()
            build(source, folder, variant, tone, quiet)
            actual = library_check._identity(folder)
            require((actual != identity) == (variant == "other"), f"{folder.name} 样本身份异常")
    return quiet


def build(source, folder, variant, tone, quiet):
    name = source.name
    number = REMOVED.get(name)
    for path in source.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(source)
        if variant == "old" and ((number and str(number) in path.name) or (name == GREEN and rel == NAMES)):
            continue
        if variant == "new" and name == HYPER and rel not in (Path("config.toml"), DB) and "914" not in path.name:
            continue
        dest = folder / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        if variant == "other" and rel == Path("config.toml"):
            text = path.read_text("utf-8-sig")
            title = tomllib.loads(text)["name"]
            text, count = re.subn(r'(?m)^(name\s*=\s*")' + re.escape(title) + '"', r'\g<1>' + title + ' 乙"', text)
            require(count == 1, f"{name} 配置没有唯一名称")
            dest.write_text(text, "utf-8", newline="\n")
        elif rel == DB and variant != "new":
            text = path.read_text("utf-8-sig")
            if variant == "old":
                text = "".join(line for line in text.splitlines(keepends=True) if not line.startswith(f"pv_{number}."))
            else:
                text = re.sub(r"(?m)^(.+\.song_name=.*)$", r"\g<1>乙", text)
                if name == RESTORE:
                    text, count = re.subn(r"(?m)^(pv_027\.field\.\d+\.stage=).+$", r"\g<1>STG_MISSING_D2", text)
                    require(count == 2, "27 的两处舞台声明有变化")
            dest.write_text(text, "utf-8", newline="\n")
        elif rel == LOGO and variant != "new":
            dest.write_bytes(quiet if variant == "old" else tone)
        else:
            dest.hardlink_to(path)


def silence(tone):
    # 只用 MediaTests 一秒自制样本的两页 Vorbis 头和时钟。各长窗包两个声道都不送频谱。
    result = bytearray()
    offset = 0
    for index in range(4):
        size = 27 + tone[offset + 26]
        head = tone[offset:offset + 27]
        lengths = tone[offset + 27:offset + size]
        end = offset + size + sum(lengths)
        if index < 2:
            result.extend(tone[offset:end])
        else:
            packets = sum(length < 255 for length in lengths)
            page = bytearray(head[:26] + bytes([packets]) + b"\x01" * packets + b"\x0e" * packets)
            page[22:26] = song_model.page_crc(page)
            result.extend(page)
        offset = end
    require(offset == len(tone) and song_model.vorbis(bytes(result)), "静音样本无效")
    return bytes(result)
