import io
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from pjd import apk, config
from tests.test_elf import library


# 与 Build Tools 36 的 xmltree 节点层次、类型和值一致，全部自制。
DUMP = """N: android=http://schemas.android.com/apk/res/android (line=2)
  E: manifest (line=2)
    A: package="dev.pjdfa.game" (Raw: "dev.pjdfa.game")
    A: android:compileSdkVersion(0x01010572)=36
      E: uses-sdk
        A: android:minSdkVersion=31
        A: android:targetSdkVersion=36
      E: uses-permission
        A: android:name="android.permission.FOREGROUND_SERVICE"
      E: uses-permission
        A: android:name="android.permission.FOREGROUND_SERVICE_DATA_SYNC"
      E: application
        A: android:debuggable=true
        A: android:appCategory=0
        A: android:enableOnBackInvokedCallback=false
          E: activity
            A: android:name="dev.pjdfa.game.MainActivity"
            A: android:exported=true
          E: service
            A: android:name="dev.pjdfa.game.WorkService"
            A: android:exported=false
            A: android:process=":work"
            A: android:foregroundServiceType=0x00000001
          E: activity
            A: android:name="dev.pjdfa.game.GameActivity"
            A: android:exported=false
            A: android:process=":game"
            A: android:taskAffinity="dev.pjdfa.game.game"
            A: android:launchMode=2
            A: android:screenOrientation=6
              E: meta-data
                A: android:name="android.app.lib_name"
                A: android:value="dmhost"
"""


class ApkTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.local = self.root / "local.properties"

    def test_independent_build_needs_no_game_or_local_file(self):
        with self.assertRaisesRegex(ValueError, "local.properties"):
            config.load(self.root)
        load = config.load
        with patch.object(config, "load", side_effect=lambda **kw: load(self.root, **kw)), patch.object(apk, "build") as build:
            apk.run(None)
        cfg, = build.call_args.args
        self.assertIsNone(cfg.game_root)
        self.assertIsNone(cfg.exefs)
        self.assertIsNone(cfg.mods)
        self.assertEqual(cfg.build, self.root / "private/build")
        self.assertEqual(cfg.executable("gradle"), self.root / "android/gradlew.bat")

    def test_tool_settings_still_checked(self):
        self.local.write_text("pjd.jdk=tools/java\n", "utf-8")
        self.assertEqual(config.load(self.root, require_inputs=False).tools["jdk"], self.root / "tools/java")
        with self.assertRaisesRegex(ValueError, "gameRoot"):
            config.load(self.root)
        for value in ("pjd.main=wrong", "pjd.unknown=value"):
            self.local.write_text(value, "utf-8")
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "pjd[.]"):
                config.load(self.root, require_inputs=False)

    def test_manifest_and_processes(self):
        apk.check_manifest(DUMP)
        for original, replacement in [
            ('package="dev.pjdfa.game"', 'package="dev.pjda.game"'),
            ("minSdkVersion=31", "minSdkVersion=30"),
            ("targetSdkVersion=36", "targetSdkVersion=35"),
            ("appCategory=0", "appCategory=1"),
            ("enableOnBackInvokedCallback=false", "enableOnBackInvokedCallback=true"),
            ('process=":game"', 'process=":other"'),
            ('process=":work"', 'process=":game"'),
            ('foregroundServiceType=0x00000001', 'foregroundServiceType=0x00000002'),
            ('FOREGROUND_SERVICE_DATA_SYNC', 'FOREGROUND_SERVICE_MEDIA_PLAYBACK'),
            ("exported=true", 'exported=true\n            A: android:process=":work"'),
            ('taskAffinity="dev.pjdfa.game.game"', 'taskAffinity="dev.pjdfa.game"'),
            ("launchMode=2", "launchMode=0"),
            ("screenOrientation=6", "screenOrientation=1"),
            ('value="dmhost"', 'value="other"'),
        ]:
            with self.subTest(item=original), self.assertRaises(ValueError):
                apk.check_manifest(DUMP.replace(original, replacement))

    def inspect(self, *extra, kit=True):
        path = self.root / "自制.apk"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("lib/arm64-v8a/libdmhost.so", library())
            r30 = library(release=b"r30", build=b"16248370")
            archive.writestr("lib/arm64-v8a/libpjdfjni.so", r30)
            if kit:
                archive.writestr("lib/arm64-v8a/libPJDKit.so", r30)
            for name, data in extra:
                archive.writestr(name, data)
        with redirect_stdout(io.StringIO()):
            apk.check_contents(path, {})

    def test_requires_kernel_and_checks_its_ndk(self):
        with self.assertRaisesRegex(ValueError, "libPJDKit.so"):
            self.inspect(kit=False)
        with self.assertRaisesRegex(ValueError, "r30"):
            self.inspect(("lib/arm64-v8a/libPJDKit.so", library()), kit=False)

    def test_checks_every_library_inside_apk(self):
        name = "lib/arm64-v8a/libother.so"
        self.inspect((name, library()))
        for data, reason in [(library(release=b"r30"), "r27c"), (library(align=4096), "LOAD"),
                             (library(memsize=0xE00), "GNU_RELRO")]:
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, "libother.so.*" + reason):
                self.inspect((name, data))

    def test_rejects_other_abis_and_game_products(self):
        for name in ("lib/x86_64/libother.so", "assets/generated/manifest.json", "assets/unknown",
                     "other/main.gates.tsv", "raw/shaders.dmsv"):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, name):
                self.inspect((name, b"abc"))
