"""只用自制的内置底和试验层，确认发布时机及旧底保护。"""

import hashlib
import json
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from pjd import mount


class MountTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = self.root / "source"
        self.source.mkdir()
        self.target = Mock()
        self.dest = "files/base/demo"
        (self.source / "base.json").write_bytes(b"{}")
        self.sha = hashlib.sha256(b"{}").hexdigest()

    def test_verify_before_rename(self):
        def transferred(bundle, remote):
            with tarfile.open(bundle) as archive:
                self.assertEqual(archive.extractfile("base.json").read(), b"{}")

        self.target.push.side_effect = transferred
        for ok in (False, True):
            with self.subTest(ok=ok):
                self.target.reset_mock()
                self.target.shell.side_effect = ["", "", "", f"{self.sha if ok else 'bad'}  ./base.json\n", ""]
                if ok:
                    mount.publish(self.target, self.root, self.source, self.dest)
                else:
                    with self.assertRaisesRegex(ValueError, "base.json.*SHA-256"):
                        mount.publish(self.target, self.root, self.source, self.dest)
                commands = [call.args[0] for call in self.target.shell.call_args_list]
                self.assertIn("sha256sum", commands[3])
                self.assertEqual(ok, "mv files/base/demo.part-" in commands[-1])

    def test_existing_different_base_is_preserved(self):
        self.target.shell.side_effect = ["present", "bad  ./base.json\n"]
        with self.assertRaisesRegex(ValueError, "保留现场"):
            mount.publish(self.target, self.root, self.source, self.dest)
        self.target.push.assert_not_called()

    def test_layer_must_use_the_selected_base(self):
        names = ["tables/roster.tsv", "tables/names.tsv", "tables/font.tsv"]
        (self.source / "tables").mkdir()
        files = {name: 0 for name in names + ["files.map"]}
        for name in files:
            (self.source / name).touch()
        doc = dict(format="pjdfa-result/1", base="full", packs=["demo"], map="files.map", tables=names, files=files)
        result = self.source / "result.json"
        result.write_text(json.dumps(doc), "utf-8")
        mount.stage_layer(self.source, self.root / "applied/1", "full")
        with self.assertRaisesRegex(ValueError, "base"):
            mount.stage_layer(self.source, self.root / "applied/2", "body")
        self.assertEqual(json.loads(result.read_bytes()), doc)
