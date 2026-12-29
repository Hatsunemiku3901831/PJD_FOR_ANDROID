import hashlib
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from pjd import config, generate, manifest, shaders
from pjd.runtime import DM


class ManifestTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(redirect_stdout(io.StringIO()))
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.profile = self.root / "profiles/v1/sample"
        self.cfg = config.Paths(self.root, self.root, self.root / "游戏 根", self.root / "mods", None, {}, self.profile)
        self.dm = self.root / DM.relative_to(config.ROOT)
        self.output = self.cfg.build / "generated"
        self.write(self.profile / "game.tsv", "modules\tmain sdk\nbuild\tv1\t1.0\tmain=abcd\tsdk=dcba\n")
        self.write(self.profile / "display.tsv", 'name\twidth\theight\taddress\toriginal\treplacement\n'
                   '720p\t1280\t720\t""\t""\t""\nother\t640\t360\t""\t""\t""\n')
        self.write(self.profile / "images.tsv", "name\ttitle\nromfs\tbase\n1\tABC\n")
        self.write(self.profile / "content-lock.json", '{"mounts":{"dlc/ABC/romfs":{}}}')
        self.write(self.profile / "features.json", '{"enabled":["sample"]}')
        self.write(self.root / "features/sample/hooks.py", "current")
        self.write(self.root / "features/unused/hooks.py", "other")
        self.write(self.root / "pjd/generate.py", "v1")
        self.write(self.dm / "tools/patch_nso.py", "v1")
        self.write(self.dm / "android/tools/shader_vk.py", "v1")
        self.write(self.dm / "gfx/tools/dmsh_xlate/Program.cs", "v1")
        self.write(self.dm / "third_party/ryujinx/src/test.cs", "v1")
        self.rom = self.cfg.exefs.parent / "RomFS/shader/a.bnsh"
        self.dlc = self.cfg.game_root / "DLC/ABC/RomFS/release/b.bnsh"
        for path in (self.rom, self.dlc, *(self.cfg.exefs / f for f in ("main", "sdk", "main.npdm", "rtld"))):
            self.write(path, "abc")
        self.build = self.enterContext(patch.object(generate, "_build", side_effect=self.products))

    @staticmethod
    def write(path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def products(self, cfg, stage, sources, display):
        self.write(stage / "shaders.dmsv", "abc")
        for name in ("main", "sdk"):
            for suffix in ("patched.bin", "fixups.tsv", "gates.tsv"):
                self.write(stage / "mods" / f"{name}.{suffix}", "abc")

    def test_exact_inventory_and_reuse(self):
        self.assertEqual(generate.generate(self.cfg), self.output)
        data = manifest.read(self.output)
        sha = hashlib.sha256(b"abc").hexdigest()
        self.assertEqual(data["inputs"], {key: sha for key in ["exefs/main", "exefs/sdk", "exefs/main.npdm",
                         "exefs/rtld", "romfs/shader/a.bnsh", "aoc/1/release/b.bnsh"]})
        self.assertEqual(len(data["files"]), 7)
        self.assertEqual(data["files"]["shaders.dmsv"], {"bytes": 3, "sha256": sha})
        self.assertRegex(data["generator"], r"^[0-9a-f]{64}$")
        self.assertEqual((data["format"], data["display"], data["framerate"]), (1, "720p", "auto"))
        self.assertEqual(data["features"], ["sample"])
        manifest.check(self.cfg, self.output)
        generate.generate(self.cfg)
        self.build.assert_called_once()

    def test_auto_supersedes_fixed_manifest(self):
        generate.generate(self.cfg)
        previous = dict(manifest.read(self.output), framerate=60)
        self.write(self.output / "manifest.json", json.dumps(previous))
        with self.assertRaisesRegex(ValueError, "固定帧率"):
            manifest.check(self.cfg, self.output)
        generate.generate(self.cfg)
        self.assertEqual(self.build.call_count, 2)
        self.assertEqual(manifest.read(self.output)["framerate"], "auto")

    def test_feature_names_and_pre_plugin_manifest(self):
        generate.generate(self.cfg)
        data = manifest.read(self.output)
        data["features"] = ["changed"]
        self.write(self.output / "manifest.json", json.dumps(data))
        with self.assertRaisesRegex(ValueError, "插件"):
            manifest.check(self.cfg, self.output)
        del data["features"]
        self.write(self.output / "manifest.json", json.dumps(data))
        generate.generate(self.cfg)
        self.assertEqual(self.build.call_count, 2)
        self.assertEqual(manifest.read(self.output)["features"], ["sample"])

    def test_content_changes_force_regeneration(self):
        generate.generate(self.cfg)
        for path in (self.root / "features/unused/hooks.py", self.profile / "__pycache__/test.pyc"):
            self.write(path, "ignored")
        generate.generate(self.cfg)
        self.build.assert_called_once()
        for path in (self.cfg.exefs / "main", self.rom, self.dlc, self.root / "pjd/generate.py",
                     self.dm / "tools/patch_nso.py", self.dm / "android/tools/shader_vk.py",
                     self.dm / "gfx/tools/dmsh_xlate/Program.cs", self.dm / "third_party/ryujinx/src/test.cs",
                     self.root / "features/sample/hooks.py", self.root / "features/play-events/native/events.c",
                     self.root / "features/autoplay/native/autoplay.c", self.profile / "hooks-android.tsv",
                     self.profile / "features.json"):
            before = self.build.call_count
            self.write(path, '{"enabled":[]}' if path.name == "features.json" else "abd")
            with self.subTest(file=path), self.assertRaises(ValueError):
                manifest.check(self.cfg, self.output)
            generate.generate(self.cfg)
            self.assertEqual(self.build.call_count, before + 1, path)
        self.build.reset_mock()
        generate.generate(self.cfg, display="other")
        self.build.assert_called_once()
        self.assertEqual(manifest.read(self.output)["display"], "other")
        with self.assertRaisesRegex(ValueError, "missing"):
            generate.generate(self.cfg, display="missing")

    def test_changed_product_and_unsupported_format(self):
        generate.generate(self.cfg)
        path = self.output / "shaders.dmsv"
        for content, reason in [(None, "缺少"), ("ab", "大小"), ("abd", "SHA-256")]:
            if content is None:
                path.unlink()
            else:
                self.write(path, content)
            with self.assertRaisesRegex(ValueError, reason):
                generate.generate(self.cfg)
        self.write(path, "abc")
        self.write(self.output / "mods/main.obs.tsv", "不该进清单")
        with self.assertRaisesRegex(ValueError, "多余"):
            manifest.check(self.cfg, self.output)
        data = manifest.read(self.output)
        self.write(self.output / "manifest.json", json.dumps(dict(data, format=2)))
        with self.assertRaisesRegex(ValueError, "版本"):
            manifest.check(self.cfg, self.output)

    def test_failure_keeps_previous_output(self):
        generate.generate(self.cfg)
        before = (self.output / "manifest.json").read_bytes()
        self.write(self.rom, "changed")
        self.build.side_effect = ValueError("翻译失败")
        with self.assertRaisesRegex(ValueError, "翻译失败"):
            generate.generate(self.cfg)
        with self.assertRaises(FileNotFoundError):
            generate.publish(self.root / "missing", self.output)
        self.assertEqual((self.output / "manifest.json").read_bytes(), before)
        self.assertEqual((self.output / "shaders.dmsv").read_bytes(), b"abc")

    def test_verify_uses_independent_outputs(self):
        generate.generate(self.cfg)
        before = (self.output / "manifest.json").read_bytes()
        self.build.reset_mock()

        def mismatch(cfg, stage, sources, display):
            self.products(cfg, stage, sources, display)
            if self.build.call_count == 2:
                self.write(stage / "shaders.dmsv", "abd")

        self.build.side_effect = mismatch
        with self.assertRaisesRegex(ValueError, "两次"):
            generate.generate(self.cfg, verify=True)
        self.assertEqual(self.build.call_count, 2)
        self.assertEqual((self.output / "manifest.json").read_bytes(), before)

    def test_nondictionary_file_record(self):
        generate.generate(self.cfg)
        data = manifest.read(self.output)
        data["files"]["shaders.dmsv"] = None
        self.write(self.output / "manifest.json", json.dumps(data))
        with self.assertRaisesRegex(ValueError, "shaders.dmsv"):
            manifest.check(self.cfg, self.output)

    def test_split_tables_must_match(self):
        tables = self.root / "tables"
        for name in ("shader_map.tsv", "shader_facts.tsv", "shader_pairs.tsv"):
            self.write(tables / name, "# header\nrow")
            self.write(self.profile / name, "# header\nrow")
        self.write(self.profile / "shader_map.tsv.conflicts.tsv", "# empty\ndm_ctl_sha16\tchosen_pc\tclass\tcandidates\trecords\n")
        self.write(self.profile / "pso_manifest.tsv", "# empty\n")
        self.write(self.profile / "bf_want.tsv", "# empty\n")
        shaders.check_tables(self.profile, tables)
        self.write(tables / "shader_map.tsv", "# header\nother")
        with self.assertRaisesRegex(ValueError, "shader_map.tsv:2"):
            shaders.check_tables(self.profile, tables)
        self.write(tables / "shader_map.tsv", "# header\nrow")
        self.write(self.profile / "bf_want.tsv", "# empty\nunknown")
        with self.assertRaisesRegex(ValueError, "bf_want.tsv:2"):
            shaders.check_tables(self.profile, tables)
