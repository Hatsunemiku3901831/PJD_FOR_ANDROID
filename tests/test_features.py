"""只按随仓库登记的位点构造自制 main，不读游戏输入。"""

import csv
import hashlib
import io
import json
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import ANY, patch

from pjd import config, features, generate, manifest, recipe, recipe_build, recipe_check
from tests.test_hooks import BUILD, sample_nso
from tests.test_recipe import compressed


DEVICE = (
    "achievement-display chart-unlock device-names edit-motion-stop high-frame-rate keyboard long-lyrics "
    "module-id motion-step song-id song-limit touch-pad wide-sprites zh-hans"
).split()
DEFAULT = ("achievement-display chart-unlock device-names dlc-patch edit-motion-stop high-frame-rate long-lyrics "
           "motion-step play-events pv-range song-limit stage-rate thumb-sets wide-sprites zh-hans").split()
CUTS = [
    0x886DFC, 0x886E70, 0x1888E0, 0x2010A4, 0x201360, 0x201384, 0x424320, 0x424354, 0x4243F0,
    0x1DD124, 0x614E1C, 0x6150D4, 0x618D6C, 0x618E00, 0x61C3A8, 0x61C41C, 0x61C43C, 0x61C480,
    0x61C508, 0x61D08C, 0x61DCC8, 0x61DDC8,
]
# 设备版按 order 分组，同组仍按登记顺序。这里手列，另用 csv 直接读表对照。
OBSERVE = {
    "song-limit": [
        0xC5DC0, 0xC6308, 0xC66DC, 0xC6DD8, 0xC7040, 0xC729C, 0xC903C, 0xC92E8, 0xCA544, 0xCA7FC,
        0xCAB44, 0xC9AA8, 0xC9ABC, 0xC9870, 0xC9CD0,
    ],
    "long-lyrics": [0x174738, 0x174824, 0x175EB8, 0x17482C, 0x16AD40, 0x1725D8, 0x19B21C],
    "chart-unlock": [0xCA300],
    "device-names": [0x3C3FDC, 0x3BBDA4],
}
PV_CUTS = [0x4C1274, 0x4C1344, 0x5D29CC, 0x5D1BC8, 0x295A74]
THUMB_CUTS = [0x77734, 0x77A24]
PV_EVENTS = [(0x4C1270, 282), (0x4C1340, 538)]
STAGE_EVENTS = [(0x20C884, 784), (0x20C8D4, 1040), (0x20C924, 1296), (0x20C974, 1552)]
THUMB_EVENTS = [(0x77730, 281), (0x6120D0, 537), (0x617E40, 793)]
RESTORE = (0x8822A0, 280)
EVENTS = [(0x1AF6A8, 279), (0x884C90, 535), (0x6D20EC, 791)]


def synthetic_text(rows):
    text = bytearray(0x890000)
    for kind, _, address, a, b, _ in rows:
        at = int(address, 16)
        if kind == "observe":
            struct.pack_into("<I", text, at, int(b, 16))
        if kind == "cut":
            before = bytes.fromhex(a) if a else b"fake" * (len(b) // 8)
            text[at:at + len(before)] = before
            if at == 0x2010A4:
                text[0x2010AC:0x2010B0] = bytes.fromhex(b)[8:12]
                text[0x2010B0:0x2010C4] = bytes.fromhex(b)[16:36]
            if at in PV_CUTS[2:4]:
                text[at:at + 4] = bytes.fromhex(b)[:4]
            if at == PV_CUTS[3]:
                text[at + 8:at + 20] = bytes.fromhex(b)[16:28]
    # 自制的 12 条登记路径，一半向前跳，一半向后跳，B 和 BL 都有。
    target = 0xC8000
    transfers = [(), (0, 19), (), (28,), (26,), (27,), (0, 20), (0, 19), (21,), (20,), (21,)]
    calls = [0xC9AB8]
    for pos, moves in zip(OBSERVE["song-limit"][:11], transfers, strict=True):
        for register in moves:
            pos += 4
            struct.pack_into("<I", text, pos, 0xAA0003E1 | register << 16 if register else 0x2A0103E0)
        calls.append(pos + 4)
    for i, at in enumerate(calls):
        code = 0x94000000 if i % 2 else 0x14000000
        struct.pack_into("<I", text, at, code | ((target - at) // 4 & 0x3FFFFFF))
    return text


class Case(unittest.TestCase):
    def setUp(self):
        base = config.ROOT / "private"
        base.mkdir(exist_ok=True)
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=base)))
        self.profile = self.root / "profiles" / config.PROFILE.parent.name / config.PROFILE.name
        self.profile.mkdir(parents=True)
        self.cfg = config.Paths(self.root, self.root, self.root / "test", None, None, {}, self.profile)
        self.folder = self.root / "features"
        self.log = self.enterContext(redirect_stdout(io.StringIO()))
        self.shim = {k for k in sys.modules if k == "pjdios" or k.startswith("pjdios.")}
        self.path = sys.path[:]
        shutil.copyfile(config.PROFILE / "game.tsv", self.profile / "game.tsv")

    def tearDown(self):
        self.assertEqual(sys.path, self.path)
        self.assertEqual({k for k in sys.modules if k == "pjdios" or k.startswith("pjdios.")}, self.shim)

    def write(self, name, text):
        (self.profile / name).write_text(text, encoding="utf-8")


class Device(Case):
    @classmethod
    def setUpClass(cls):
        with (config.PROFILE / "hooks.tsv").open(encoding="utf-8", newline="") as stream:
            cls.rows = list(csv.reader(stream, delimiter="\t"))
        with (config.PROFILE / "hooks-android.tsv").open(encoding="utf-8", newline="") as stream:
            cls.android = list(csv.reader(stream, delimiter="\t"))
        cls.text = synthetic_text(cls.rows + cls.android)

    def setUp(self):
        super().setUp()
        for name in ("hooks.tsv", "hooks-android.tsv", "features.json"):
            shutil.copyfile(config.PROFILE / name, self.profile / name)
        self.settings = json.loads((self.profile / "features.json").read_text("utf-8"))
        self.cfg = config.Paths(config.ROOT, self.root, None, None, None, {}, self.profile)

    def device(self, fps=120):
        self.settings.update(enabled=DEVICE[::-1], params={"high-frame-rate": {"framerate": fps, "vsync": True}})
        self.write("features.json", json.dumps(self.settings))

    def test_device_14_full_inventory_and_order(self):
        self.device()
        self.assertEqual([int(r[2], 16) for r in self.rows if r[0] == "cut"], CUTS)
        ordered = []
        for name, offsets in OBSERVE.items():
            group = [(int(r[2], 16), int(r[3])) for r in self.rows if r[:2] == ["observe", name]]
            self.assertEqual([pos for pos, _ in group], offsets)
            ordered.extend(group)
        self.assertEqual((len(self.rows), len(ordered)), (52, 25))
        plan = features.arm(self.cfg, self.text)
        self.assertEqual([c[0] for c in plan.cuts], CUTS)
        ordered.insert(len(OBSERVE["song-limit"]), RESTORE)
        self.assertEqual([(r.offset, r.number) for r in plan.observers], ordered)
        self.assertEqual([(r.feature, r.offset) for r in plan.data], [("song-limit", 0x4D0F18CC)])
        self.assertEqual(set(plan.sources), set(CUTS))
        self.assertEqual(plan.sources[0x2010A4], [(8, None), (4, 0x2010AC), (4, None), (20, 0x2010B0), (36, None)])
        for offset, before, after, _ in plan.cuts[3:6]:
            self.assertEqual(bytes.fromhex(before), self.text[offset:offset + len(after) // 2])
        self.assertIn("没开：play-events", self.log.getvalue())

    def test_pv_enumeration_matches_song_pool(self):
        maximum = json.loads((config.PROFILE / "modkit.json").read_bytes())["pools"]["SONG"]["max"]
        plan = features.arm(self.cfg, self.text)
        for offset, _, after, _ in plan.cuts:
            if offset in PV_CUTS[:2]:
                # CMP X21, #imm12, LSL #12
                word = int.from_bytes(bytes.fromhex(after), "little")
                self.assertEqual(word & ~(0xfff << 10), 0xF14002BF)
                self.assertEqual(((word >> 10) & 0xfff) << 12, maximum + 1)

    def test_default_wide_sprites_frame_pair_and_all_score_events(self):
        self.assertEqual(sorted(self.settings["enabled"]), DEFAULT)
        plan = features.arm(self.cfg, self.text)
        self.assertEqual(self.settings["params"]["high-frame-rate"], {"framerate": 120, "vsync": True})
        self.assertEqual([c[0] for c in plan.cuts], CUTS[:2] + [0x1F18B8] + CUTS[2:9] + PV_CUTS + THUMB_CUTS + CUTS[9:])
        self.assertEqual(plan.sources[0x2010A4], [(8, None), (4, 0x2010AC), (4, None), (20, 0x2010B0), (36, None)])
        expected = [(int(r[2], 16), int(r[3])) for name in OBSERVE for r in self.rows if r[:2] == ["observe", name]]
        expected.insert(len(OBSERVE["song-limit"]), RESTORE)
        self.assertEqual((len(plan.cuts), len(plan.observers)), (30, 38))
        self.assertEqual([(r.offset, r.number) for r in plan.observers],
                         expected + EVENTS + PV_EVENTS + STAGE_EVENTS + THUMB_EVENTS)
        self.assertEqual([(r.feature, r.offset) for r in plan.data], [("song-limit", 0x4D0F18CC)])
        self.assertNotIn("没开：song-limit", self.log.getvalue())

    def test_thumb_sets_can_be_omitted_without_changing_the_other_sites(self):
        with_sets = features.arm(self.cfg, self.text)
        self.settings["enabled"].remove("thumb-sets")
        self.write("features.json", json.dumps(self.settings))
        stock = features.arm(self.cfg, self.text)
        self.assertEqual(stock.cuts, [site for site in with_sets.cuts if site[0] not in THUMB_CUTS])
        self.assertEqual(stock.observers, [r for r in with_sets.observers if r.feature != "thumb-sets"])
        self.assertEqual(len(stock.cuts), 23 + len(PV_CUTS))
        self.assertEqual(len(stock.observers), 29 + len(PV_EVENTS) + len(STAGE_EVENTS))

    def test_thumb_sets_requires_request_poll_release_order(self):
        rows = [row.copy() for row in self.android]
        events = [r for r in rows if r[:2] == ["observe", "thumb-sets"]]
        events[1][3], events[2][3] = events[2][3], events[1][3]
        self.write("hooks-android.tsv", "".join("\t".join(r) + "\n" for r in rows))
        with self.assertRaisesRegex(ValueError, "小图门号或次序有误"):
            features.arm(self.cfg, self.text)

    def test_thumb_sets_requires_every_original_word(self):
        for addr in THUMB_CUTS + [p for p, _ in THUMB_EVENTS]:
            text = self.text.copy()
            text[addr] ^= 1
            with self.subTest(addr=addr), self.assertRaisesRegex(
                    ValueError, rf"hooks-android.tsv:\d+ thumb-sets.*{addr:#x}.*原字节"):
                features.arm(self.cfg, text)

    def test_sixty_skips_only_the_two_frame_features(self):
        self.device(60)
        self.settings["enabled"].append("play-events")
        self.write("features.json", json.dumps(self.settings))
        plan = features.arm(self.cfg, self.text)
        self.assertEqual([c[0] for c in plan.cuts], CUTS[:3] + CUTS[9:])
        self.assertEqual(len(plan.observers), 29)
        self.assertEqual([(r.offset, r.number) for r in plan.observers[-3:]], EVENTS)

    def test_registration_path_checks(self):
        self.write("features.json", '{"enabled":["song-limit"]}')
        for addr, value, error in [
            (0xC5DC0, 0, r"0xc5dc0.*200000b9.*00000000"),
            (0xC630C, 0, "寄存器"), (0xC6310, 0, "寄存器"),
            (0xC5DC4, 0, "登记调用"), (0xC9AB8, 0, "登记调用"),
            (0, 0x94032000, "登记调用"), (0, 0x14032000, "登记调用"),
        ]:
            text = self.text.copy()
            struct.pack_into("<I", text, addr, value)
            with self.subTest(addr=addr, value=value), self.assertRaisesRegex(
                    ValueError, rf"hooks.tsv:\d+ song-limit.*{error}"):
                features.arm(self.cfg, text)

    def test_short_high_frame_cut_never_accepts_partial_bytes(self):
        self.device()
        self.settings["enabled"] = ["high-frame-rate", "motion-step"]
        self.write("features.json", json.dumps(self.settings))
        with self.assertRaisesRegex(ValueError, r"hooks.tsv:4 high-frame-rate.*0x2010a4.*原字节"):
            features.arm(self.cfg, self.text[:0x2010B4])

    def test_missing_and_stale_copy_source(self):
        self.device()
        all_copies = self.settings["copies"]
        for copies, msg in [([], "0x2010ac"), (all_copies[:1], "0x2010b4.*0x2010b0"), (all_copies, "0x2010b0")]:
            text = self.text.copy()
            if copies == all_copies:
                text[0x2010B0] ^= 1
            self.write("features.json", json.dumps(dict(self.settings, copies=copies)))
            with self.subTest(msg=msg), self.assertRaisesRegex(ValueError, f"hooks.tsv:4 high-frame-rate.*{msg}"):
                features.arm(self.cfg, text)

    def test_frame_pair_and_params(self):
        self.device()
        self.settings["enabled"].remove("motion-step")
        self.write("features.json", json.dumps(self.settings))
        with self.assertRaisesRegex(ValueError, r"features.json:\d+ high-frame-rate.*motion-step"):
            features.arm(self.cfg, self.text)
        for fps in (True, 90, 120.0):
            self.device(fps)
            with self.subTest(fps=fps), self.assertRaisesRegex(ValueError, r"features.json:\d+ high-frame-rate.*framerate"):
                features.arm(self.cfg, self.text)


class Fixture(Case):
    def setUp(self):
        super().setUp()
        self.enabled = ["demo", "play-events"]
        self.write("features.json", json.dumps({"enabled": self.enabled}))
        self.plugin("demo", gates=[18])
        self.plugin("play-events", gates=[279, 535, 791])
        self.hooks = self.folder / "demo/hooks.py"
        self.hooks.write_text(
            "from pjdios.common import hook_rows, require\n"
            "def cuts(text, ctx):\n"
            "    require(ctx['role'] == 'main' and ctx['device'], 'ctx')\n"
            "    return hook_rows('cut', 'demo')\n"
            "def observers(text, ctx): return hook_rows('observe', 'demo')\n"
            "def content(mod, ctx): raise AssertionError()\n"
            "def host_sources(mod, ctx): raise AssertionError()\n"
            "def check(app, ctx): raise AssertionError()\n", encoding="utf-8")
        self.row = "cut\tdemo\t16\t1f2003d5\t40008052\t测试"
        self.events = ("observe\tplay-events\t12\t279\taa0903e1\t一\n"
                       "observe\tplay-events\t40\t535\td503201f\t二\n"
                       "observe\tplay-events\t44\t791\td503201f\t三\n")
        self.write("hooks.tsv", "# 自制\n" + self.row + "\n")
        self.write("hooks-android.tsv", self.events)
        self.raw = sample_nso()
        self.text = self.raw[256:512]

    def plugin(self, name, **extra):
        path = self.folder / name / "feature.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        doc = dict(id=name, kind="function", requires=[], conflicts=[], gates=[])
        doc.update(extra)
        path.write_text(json.dumps(doc, indent=2), encoding="utf-8")

    def test_bad_table(self):
        for row, error in [
            ("typo\tdemo\t0\t\t\t数据", "种类"),
            ("data\tunknown\t0\t\t\t数据", "unknown"),
            ("cut\tdemo\t0", "六列"),
            ("cut\tdemo\t17\t1f2003d5\t40008052\t位置", "地址"),
            ("cut\tdemo\t16\t1f2003d5\t40008052eeeeeeee\t长", "长度"),
            ("cut\tdemo\t16\tdeadbeef\t40008052\t原字", "0x10.*deadbeef.*1f2003d5"),
            ("cut\tdemo\t16\t\t40008052\t原字缺失", "原字节"),
            ("cut\tdemo\t16\tzzzzzzzz\t40008052\t原字", "十六进制"),
            ("observe\tdemo\t16\t275\td503201f\t门号", "275"),
            ("observe\tdemo\t16\t65554\td503201f\t门号", "65554"),
            ("observe\tdemo\t16\t274\t01020304\t旧值", "0x10.*04030201.*1f2003d5"),
            ("observe\tdemo\t16\t274\td503201f\t", "说明"),
        ]:
            self.write("hooks.tsv", "# 自制\n" + row)
            name = row.split("\t")[1]
            with self.subTest(row=row), self.assertRaisesRegex(ValueError, rf"hooks.tsv:2 {name}.*{error}"):
                features.arm(self.cfg, self.text)

    def test_overlap_and_repeated_number_across_tables(self):
        self.write("hooks.tsv", "# 自制\ncut\tdemo\t36\t1f2003d51f2003d5\t4000805240008052\t交叉")
        with self.assertRaisesRegex(ValueError, r"hooks-android.tsv:2 play-events.*hooks.tsv:2 demo"):
            features.arm(self.cfg, self.text)
        self.plugin("demo", gates=[23])
        self.write("hooks.tsv", "observe\tdemo\t16\t279\td503201f\t同号")
        with self.assertRaisesRegex(ValueError, r"hooks-android.tsv:1 play-events.*279.*hooks.tsv:1 demo"):
            features.arm(self.cfg, self.text)

    def test_dependencies_conflicts_and_unknown_name(self):
        for change, target in [({"requires": ["missing"]}, "missing"), ({"conflicts": ["play-events"]}, "play-events")]:
            self.plugin("demo", **change)
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, rf"feature.json:\d+ demo.*{target}"):
                features.arm(self.cfg, self.text)
        self.write("features.json", '{\n  "enabled":[\n    "mystery"\n  ]\n}')
        with self.assertRaisesRegex(ValueError, r"features.json:3 mystery"):
            features.arm(self.cfg, self.text)

    def test_invalid_declarations_and_copy_locations(self):
        for attrs, msg in [
            (dict(gates=[18, 18]), "18"),
            (dict(gates=[279]), "279"),
            (dict(gates=["18"]), "gates"),
            (dict(order="1"), "order"),
            (dict(requires="demo"), "requires"),
        ]:
            self.plugin("demo", **attrs)
            with self.subTest(change=attrs), self.assertRaisesRegex(
                    ValueError, rf"feature.json:\d+ (demo|play-events).*{msg}"):
                features.arm(self.cfg, self.text)
        self.plugin("demo")
        valid = dict(feature="demo", cut="0x10", start=0, source="0x20", size=4)
        for change in [dict(cut="here"), dict(source=None), dict(start=1), dict(size=8), dict(size="4")]:
            data = dict(enabled=self.enabled, copies=[dict(valid, **change)])
            self.write("features.json", json.dumps(data, indent=2))
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, r"features.json:\d+ demo.*照抄"):
                features.arm(self.cfg, self.text)

    def test_hooks_must_be_known_complete_and_supported(self):
        old = self.hooks.read_text("utf-8")
        for change, msg in [
            (old + "def hidden(x, y): pass\n", r"hooks.py:\d+ demo.*hidden"),
            ("def cuts(x): pass", r"hooks.py:1 demo.*cuts"),
            ("from pjdios.common import missing", r"hooks.py:1 demo.*missing"),
            ("def cuts(text, ctx): return []", r"hooks.tsv:2 demo"),
            ("def cuts(text, ctx): return [(20, '1f2003d5', '00000000', 'new')]", r"hooks.py:1 demo"),
        ]:
            self.hooks.write_text(change, encoding="utf-8")
            with self.subTest(msg=msg), self.assertRaisesRegex(ValueError, msg):
                features.arm(self.cfg, self.text)
        self.hooks.unlink()
        with self.assertRaisesRegex(ValueError, r"hooks.tsv:2 demo"):
            features.arm(self.cfg, self.text)

    def test_generator_includes_unselected_registered_features_and_shim(self):
        self.plugin("unused")
        last = manifest.generator(self.cfg)
        for name in ("features/unused/hooks.py", "pjd/shim/pjdios/common.py", "pjd/features.py",
                     "profiles/" + self.profile.parent.name + "/" + self.profile.name + "/hooks.tsv"):
            path = self.root / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_text("changed", encoding="utf-8")
            current = manifest.generator(self.cfg)
            self.assertNotEqual(last, current, name)
            last = current

    def test_recipe_gate_command_and_limit(self):
        with patch.object(sys, "path", sys.path[:]):
            from tools import gate
        command = [sys.executable, "-B", "-m", "pjd.recipe_build"]
        with patch.object(gate.subprocess, "run", side_effect=subprocess.TimeoutExpired(command, 180)) as run:
            self.assertFalse(gate.passes("recipe", self.root))
        run.assert_called_once_with(command, cwd=config.ROOT, stdout=ANY, stderr=subprocess.STDOUT, timeout=180)
        self.assertEqual((self.root / "recipe.log").read_text("utf-8"), "recipe 超过 180 秒\n")

    def install(self, raw):
        self.cfg.exefs.mkdir(parents=True, exist_ok=True)
        for name in ("main", "main.npdm", "rtld"):
            (self.cfg.exefs / name).write_bytes(raw)
        self.write("content-lock.json", json.dumps(dict(main=hashlib.sha256(raw).hexdigest(), rtld=BUILD)))
        self.write("game.tsv", f"modules\tmain\nbuild\t{self.profile.parent.name}\t1.0.9\tmain={BUILD}\n")
        self.write("patches.py", "CUTS = {}\n")

    def test_display_row_checks_original_and_preserves_native_output(self):
        self.install(self.raw)
        table = "name\twidth\theight\taddress\toriginal\treplacement\n720p\t1280\t720\t\t\t\n"
        self.write("display.tsv", table)
        self.assertIsNone(manifest.display_preset(self.profile, "720p"))
        before = recipe_build.generate(self.cfg, self.root / "first")
        self.write("display.tsv", table + "1080p\t1920\t1080\t0x20\t1f2003d5\tc0018052\n")
        self.assertIsNone(manifest.display_preset(self.profile, "720p"))
        self.assertEqual(before, recipe_build.generate(self.cfg, self.root / "again"))
        row = manifest.display_preset(self.profile, "1080p")
        path = generate._display_patch(self.cfg, self.root, row)
        result = recipe_build.generate(self.cfg, self.root / "other", extra_patches=[path])
        self.assertEqual(recipe.apply(*result["main"])[0][32:36].hex(), "c0018052")
        wrong = generate._display_patch(self.cfg, self.root, (row[0], "deadbeef", *row[2:]))
        with self.assertRaisesRegex(ValueError, "改写失败"):
            recipe_build.generate(self.cfg, self.root / "bad", extra_patches=[wrong])

    def test_profile_and_display_collisions_report_both_sides(self):
        self.install(self.raw)
        for name in ("patches.py", "display.py"):
            self.write("patches.py", "CUTS = {}\n")
            self.write(name, f"CUTS = {{'{BUILD}': [(16, '1f2003d5', '00000000', 'other')]}}\n")
            extra = [] if name == "patches.py" else [self.profile / name]
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, rf"hooks.tsv:2 demo.*{name}.*other"):
                recipe_build.generate(self.cfg, self.root / "work", extra_patches=extra)
        for name in ("patches.py", "display.py"):
            self.write(name, f"CUTS = {{'{BUILD}': [(32, '1f2003d5', '00000000', 'pair')]}}\n")
        with self.assertRaisesRegex(ValueError, "display.py.*pair.*patches.py.*pair"):
            recipe_build.generate(self.cfg, self.root / "work", extra_patches=[self.profile / "display.py"])

    def test_verified_compressed_main_to_recipe(self):
        self.install(compressed(self.raw))
        self.write("hooks.tsv", self.row + "\nobserve\tdemo\t20\t3858\td503201f\t扩展")
        result = recipe_build.generate(self.cfg, self.root / "work")
        raw, data = result["main"]
        patched, _, gates = recipe.apply(raw, data)
        self.assertEqual(patched[16:20].hex(), "40008052")
        self.assertEqual([int(line.split(b"\t")[2]) for line in gates.splitlines() if b"\thook\t" in line],
                         [3858, 279, 535, 791])
        self.assertEqual(recipe_check.audit(result), [])
        self.write("hooks-android.tsv", self.events.splitlines()[0])
        with self.assertRaisesRegex(ValueError, r"hooks-android.tsv:\d+ play-events.*535"):
            recipe_build.generate(self.cfg, self.root / "work")
        self.write("hooks-android.tsv", "")
        self.write("hooks.tsv", self.row + "\n" + self.events)
        with self.assertRaisesRegex(ValueError, r"hooks.tsv:2 play-events.*hooks-android.tsv"):
            recipe_build.generate(self.cfg, self.root / "work")

    def test_three_words_need_explicit_verified_source(self):
        new = "400080526000805280008052"
        self.raw[336:348] = bytes.fromhex(new)
        self.install(self.raw)
        self.write("hooks.tsv", "cut\tdemo\t16\t" + "1f2003d5" * 3 + "\t" + new + "\t搬移")
        with self.assertRaisesRegex(ValueError, "hooks.tsv:1 demo.*0x10.*0x50"):
            recipe_build.generate(self.cfg, self.root / "work")
        self.write("features.json", json.dumps(dict(enabled=self.enabled, copies=[
            dict(feature="demo", cut="0x10", start=0, source="0x50", size=12)])))
        result = recipe_build.generate(self.cfg, self.root / "work")
        raw, data = result["main"]
        self.assertIn((recipe.COPY, 12, 80, 0), recipe.parse(data)[0][2])
        self.assertEqual(recipe.apply(raw, data)[0][16:28].hex(), new)
        self.assertEqual(recipe_check.audit(result), [])
