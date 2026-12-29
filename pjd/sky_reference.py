"""从本机样本独立计算验收值，再让电脑端内核实际导入并回读。"""

import json
import os
import shutil
import subprocess
import time
from pathlib import Path

from pjd import base, inputs, kit_check, library_check, manifest, song_layer, song_model, work_verify
from pjd.manager_compare import IMPORTED
from pjd.work_verify import require

NAME = "For The Sky mod"
TITLE = "空に免じて"
PACK = "mods-for-the-sky-mod-snicker-45601fff"
KEY = "mods-for-the-sky-mod-snicker-45601fff-4130/pv-4130"
FOLDER, ZIP, SEVEN = NAME, "sky.zip", "sky.7z"
RESERVE = "reserve"
SLOT, MOVED = 983, 984  # 发号规则，空库第一、二个普通号


def prepare(cfg, lab):
    lab.mkdir(parents=True)
    source = lab / NAME
    original = cfg.mods / NAME
    # 样本始终只读。与 Steam 同卷时复用大文件。
    link = os.link if original.drive.lower() == lab.drive.lower() else shutil.copyfile
    shutil.copytree(original, source, copy_function=link)
    require(len([p for p in source.rglob("*") if p.is_file()]) == 12, "样本文件数已变")
    require(library_check._identity(source) == PACK, "配置的包身份不符")
    songs = song_model.read_songs(source)
    require(list(songs) == [4130] and songs[4130]["song_name"] == TITLE, "原号或歌名不符")
    charts = song_model.package(source)["4130"]
    require(set(charts["charts"]) == {d + ".0" for d in song_model.LEVELS} and not charts["reason"],
            "原包应为四档各一张有效谱")
    expected, count = library_check._charts(source, PACK)
    require(count == 4 and expected == {4130: (KEY, charts["revision"], "1")}, "原谱修订或身份复算不符")
    for name in (ZIP, SEVEN):
        subprocess.run(["tar.exe", "-acf", name, NAME], cwd=lab, timeout=100, check=True)
    # 另一个空库先给一首对照歌登记，停用后才能证明换号读回。保留真包全部原件。
    song_layer.prepare(cfg, lab / RESERVE, [900], None)
    tool = base.prepare(cfg)
    dlcs = [r["name"] for r in inputs.image_rows(cfg.profile) if r["name"] != "romfs"]
    require(len(dlcs) == 27, "需要 27 份 DLC")
    stock, metrics = base.make(cfg, tool, dlcs, cfg.build / "base")
    files = {p.relative_to(stock).as_posix(): [p.stat().st_size, manifest.digest(p)]
             for p in stock.rglob("*") if p.is_file()}
    doc = dict(base=stock.name, files=files, metrics=metrics, charts=charts,
               reserve=library_check._identity(lab / RESERVE))
    (lab / "reference.json").write_text(json.dumps(doc, indent=2), "utf-8")
    print(f"电脑底 {stock.name}，{metrics}，{len(files)} 件", flush=True)
    for name in (FOLDER, ZIP, SEVEN):
        convert(cfg, lab, tool[0], stock, name, doc)
    print("仅电脑，三种输入、两次分号通过。RAR 无样本，未验。")


def expected_row(doc, slot):
    return f"{slot}\t{KEY}\t{doc['charts']['revision']}\t1\n".encode()


def convert(cfg, lab, executable, stock, name, doc):
    workspace = lab / ("pc-" + Path(name).suffix.lstrip(".") if name != NAME else "pc-folder")
    mods = workspace / "mods"
    media = workspace / "media"
    mods.mkdir(parents=True)
    media.mkdir()

    def call(op, **params):
        request = dict(params, mods=mods, media=media, base=stock, available=8 << 30)
        data = json.dumps(request, default=lambda p: p.relative_to(cfg.root).as_posix()).encode()
        raw = kit_check.invoke(cfg, [executable, "call", "device-" + op], data, timeout=180)
        (workspace / f"{time.time_ns()}-{op}.json").write_bytes(raw)
        return work_verify.reply(raw, "ok")

    moved = name == SEVEN
    if moved:
        call("import", source=lab / RESERVE, imported=IMPORTED)
        call("disable", id=doc["reserve"])
    accepted(call("import", source=lab / name, imported=IMPORTED))
    current = library_check._published(call, mods, stock, [PACK])
    slot = MOVED if moved else SLOT
    roster = (current / "tables/roster.tsv").read_bytes()
    require(roster == expected_row(doc, slot), f"{name} 歌单与原谱、发号规则不同")
    (lab / f"{slot}.tsv").write_bytes(roster)
    tables = [file for path, (file, _) in library_check._read_map(current).items() if path.endswith("/pv_db.txt")]
    title = f"pv_{slot}.song_name={TITLE}".encode()
    require(any(title in file.read_bytes().splitlines() for file in tables), f"{name} 发布后歌名不符")
    print(f"{name} 导入、应用、回读通过，原号 4130 → {slot}", flush=True)


def accepted(result):
    require([(p.get("id"), p["result"]) for p in result["packs"]] == [(PACK, "imported")],
            "应只收到指定身份的真包")
