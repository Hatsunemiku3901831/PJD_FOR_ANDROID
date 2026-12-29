"""K11 自制合表、路径和重复应用对照，不访问本机镜像。"""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from pjd.library_check import FORMAT, TABLES
from tools.pack_files import verify


SONGS = "/rom_switch/rom/"
PATCH = "/rom_switch_dlc/dlc_patch/rom/"
PV = SONGS + "pv_db.txt"
COVER = SONGS + "2d/spr_sel_pv983.farc"
SCRIPT = SONGS + "script/pv_983_hard.dsc"
AUDIO = SONGS + "sound/song/pv_983.ogg"
MOVIE = SONGS + "movie/pv_983.mp4"
STOCK = ("pv_040.song_file_name=rom/sound/song/official.ogg\n"
         "pv_040.difficulty.hard.0.script_file_name=rom/script/original.dsc\n"
         "pv_700.song_name=教学一\npv_701.song_name=教学二\n")
ENTRY = ("pv_983.song_file_name=rom/sound/song/pv_983.ogg\n"
         "pv_983.difficulty.hard.0.script_file_name=rom/script/pv_983_hard.dsc\n"
         "pv_983.movie_file_name=rom/movie/pv_983.mp4\n")
ROSTER = f"983\tdemo/pv-7\t{'a'*64}\t0\n".encode()


class PackFilesTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.base = self.root / "底"
        data = self.base / "files/rom/rom_switch/rom/pv_db.txt"
        data.parent.mkdir(parents=True)
        data.write_bytes(STOCK.encode())
        mount = self.base / "mount"
        mount.mkdir()
        (mount / "spr_db.bin").write_bytes(b"abc")
        (mount / "files.map").write_bytes(b"/rom_switch/rom/2d/spr_db.bin\tspr_db.bin\t3\n")
        inventory = {file.name: {"bytes": file.stat().st_size,
                                  "sha256": hashlib.sha256(file.read_bytes()).hexdigest()} for file in mount.iterdir()}
        romfs = ["rom_switch/rom/script/original.dsc", "rom_ps4/rom/sound/song/official.ogg",
                 "rom_switch/rom/2d/spr_sel_pv701.farc", "rom_switch_dlc/dlc1/rom/script/dlc.dsc",
                 "rom_switch_dlc/dlc1/rom/sound/song/dlc.ogg"]
        (self.base / "base.json").write_text(json.dumps(dict(romfs=romfs, mount=inventory)), "utf-8")
        self.data = {PV: (STOCK + ENTRY).encode(), COVER: b"cover", SCRIPT: b"chart",
                     AUDIO: b"music", MOVIE: b"movie"}
        self.index = 0

    def publish(self, *, empty=False):
        self.index += 1
        folder = self.root / "mods" / "applied" / str(self.index)
        files = dict.fromkeys(TABLES, b"")
        if not empty:
            files[TABLES[0]] = ROSTER
            lines = []
            for key, data in sorted(self.data.items()):
                name = "../../files/demo/song.ogg" if key == AUDIO else "out" + key
                files[name] = data
                lines.append(f"{key}\t{name}\t{len(data)}\n")
            files["files.map"] = "".join(lines).encode()
        for name, data in files.items():
            target = folder / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        doc = dict(format=FORMAT, base=self.base.name, packs=[] if empty else ["demo"],
                   map=None if empty else "files.map", tables=TABLES, files={k: len(v) for k, v in files.items()})
        (folder / "result.json").write_text(json.dumps(doc), "utf-8")
        return folder

    def test_replay_external_file_and_sizes(self):
        folder = self.publish()
        first = verify(folder, self.base, ["demo"])
        self.assertEqual(verify(self.publish(), self.base, ["demo"]), first)
        self.assertEqual((first["paths"], first["max_names"]), (5, 5))
        self.assertEqual(first["bytes"], first["published_bytes"] + 5)
        self.assertEqual(len(first["signature"]), 64)
        song = folder / "../../files/demo/song.ogg"
        song.write_bytes(b"MUSIC")
        self.assertNotEqual(verify(folder, self.base, ["demo"])["signature"], first["signature"])
        song.write_bytes(b"short!")
        with self.assertRaisesRegex(ValueError, "字节"):
            verify(folder, self.base, ["demo"])

    def test_incomplete_table(self):
        for path in list(self.data):
            with self.subTest(path=path):
                raw = self.data.pop(path)
                try:
                    with self.assertRaisesRegex(ValueError, "缺|歌表"):
                        verify(self.publish(), self.base, ["demo"])
                finally:
                    self.data[path] = raw

    def test_scene_and_voices(self):
        self.data[PV] += (b"pv_983.another_song.1.song_file_name=rom/sound/song/official.ogg\n"
                          b"pv_040.another_song.1.song_file_name=rom/sound/song/new.ogg\n")
        with self.assertRaisesRegex(ValueError, "new.ogg"):
            verify(self.publish(), self.base, ["demo"])
        self.data[SONGS + "sound/song/new.ogg"] = b"dub"
        self.data[PATCH + "dlc_patch_pv_db.txt"] = ENTRY.replace("_hard.dsc", "_hard_3d.dsc").encode()
        with self.assertRaisesRegex(ValueError, "3d.dsc"):
            verify(self.publish(), self.base, ["demo"])
        self.data[PATCH + "script/pv_983_hard_3d.dsc"] = b"3D"
        verify(self.publish(), self.base, ["demo"])

    def test_protected_files_and_rows(self):
        for name in ("script/original.dsc", "sound/song/official.ogg", "2d/spr_sel_pv701.farc",
                     "script/dlc.dsc", "sound/song/dlc.ogg", "light_param/PV_700_stage.txt"):
            with self.subTest(name=name):
                self.data[PATCH + name] = b"overwrite"
                with self.assertRaisesRegex(ValueError, "官方|教学"):
                    verify(self.publish(), self.base, ["demo"])
                del self.data[PATCH + name]
        self.data[SONGS + "2d/spr_sel_pv7010.farc"] = b"other"
        verify(self.publish(), self.base, ["demo"])
        for field in ["original.dsc", "official.ogg", "教学一", "教学二"]:
            self.data[PV] = (STOCK.replace(field, "改") + ENTRY).encode()
            with self.assertRaisesRegex(ValueError, "官方|教学"):
                verify(self.publish(), self.base, ["demo"])

    def test_uninstalled_official_encore_cannot_hide_new_reference(self):
        key = b".difficulty.encore.0.script_file_name=rom/script/unavailable.dsc\n"
        stock = self.base / "files/rom/rom_switch/rom/pv_db.txt"
        stock.write_bytes(stock.read_bytes() + b"pv_040" + key)
        self.data[PV] += b"pv_040" + key
        verify(self.publish(), self.base, ["demo"])
        self.data[PV] += b"pv_983" + key
        with self.assertRaisesRegex(ValueError, "unavailable.dsc"):
            verify(self.publish(), self.base, ["demo"])

    def test_missing_required_fields_and_unlisted_scene(self):
        for field in ("song_file_name", "script_file_name"):
            self.data[PV] = (STOCK + "".join(line for line in ENTRY.splitlines(True) if field not in line)).encode()
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "歌表"):
                verify(self.publish(), self.base, ["demo"])
        self.data[PV] = (STOCK + ENTRY).encode()
        self.data[PATCH + "dlc_patch_pv_db.txt"] = ENTRY.replace("pv_983.", "pv_700.").encode()
        with self.assertRaisesRegex(ValueError, "官方"):
            verify(self.publish(), self.base, ["demo"])

    def test_only_base(self):
        folder = self.publish(empty=True)
        self.assertEqual(verify(folder, self.base, [])["paths"], 0)
        (self.base / "mount/spr_db.bin").write_bytes(b"bad")
        with self.assertRaisesRegex(ValueError, "底"):
            verify(folder, self.base, [])
