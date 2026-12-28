"""只用程序生成的短表检查 K10 读表器。"""

import struct
import hashlib
import io
import tarfile
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pjd import module_verify as verify, modules


def words(*numbers):
    return struct.pack(f"<{len(numbers)}I", *numbers)


def farc(entries):
    names = [key.encode() + b"\0" for key in entries]
    header = 12 + sum(len(name) + 8 for name in names)
    result = bytearray(struct.pack(">4sII", b"FArc", header - 8, 1))
    for name, body in zip(names, entries.values()):
        result.extend(name + struct.pack(">II", header, len(body)))
        header += len(body)
    return bytes(result) + b"".join(entries.values())


def properties(**groups):
    fields = {}
    for key, rows in groups.items():
        menu = ".data_list" if key in ("module", "cstm_item") else ""
        fields[f"{key}{menu}.length"] = len(rows)
        for i, row in enumerate(rows):
            fields.update({f"{key}.{i}.{k}": v for k, v in row.items()})
    return "".join(f"{k}={v}\n" for k, v in sorted(fields.items())).encode()


def texture(*values):
    # 一张 BC3 贴图，横向每 4 像素一块。块内字节用不同编号区分。
    body = b"".join(bytes([k]) * 16 for k in values)
    return words(0x03505854, 1, 1, 16, 0x04505854, 1, 257, 16,
                 0x02505854, 4 * len(values), 4, 9, 0, len(body)) + body


def separate_textures(values):
    # 单级 4×4 BC3 的贴图记录为 56 字节，组头后接偏移表。
    n = len(values)
    return words(0x03505854, n, n, *(12 + 4 * n + 56 * i for i in range(n))) + b"".join(
        texture(value)[16:] for value in values)


def picture(values, order, *, bad_uv=False, shared=True):
    n, columns = len(values), len(values) if shared else 1
    count = 1 if shared else n
    names = 32 + 40 * n
    sprites = names + 4 * count
    start = sprites + 4 * n + 8 * n
    data = bytearray(words(0, start + 2 + 2 * n, count, n, 32, names, sprites, sprites + 4 * n))
    for index in order:
        sheet, x = divmod(index, columns)
        right = (x + 1) / columns
        data.extend(struct.pack("<II8f", sheet, 0, x / columns, 0, right / 2 if bad_uv else right, 1, x * 4, 0, 4, 4))
    data.extend(words(*([start] * count), *(start + 2 + 2 * i for i in range(n))))
    data.extend(bytes(8 * n) + b"T\0" + b"A\0B\0C\0"[:2 * n])
    return bytes(data) + (texture(*values) if shared else separate_textures(values))


def thumbnail(value, levels, *, wrong_second=False):
    one = picture([value], [0])
    start = struct.unpack_from("<I", one, 4)[0]
    offsets = [12 + 4 * levels + 40 * i for i in range(levels)]
    header = words(0x03505854, 1, 1, 16, 0x04505854, levels, 256 + levels, *offsets)
    data = bytearray(one[:start] + header)
    for i in range(levels):
        shade = 99 if wrong_second and i == 1 else value + 10 * i
        data.extend(words(0x02505854, 4 >> i, 4 >> i, 9, i, 16) + bytes([shade]) * 16)
    return bytes(data)


def model(first, texture_id, slot):
    # 网格号 7，一项材质有一个使用中的贴图槽。
    header = words(0x05062500, 1, 0, 36, 0, 40, 44, 48, 2, 60, 56, 7, first, texture_id) + b"M\0\0\0"
    material = bytearray(b"\xff" * 0x4b0)
    struct.pack_into("<I", material, 24, slot)
    return header + bytes(32) + words(1, 40) + material


def catalog(names, *, sprite=False):
    # 模型或精灵登记。每组各有一件实物。
    n, stride = len(names), 16 if sprite else 36
    start = (16 if sprite else 20) + stride * n
    data = bytearray(start + n * (12 if sprite else 8))

    def add(value):
        pos = len(data)
        data.extend(value.encode() + b"\0")
        return pos

    if sprite:
        data[:16] = words(n, 16, n, start)
    else:
        data[:20] = words(n, 4000 + n - 1, 20, n, start)
    for i, name in enumerate(names):
        if sprite:
            data[16 + i * stride:32 + i * stride] = words(0x10000 + i, add(name), add(name + ".bin"), i)
            data[start + 12 * i:start + 12 * i + 12] = words(0x20000 + i, add("A"), i << 15)
        else:
            group = 4000 + i
            data[20 + i * stride:40 + i * stride] = words(add(name), group, add("o"), add("t"), add(name + ".farc"))
            data[start + 8 * i:start + 8 * i + 8] = words(group << 16 | 7, add("M"))
    return bytes(data)


def wardrobe(root, error=None):
    """两个自制包，每次只改一种关联。共用 COS 时同时改列表，验证回读实物仍能判错。"""
    layer = root / "applied"
    (layer / "tables").mkdir(parents=True)
    titles = [modules.GREEN, modules.X]
    selection, labels, clothes, hair, codes, parts, thumbs = [], [], [], [], [], [], []
    output = {}
    for i, (suit, item) in enumerate([(893, 1893), (997, 1300)]):
        rom = root / titles[i] / "rom"
        (rom / "lang2").mkdir(parents=True)
        (rom / "2d").mkdir()
        source = "cn.module.893='甲'\ncn.customize.1893='甲发'" if i == 0 else "cn.1272='乙'\ncn.2236='乙发'"
        (rom / "lang2/mod_str_array.toml").write_text(source, encoding="utf8")
        cid, hid, cos = 701 + i, 901 + i, 21 if error == "shared" else 21 + i
        selection.append(dict(costumes=[dict(source=suit, id=cid, cos=cos)], items=[dict(source=item, id=hid, bind=cid)]))
        who = "甲乙"[i]
        title = "乙甲"[i] if error == "names" else who
        labels.extend([f"1\t{cid}\t{title}\n", f"2\t{hid}\t{who}发\n"])
        clothes.append(dict(id=cid, chara="MIKU", name="乙甲"[i] if error == "menu" else who,
                           cos=f"COS_{43 - cos if error == 'cos' else cos:03}"))
        hair.append(dict(id=hid, parts="KAMI", name=who + "发", obj_id=20000 + i,
                         bind_module=1403 - cid if error == "bind" else cid))
        codes.append({"id": 20 + i, "item.length": 1, "item.0": 20000 + i})
        parts.append({"no": 20000 + i, "objset.length": 1, "objset.0": "AB"[i],
                      "data.obj.0.uid": "MISSING" if error == "mesh" and i == 0 else "M"})
        for template, old, new in [("spr_sel_md{}cmn", suit, cid), ("spr_cmnitm_thmb{}", item, hid)]:
            name = template.format(new)
            thumbs.append(name)
            value = 1 + 2 * i + int(old == item)
            original = rom / "2d" / (template.format(old) + ".farc")
            original.write_bytes(farc({"old.bin": thumbnail(value, 3)}))
            if error == "preview" and old == suit:
                value = 4 - value
            preview = thumbnail(value, 2, wrong_second=error == "second" and old == 893)
            output["2d/" + name + ".farc"] = farc({name + ".bin": preview})
        first = 90000 + 2 * i
        tex = 200000 if error == "texture" and i == 0 else first + 1
        slot = 200000 if error == "slot" and i == 0 else first
        image = texture(3) if error == "missing" and i == 0 else separate_textures([3 + 2 * i, 4 + 2 * i])
        output["objset/" + "AB"[i] + ".farc"] = farc({"o": model(first, tex, slot), "t": image})
    output["end_gm_module_tbl.farc"] = farc({"gm_module_id.bin": properties(module=clothes)})
    output["end_gm_customize_item_tbl.farc"] = farc({"gm_customize_item_id.bin": properties(cstm_item=hair)})
    output["end_chritm_prop.farc"] = farc({"mikitm_tbl.txt": properties(cos=codes, item=parts)})
    for name, start in [("module", 701), ("customize_item", 901)]:
        output[f"end_{name}_info.txt"] = f"{name}.1={start}\n{name}.2={start + 1}\n{name}.length=2\n".encode()
    output["objset/end_obj_db.bin"] = catalog("AB")
    output["objset/end_tex_db.bin"] = words(4, 8, 90000, 40, 90001, 42, 90002, 44, 90003, 46) + b"W\0X\0Y\0Z\0"
    output["2d/end_spr_db.bin"] = catalog(thumbs, sprite=True)
    output["objset/dlc_patch_obj_db.bin"] = words(1, 10000, 20, 0, 56, 56, 10000, 56, 56, 56) + bytes(16) + b"S\0"
    output["objset/dlc_patch_tex_db.bin"] = words(1, 8, 200000, 16) + b"S\0"
    listing = []
    for name, data in sorted(output.items()):
        path = layer / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        listing.append(f"/{verify.LAYER}{name}\t{name}\t{len(data)}\n")
    (layer / "files.map").write_bytes("".join(listing).encode())
    (layer / "tables/names.tsv").write_bytes("".join(labels).encode())
    assets = dict(modules=range(1, 631), customs=range(846), textures=[[1, 9]], roles={"mikitm": dict(cos=[0], items=[1])})
    return layer, assets, verify.source_names(root, titles), selection


class ModuleChecks(unittest.TestCase):
    def test_cases(self):
        for kind in modules.SAMPLES:
            data = modules.expectations(Path(__file__).resolve().parents[1], kind)
            self.assertEqual(data[modules.X], (1, 1, 0))

    def test_source_inventory(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            contents = {
                "config.toml": b"include=['.']\n", "rom/movie/clip.usm": b"original",
                "rom/LogsExtra/entry": b"one", "rom/Osage_Play_Data/model.farc": b"opd",
                "rom/photo_print/p": b"two", "rom/Logs/x.txt": b"logs", "tool.DlL": b"dll",
            }
            for relative, data in contents.items():
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            count, size, kept = verify.source_inventory(root)
            self.assertEqual((count, size), (7, sum(map(len, contents.values()))))
            self.assertEqual(set(kept), {"config.toml", "rom/movie/clip.usm", "rom/LogsExtra/entry"})
            with self.assertRaisesRegex(ValueError, "完整 X"):
                verify.complete_x(root)

    def test_transfer(self):
        # 只用自制数据。传入时不删 R08 的件，交给真正的收包入口忽略。
        with TemporaryDirectory() as tmp:
            source = Path(tmp) / "整包 A"
            files = {"config.toml": b"include=['.']", "rom/movie/a.usm": b"original",
                     "rom/osage_play_data/test.farc": b"ignored", "rom/汉字/a": b"abc"}
            for name, data in files.items():
                path = source / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            output = io.BytesIO()
            with tarfile.open(fileobj=output, mode="w|") as bundle:
                modules.add_source(bundle, source)
            output.seek(0)
            with tarfile.open(fileobj=output, mode="r|") as bundle:
                actual = {item.name: bundle.extractfile(item).read() for item in bundle if item.isfile()}
            self.assertEqual(actual, {"整包 A/" + name: data for name, data in files.items()})

    def test_transfer_marker(self):
        with TemporaryDirectory() as tmp:
            source = Path(tmp) / "原件"
            source.mkdir()
            marker = Path(tmp) / "x.ready"
            files = [source / key for key in ("甲", "乙", "丙")]
            for file in files:
                file.touch()
            with patch.object(modules, "transfer", side_effect=ValueError("少传一件")):
                with self.assertRaisesRegex(ValueError, "少传一件"):
                    modules.transfer_x(None, source, "input", marker)
                self.assertFalse(marker.exists())
            with patch.object(modules, "transfer") as send:
                modules.transfer_x(None, source, "input", marker)
                self.assertEqual(send.call_count, 2)
                self.assertCountEqual([f for call in send.call_args_list for f in call.args[-1]], files)
                self.assertTrue(marker.exists())
                with self.assertRaises(FileExistsError):
                    modules.transfer_x(None, source, "input", marker)

    def test_index_originals(self):
        digest = hashlib.sha256(b"original").hexdigest()
        other = hashlib.sha256(b"changed").hexdigest()
        wanted = {"rom/movie/clip.usm": (8, digest), "rom/a": (7, other)}
        movie = dict(movie={}, bytes=7, sha256=other, originalBytes=8, originalSha256=digest)
        rows = {"rom/movie/clip.usm": movie, "rom/a": dict(bytes=7, sha256=other)}
        verify.check_index(rows, wanted)
        for wrong in [
            {"rom/movie/clip.usm": movie},
            {**rows, "extra": rows["rom/a"]},
            {"rom/movie/clip.usm": movie, "rom/A": rows["rom/a"]},
            {**rows, "rom/a": dict(bytes=8, sha256=other)},
            {**rows, "rom/a": dict(bytes=7, sha256=digest)},
            {**rows, "rom/a": dict(bytes=7, sha256=digest, originalBytes=7, originalSha256=other)},
            {**rows, "rom/movie/clip.usm": {**movie, "originalBytes": 7}},
            {**rows, "rom/movie/clip.usm": {**movie, "originalSha256": other}},
            {**rows, "rom/movie/clip.usm": dict(movie={}, bytes=8, sha256=digest)},
        ]:
            with self.assertRaises(ValueError):
                verify.check_index(wrong, wanted)

    def test_windows_paths(self):
        self.assertEqual(verify.windows_path(r"C:\lib\applied\1\..\..\cache\a"), r"\\?\C:\lib\cache\a")
        self.assertEqual(verify.windows_path(r"\\wsl.localhost\distro\K10\applied\1\..\..\files\a"),
                         r"\\?\UNC\wsl.localhost\distro\K10\files\a")

    def test_x_scene_count(self):
        pack = {"songs": [{"status": "ok"}] * 30 + [{"status": "rejected"}] * 2, "scene": True}
        modules.check_x(pack, {"scene": 30})
        for count in (0, 1, 29, 31):
            with self.assertRaises(ValueError):
                modules.check_x(pack, {"scene": count})
        with self.assertRaises(ValueError):
            modules.check_x({**pack, "songs": pack["songs"][1:]}, {"scene": 30})

    def test_miku_solo(self):
        pack = {"songs": [], "scene": True}
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "model").write_bytes(b"m")
            mapping = root / "files.map"
            mapping.write_text("/rom/objset/end_obj_db.bin\tmodel\t1\n", "utf8")
            modules.check_miku(pack, {"scene": 0}, root)
            with self.assertRaisesRegex(ValueError, "衣装"):
                modules.check_miku({**pack, "songs": [{}]}, {"scene": 0}, root)
            with self.assertRaisesRegex(ValueError, "衣装"):
                modules.check_miku(pack, {"scene": 1}, root)
            mapping.write_text("/rom/objset/dlc_patch_obj_db.bin\tmodel\t1\n", "utf8")
            with self.assertRaisesRegex(ValueError, "衣装"):
                modules.check_miku(pack, {"scene": 0}, root)

    def test_names(self):
        with TemporaryDirectory() as name:
            layer = Path(name)
            file = layer / "tables/names.tsv"
            file.parent.mkdir()
            file.write_bytes("1\t2\t甲\n2\t2\t乙\n".encode())
            self.assertEqual(verify.names(layer), {(1, 2): "甲", (2, 2): "乙"})
            file.write_bytes("1\t2\t甲\n1\t2\t乙\n".encode())
            with self.assertRaises(ValueError):
                verify.names(layer)
            file.write_bytes(b"")
            self.assertFalse(verify.names(layer))

    def test_duplicate(self):
        with self.assertRaises(ValueError):
            verify.rows({"item.length": "2", "item.0.no": "7", "item.1.no": "7"}, "item", "no")
        with self.assertRaises(ValueError):
            verify.texture_ids(words(2, 8, 90000, 24, 90000, 26) + b"x\0y\0")

    def test_texture(self):
        pixel = bytes([88]) * 16
        header = words(0x03505854, 1, 1, 16, 0x04505854, 1, 257, 16, 0x02505854, 4, 4, 9, 0, 16)
        self.assertEqual(verify.images(header + pixel, small=True), [[(4, 4, 9, pixel)]])
        with self.assertRaises(ValueError):
            verify.images(header + pixel[:-1])

    def test_sprite(self):
        data = words(1, 16, 1, 32, 0x10000, 44, 46, 0, 0x20000, 48, 0) + b"a\0b\0c\0"
        self.assertEqual(verify.graphics_ids(data), ({0x10000}, {0x20000}))

    def test_verify_two_packs(self):
        with TemporaryDirectory() as root:
            self.assertEqual(verify.verify(*wardrobe(Path(root))), (2, 2, 0))

    def test_wrong_association(self):
        for field, error in [("names", "名称"), ("cos", "COS"), ("shared", "COS"), ("bind", "绑定"), ("preview", "预览"),
                             ("second", "预览"), ("menu", "菜单名字"), ("texture", "贴图号"), ("slot", "材质"),
                             ("missing", "贴图数量"), ("mesh", "网格")]:
            with self.subTest(field=field), TemporaryDirectory() as root:
                args = wardrobe(Path(root), field)
                with self.assertRaisesRegex(ValueError, error):
                    verify.verify(*args)

    def test_shared_texture(self):
        with TemporaryDirectory() as root:
            path = Path(root) / "pair.farc"
            path.write_bytes(farc({"spr_pair.bin": picture([1, 2], [0, 1])}))
            verify.check_pair(path)
            for raw in [picture([1, 2], [1, 0]), picture([1, 2], [0, 1], bad_uv=True), picture([2, 1], [0, 1])]:
                path.write_bytes(farc({"spr_pair.bin": raw}))
                with self.assertRaises(ValueError):
                    verify.check_pair(path)

    def test_bad_crop(self):
        with TemporaryDirectory() as root:
            path = Path(root) / "atlas.farc"
            path.write_bytes(farc({"spr_menu.bin": picture([1, 2, 3], [0, 1, 2], shared=False)}))
            verify.check_pixels(path)
            path.write_bytes(farc({"spr_menu.bin": picture([1, 2, 3], [0, 1, 2], shared=False, bad_uv=True)}))
            with self.assertRaises(ValueError):
                verify.check_pixels(path)
