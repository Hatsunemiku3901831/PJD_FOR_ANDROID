"""用临时目录和假手机检验传输。测试数据均为自制。"""

import hashlib
import json
import shlex
import tarfile
import tempfile
import unittest
from types import SimpleNamespace
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch

from pjd import deploy, phone


def sha(data):
    return hashlib.sha256(data).hexdigest()


class FakePhone:
    def __init__(self):
        self.files = {}
        self.pushed = []
        self.free = 1 << 30
        self.limit = None
        self.launches = self.installs = 0
        self.apk = None
        self.corrupt = False
        self.verified = []

    def stage(self, name, seconds):
        return nullcontext()

    def available(self):
        return self.free

    def install(self, path, *, probe=False):
        self.probe = probe
        value = sha(path.read_bytes())
        if self.apk != value:
            self.installs += 1
            self.apk = value

    def launch(self):
        self.launches += 1

    def cool(self):
        return 0

    def push(self, path, dest, timeout=120):
        if self.limit == len(self.pushed):
            raise ConnectionError("传输断开")
        name = dest.removeprefix(phone.ROOT + "/")
        if name == ".pjdfa-transfer.tar":
            with tarfile.open(path) as archive:
                self.bundle = {m.name: archive.extractfile(m).read() for m in archive}
            self.pushed.append(tuple(self.bundle))
        elif name == ".pjdfa-chunk":
            self.chunk = path.read_bytes()
            self.pushed.append(self.chunk)
        else:
            raise AssertionError(dest)

    def shell(self, command, timeout=30):
        if command.startswith("[ -f "):
            path = shlex.split(command)[-1]
            if path in self.files:
                self.verified.append(path)
                return f"{sha(self.files[path])}  {path}"
            return ""
        if command.startswith("[ -d "):
            folder = shlex.split(command.split("find ", 1)[1])[0]
            return "\n".join(f"{sha(data)}  {p}" for p, data in self.files.items() if p.startswith(folder + "/"))
        args = shlex.split(command.split(" && ", 1)[1])
        if args[0] == "sha256sum":
            self.verified.append(args[1])
            return f"{sha(self.files[args[1]])}  {args[1]}"
        if args[0] == "tar":
            self.files.update(self.bundle)
            if self.corrupt:
                self.files[next(iter(self.bundle))] = b"?"
        elif args[0] == "if":
            path = args[3]
            if path in self.files:
                data = self.files[path]
                return f"{len(data)}\n{sha(data)}  {path}"
        elif args[0] == "cat":
            path = args[3]
            self.files[path] = (self.files[path] if args[2] == ">>" else b"") + self.chunk
        elif args[0] == "mkdir":
            self.files[args[-1]] = self.files.pop(args[-2])
        else:
            raise AssertionError(command)
        return ""


class DeployTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.package = self.root / "test.apk"
        self.package.write_bytes(b"apk")
        self.target = FakePhone()
        self.folders = {"game/RomFS": self.root / "base", "generated": self.root / "launch"}
        for folder in self.folders.values():
            folder.mkdir()
        (self.folders["game/RomFS"] / "a b").write_bytes(b"123")
        (self.folders["generated"] / "manifest.json").write_bytes(b"{}")
        self.chunk = patch.object(deploy, "CHUNK", 4)
        self.chunk.start()
        self.addCleanup(self.chunk.stop)

    def upload(self):
        deploy.deploy(self.target, self.package, self.root, self.folders)

    def test_prepare_for_play_leaves_launcher_closed(self):
        deploy.deploy(self.target, self.package, self.root, self.folders, launch=False)
        self.assertTrue(self.target.probe)
        self.assertEqual(self.target.files["generated/manifest.json"], b"{}")
        self.assertEqual(self.target.launches, 0)

    def images(self):
        cfg = SimpleNamespace(profile=self.root, images=self.root / "images", inputs=self.root / "inputs")
        (cfg.images / "aoc").mkdir(parents=True)
        rows = []
        for name, data in [("1", b"I"), ("7", b"SEVEN"), ("romfs", b"BODY1234")]:
            row = dict(name=name, bytes=str(len(data)), sha256=sha(data), songs="Yellow" if name == "7" else "")
            deploy.inputs.image_path(cfg.images, row).write_bytes(data)
            rows.append(row)
        with patch.object(deploy.inputs, "image_rows", return_value=rows):
            self.folders = deploy.sources(cfg, self.folders["generated"])
        self.cfg = cfg

    def test_private_thumbnail_is_verified_and_deployed_apart_from_apk(self):
        name, data = "spr_sel_pvtmb.bin", b"test"
        src = self.root / "inputs" / name
        src.parent.mkdir()
        src.write_bytes(data)
        (self.root / "content-lock.json").write_text(json.dumps({"pieces": {name: sha(data)}}), "utf-8")
        self.images()
        self.assertTrue(self.folders["game/" + name].separate)
        self.upload()
        self.assertEqual(self.target.files["game/" + name], data)
        self.assertEqual(self.package.read_bytes(), b"apk")
        self.assertNotIn("generated/" + name, self.target.files)
        src.write_bytes(b"fail")
        with self.assertRaisesRegex(ValueError, name):
            deploy.inputs.thumbnail(self.cfg)

    def test_failed_base_does_not_activate_its_thumbnail(self):
        item = deploy.File(deploy.ATLAS, self.package, 3, sha(b"apk"))
        with patch.object(deploy.mount, "publish", side_effect=ValueError("旧底摘要不符")):
            with self.assertRaisesRegex(ValueError, "旧底摘要不符"):
                deploy.deploy(self.target, self.package, self.root, {item.name: item}, base=self.root)
        self.assertNotIn(deploy.ATLAS, self.target.files)

    def test_mount_uses_the_member_in_the_verified_base(self):
        name, data = deploy.ATLAS, b"test"
        base = self.root / "stock"
        member = base / "files/jp" / deploy.inputs.THUMBNAIL
        member.parent.mkdir(parents=True)
        self.assertFalse(deploy.pending_thumbnail(self.target, base))
        member.write_bytes(data)
        todo = deploy.pending_thumbnail(self.target, base)
        self.assertFalse(self.target.pushed)
        deploy.push(self.target, self.root, todo)
        self.assertEqual(self.target.files[name], data)
        self.assertFalse(deploy.pending_thumbnail(self.target, base))
        self.target.files[name] = b"conflict"
        with self.assertRaisesRegex(ValueError, name):
            deploy.pending_thumbnail(self.target, base)
        self.assertEqual(self.target.files[name], b"conflict")

    def test_existing_thumbnail_survives_missing_local_member(self):
        self.images()
        name = "game/spr_sel_pvtmb.bin"
        self.target.files[name] = b"previous"
        with self.assertRaisesRegex(ValueError, name):
            self.upload()
        self.assertEqual(self.target.files[name], b"previous")
        self.assertFalse(self.target.pushed)

    def test_images_verified_in_order_and_loose_files_ignored(self):
        self.images()
        self.target.files["game/aoc/7/old"] = b"old"
        self.upload()
        self.assertEqual(self.target.pushed[:5], [b"BODY", b"1234", b"SEVE", b"N", b"I"])
        self.assertEqual(self.target.verified[:3],
                         [f".pjdfa-{sha(data)}.part" for data in (b"BODY1234", b"SEVEN", b"I")])
        self.assertEqual(self.target.files["game/aoc/7/old"], b"old")
        self.target.pushed.clear()
        self.target.files["game/aoc/1.img"] = b"?"
        self.upload()
        self.assertEqual(self.target.pushed, [b"I"])
        self.assertEqual(self.target.files["game/aoc/1.img"], b"I")

    def test_mismatched_image_preserves_previous_and_stops_before_dlc(self):
        self.images()
        self.target.files["game/romfs.img"] = b"old"
        (self.root / "images/romfs.img").write_bytes(b"12345678")
        with self.assertRaisesRegex(ValueError, "SHA-256.*romfs.img"):
            self.upload()
        self.assertEqual(self.target.files["game/romfs.img"], b"old")
        self.assertEqual(self.target.launches, 0)
        self.assertEqual(self.target.pushed, [b"1234", b"5678"])

    def test_disconnect_keeps_complete_files(self):
        self.target.limit = 1
        with self.assertRaises(ConnectionError):
            self.upload()
        self.assertEqual(self.target.launches, 0)
        self.target.limit = None
        self.upload()
        self.assertEqual(self.target.pushed, [("game/RomFS/a b",), ("generated/manifest.json",)])
        self.assertEqual(self.target.installs, 1)
        self.assertEqual(self.target.launches, 1)

    def test_resumes_verified_large_prefix(self):
        (self.folders["game/RomFS"] / "big").write_bytes(b"ABCDEFGHIJ")
        self.target.limit = 1
        with self.assertRaises(ConnectionError):
            self.upload()
        self.target.limit = None
        self.upload()
        self.assertEqual(self.target.pushed[:3], [b"ABCD", b"EFGH", b"IJ"])
        self.assertEqual(self.target.files["game/RomFS/big"], b"ABCDEFGHIJ")

    def test_same_size_and_same_apk(self):
        self.upload()
        self.target.files["game/RomFS/a b"] = b"456"
        self.target.pushed.clear()
        self.upload()
        self.assertEqual(self.target.pushed, [("game/RomFS/a b",)])
        self.target.pushed.clear()
        self.upload()
        self.assertEqual(self.target.pushed, [])
        self.assertEqual((self.target.installs, self.target.launches), (1, 3))

    def test_space_checked_before_install(self):
        self.target.free = 2
        with self.assertRaisesRegex(ValueError, "需要.*剩余 2"):
            self.upload()
        self.assertEqual((self.target.installs, self.target.pushed, self.target.launches), (0, [], 0))

    def test_bad_transfer_never_starts(self):
        self.target.corrupt = True
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            self.upload()
        self.assertEqual(self.target.launches, 0)
