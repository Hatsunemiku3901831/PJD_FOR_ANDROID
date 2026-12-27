"""用临时目录和假手机检验传输。测试数据均为自制。"""

import hashlib
import shlex
import tarfile
import tempfile
import unittest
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

    def stage(self, name, seconds):
        return nullcontext()

    def available(self):
        return self.free

    def install(self, path):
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
        if command.startswith("[ -d "):
            folder = shlex.split(command.split("find ", 1)[1])[0]
            return "\n".join(f"{sha(data)}  {p}" for p, data in self.files.items() if p.startswith(folder + "/"))
        args = shlex.split(command.split(" && ", 1)[1])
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
