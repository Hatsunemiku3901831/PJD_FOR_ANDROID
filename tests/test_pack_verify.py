"""代表包核对器的替身。仅使用自制歌名与文件摘要。"""

import unittest

from tools.pack_verify import verify


class PackVerifyTest(unittest.TestCase):
    def setUp(self):
        self.id = "demo-700"
        self.key = self.id + "/pv-700"
        self.song = dict(id=self.id, key=self.key, slot=None, lock=None, revision="a" * 64,
                         charts={"extreme.1": "b" * 64}, discarded={}, reason=None,
                         background="movie", with_core="movie")
        self.expected = {"自制": dict(id="demo", kind="歌曲", bytes=3, total=1, accepted=1,
                                  costumes=0, hair=0, items=0, resources=0, songs={700: self.song})}
        self.row = dict(id=self.id, original=700, slot=983, status="ok", revision="a" * 64,
                        charts={"a.dsc": dict(difficulty="extreme", edition=1, revision="b" * 64)},
                        pv={"charts": []})
        self.pack = dict(id="demo", enabled=True, songs=[self.row], costumes=[], items=[], resources=[], notes=[])
        self.listing = dict(packs=[self.pack], pv={self.id: {"shown": "movie"}}, pending=False,
                            shortage=0, deferred=[], bootError=None)
        self.roster = f"983\t{self.key}\t{'a' * 64}\t2\n".encode()

    def result(self):
        return verify(self.expected, self.listing, self.roster, "single")

    def test_original_tutorial_number_is_fine_only_after_renumbering(self):
        result = self.result()
        self.assertEqual((result["songs"], result["fixed"], result["ordinary"]), (1, 0, 1))
        self.row["slot"] = 700
        self.roster = self.roster.replace(b"983", b"700")
        with self.assertRaisesRegex(ValueError, "700"):
            self.result()

    def test_roster_must_match_edition_score_key_revision_and_final_line_feed(self):
        valid = self.roster
        for value in (valid[:-1], valid * 2, valid.replace(b"demo", b"new"),
                      valid.replace(b"2\n", b"1\n"), valid.replace(b"aa", b"ab")):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "roster.tsv"):
                self.roster = value
                self.result()

    def test_refuses_missing_or_overridden_song_in_a_single_pack(self):
        self.row.update(status="covered", slot=None, winner="other")
        with self.assertRaisesRegex(ValueError, "700"):
            self.result()
        self.pack["songs"] = []
        with self.assertRaisesRegex(ValueError, "700"):
            self.result()

    def test_background_compares_final_shown_mode_and_actual_chart_revision(self):
        self.listing["pv"][self.id]["shown"] = "cover"
        with self.assertRaisesRegex(ValueError, "背景"):
            self.result()
        self.listing["pv"][self.id]["shown"] = "movie"
        self.row["charts"]["a.dsc"]["revision"] = "c" * 64
        with self.assertRaisesRegex(ValueError, "原谱"):
            self.result()

    def test_no_unexplained_rejection(self):
        self.song.update(reason="S08", charts={}, revision=None)
        self.expected["自制"]["accepted"] = 0
        self.row.pop("revision")
        self.row.update(status="rejected", reason="其他原因", slot=None)
        self.listing["pv"] = {}
        self.roster = b""
        with self.assertRaisesRegex(ValueError, "700"):
            self.result()

    def test_slot_is_reserved_even_when_fixed_pack_is_absent(self):
        self.row["slot"] = 837
        self.roster = self.roster.replace(b"983", b"837")
        with self.assertRaisesRegex(ValueError, "837"):
            self.result()
        self.song.update(slot=837, lock="c" * 64)
        self.pack["notes"].append(f"{self.id} 内容与固定表的 lock 不同，沿用固定曲号和成绩身份")
        result = self.result()
        self.assertEqual((result["fixed"], result["ordinary"], result["lock_notes"]), (1, 0, 1))
        self.row["slot"] = 983
        with self.assertRaisesRegex(ValueError, "固定号"):
            self.result()

    def test_discarded_chart_requires_the_right_difficulty_and_reason(self):
        self.song["discarded"] = {"normal.0": "T06"}
        for note in ("困难第 1 槽：时间有负数", "普通第 1 槽：其他原因"):
            self.row["pv"]["charts"] = [note]
            with self.assertRaisesRegex(ValueError, "普通第 1 槽"):
                self.result()
        self.row["pv"]["charts"] = ["普通第 1 槽：时间有负数"]
        self.result()

    def test_rejected_audio_keeps_source_charts_but_has_no_score(self):
        self.song.update(reason="S16", revision=None)
        self.expected["自制"]["accepted"] = 0
        self.row.pop("revision")
        self.row.update(status="rejected", reason="主音轨损坏", slot=None)
        self.listing["pv"] = {}
        self.roster = b""
        self.assertEqual(self.result()["songs"], 0)
        self.row["charts"] = {}
        with self.assertRaisesRegex(ValueError, "原谱"):
            self.result()

    def test_resources_and_pending_application(self):
        self.expected["自制"].update(hair=1, resources=1)
        self.pack.update(items=[dict(status="ok", parts="KAMI")], resources=[dict(status="ok")])
        self.result()
        self.listing["pending"] = True
        with self.assertRaisesRegex(ValueError, "待应用"):
            self.result()
        self.listing["pending"] = False
        self.pack["resources"][0]["status"] = "covered"
        with self.assertRaisesRegex(ValueError, "未全部生效"):
            self.result()
        self.pack["items"][0]["parts"] = "ATAMA"
        with self.assertRaisesRegex(ValueError, "发型"):
            self.result()

    def test_off_keeps_swapped_order_and_clears_active_numbers(self):
        names = ["EdenXPack", "EdenProject_Core", "X Song Pack", *(f"自制{i}" for i in range(18))]
        expected = {name: dict(self.expected["自制"], id=f"demo{i}", total=0, accepted=0, songs={})
                    for i, name in enumerate(names)}
        expected[names[1]].update(kind="素材库", total=254)
        packs = [dict(self.pack, id=spec["id"], enabled=False, songs=[]) for spec in expected.values()]
        packs[1].update(kind="素材库", notes=["Core 里有 9 首自带谱面的歌，没有列出", "已恢复原版另唱列表"])
        listing = dict(self.listing, packs=packs, pv={})
        with self.assertRaisesRegex(ValueError, "顺序"):
            verify(expected, listing, b"", "off")
        packs[0], packs[2] = packs[2], packs[0]
        self.assertEqual(verify(expected, listing, b"", "off")["songs"], 0)
        with self.assertRaisesRegex(ValueError, "roster.tsv"):
            verify(expected, listing, self.roster, "off")
        packs[0]["enabled"] = True
        with self.assertRaisesRegex(ValueError, "启用"):
            verify(expected, listing, b"", "off")
