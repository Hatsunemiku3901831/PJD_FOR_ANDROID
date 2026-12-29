"""只用自制包、假工作应答和本机临时库，不执行设备命令。"""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from pjd import config, song_model
from pjd.showcase_changes import changes
from pjd.showcase_device import Session, compare
from pjd.showcase_packs import HYPER, build, fixture, silence
from pjd.showcase_update import STAGES, verify_costumes


class UpdateTests(unittest.TestCase):
    def test_variants_keep_source_untouched(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        source = root / HYPER
        (source / "rom").mkdir(parents=True)
        (source / "config.toml").write_text('name = "自制"\n', "utf-8")
        db = "pv_133.song_name=旧\npv_914.song_name=新\n"
        (source / "rom/mod_pv_db.txt").write_text(db, "utf-8")
        for key in ("133", "914"):
            (source / f"rom/pv_{key}.dsc").write_bytes(b"sample")
        for mode in ("old", "other", "new"):
            (root / mode).mkdir()
            build(source, root / mode, mode, b"", b"")
        self.assertFalse((root / "old/rom/pv_914.dsc").exists())
        self.assertFalse((root / "new/rom/pv_133.dsc").exists())
        self.assertEqual((root / "new/rom/mod_pv_db.txt").read_text("utf-8"), db)
        self.assertNotIn("914", (root / "old/rom/mod_pv_db.txt").read_text("utf-8"))
        self.assertIn("旧乙", (root / "other/rom/mod_pv_db.txt").read_text("utf-8"))
        self.assertEqual((source / "rom/mod_pv_db.txt").read_text("utf-8"), db)

    def test_silent_pages(self):
        tone = fixture(SimpleNamespace(root=config.ROOT), "MediaTests.swift", "sine")
        quiet = silence(tone)
        self.assertTrue(song_model.vorbis(quiet))
        self.assertNotEqual(quiet, tone)
        self.assertFalse(song_model.vorbis(quiet[:-1] + b"x"))

    def test_group_order_and_update_kind(self):
        entry = dict(old="a", other="b", new="c", id="甲", other_id="乙", rule="U04")
        stages, orders = [], []

        def call(operation, **params):
            if operation == "import":
                path = params["source"]
                pack = dict(id="乙" if path == "b" else "甲", result="updated" if path == "c" else "imported")
                if path == "c":
                    pack["updateRule"] = "U04"
                return dict(rejected=[], packs=[pack])
            if operation == "order":
                orders.append(params["order"])
            if operation == "apply":
                return dict(result="ok")

        changes(call, [entry], lambda stage, *_: stages.append(stage))
        self.assertEqual(tuple(stages), STAGES)
        self.assertEqual(orders, [["乙", "甲"], ["甲", "乙"]])
        with self.assertRaisesRegex(ValueError, "更新方式"):
            changes(call, [dict(entry, rule=None)], lambda *_: None)

    def test_costume_number_must_not_change(self):
        known = {}
        pack = dict(id="甲", costumes=[dict(id=12, title="緑牡丹")], items=[dict(id=15, bind=12)])
        verify_costumes(dict(packs=[pack]), "old", known)
        pack["items"][0]["id"] = 16
        with self.assertRaisesRegex(ValueError, "改号"):
            verify_costumes(dict(packs=[pack]), "on", known)

    def test_mismatched_switch(self):
        expected = dict(packs=[dict(id="甲", enabled=True)])
        actual = dict(pending=False, bootError=None, packs=[dict(id="甲", enabled=False)])
        with self.assertRaisesRegex(ValueError, "开关"):
            compare("on", expected, actual)

    def test_deleted_song_must_keep_scores(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        fake = SimpleNamespace(exec_out=lambda _: b"sample")
        session = Session(root, SimpleNamespace(target=fake))
        key = ("原曲", "修订", "规则", 0)
        session.saved[key] = bytes(4592)
        with patch("pjd.score_check.read_db", return_value=[]), self.assertRaisesRegex(ValueError, "历史成绩"):
            session.scores(root, None, "", 40, False)
