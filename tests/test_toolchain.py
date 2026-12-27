import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from pjd import config, toolchain
from tools import doctor


class ToolchainTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "开发 副本"
        self.root.mkdir()
        self.local = self.root / "local.properties"
        self.local.write_text("# pjd.jdk=x\npjd.gameRoot = 游戏\npjd.mods=包=a\n", "utf-8-sig")
        (self.root / "requirements.txt").write_text("lz4==4.4.5\n")
        for name, tool in toolchain.TOOLS.items():
            if tool.group == "swift":
                continue
            home = self.root / name
            for file in tool.files:
                path = home / file
                path.parent.mkdir(parents=True, exist_ok=True)
                path.touch()
            if name in ("ndkRuntime", "platform", "buildTools"):
                key = "AndroidVersion.ApiLevel" if name == "platform" else "Pkg.Revision"
                (home / "source.properties").write_text(f"{key} = {tool.version}\n")
            if name == "gradle":
                (home / "gradle/wrapper/gradle-wrapper.properties").write_text(
                    "distributionUrl=https\\://services.gradle.org/distributions/gradle-8.11.1-bin.zip\n"
                    "distributionSha256Sum=f397b287023acdba1e9f6fc5ea72d22dd63669d59ed4a289a29b1a76eee151c6\n")
            self.add_setting(f"pjd.{name} = {name}")

    def add_setting(self, line):
        with self.local.open("a", encoding="utf-8") as out:
            print(line, file=out)

    @staticmethod
    def fake_process(command, **kwargs):
        from subprocess import CompletedProcess
        output = {"dotnet.exe": b"9.0.1 [sdk]\n10.0.405 [sdk]\n",
                  "javac.exe": b"javac 21.0.1\n", "adb.exe": b"Version 37.0.4-14330000\r\n",
                  toolchain.TOOLS["python"].files[0]: b"Python 3.12.10\n"}
        return CompletedProcess(command, 0, output[Path(command[0]).name], b"")

    def run_doctor(self, code=1, package="4.4.5"):
        out = io.StringIO()
        with redirect_stdout(out), patch("pjd.toolchain.subprocess.run", side_effect=self.fake_process), \
                patch("pjd.toolchain.metadata.version", return_value=package):
            self.assertEqual(doctor.main(self.root), code, out.getvalue())
        return out.getvalue()

    def test_ready_with_chinese_and_spaces(self):
        text = self.run_doctor(0)
        for name in ("python", "adb", "jdk", "gradle", "dotnet", "platform", "ndkRuntime", "buildTools", "lz4"):
            self.assertIn("有 " + name, text)
        self.assertIn("开发 副本", text)
        self.assertIn("S1 以后才有", text)

    def test_missing_and_wrong_version(self):
        (self.root / "jdk/bin/javac.exe").unlink()
        (self.root / "ndkRuntime/source.properties").write_text("Pkg.Revision=30.0.1234567")
        text = self.run_doctor()
        for item in ("jdk", "21", str(self.root / "jdk/bin/javac.exe"),
                     "ndkRuntime", "27.2.12479018", "30.0.1234567"):
            self.assertIn(item, text)

    def test_dotnet_requires_sdk_10_0(self):
        with patch("pjd.toolchain.subprocess.run") as run:
            run.return_value.returncode = 0
            run.return_value.stderr = b""
            run.return_value.stdout = b"9.0.1 [sdk]\n110.0.0 [sdk]\n10.1.0 [sdk]\n"
            self.assertFalse(toolchain.check("dotnet", self.root / "dotnet")[0])

    def test_gradle_checksum_and_package_version(self):
        path = self.root / "gradle/gradle/wrapper/gradle-wrapper.properties"
        path.write_text(path.read_text().replace("f397b", "00000"))
        text = self.run_doctor(package="4.4.4")
        for item in ("gradle", "SHA-256", "4.4.4", "4.4.5"):
            self.assertIn(item, text)

    def test_local_and_workspace(self):
        here = config.load(self.root)
        self.assertEqual(here.mods, self.root / "包=a")
        self.assertEqual(here.game_root, self.root / "游戏")
        self.assertIsNone(here.old_images)
        self.assertEqual(here.images, self.root / "private/build/images")
        self.assertEqual(here.tools["jdk"], self.root / "jdk")
        main = self.root.parent / "主目录"
        main.mkdir()
        (main / "upstream.json").touch()
        (main / "Harness.md").touch()
        self.add_setting("pjd.main=../主目录")
        copy = config.load(self.root)
        self.assertEqual(copy.images, main / "private/build/images")
        self.assertEqual(copy.inputs, main / "private/inputs")
        self.assertEqual(copy.reference, main / "private/reference")
        self.assertEqual(copy.build, self.root / "private/build")
        self.assertEqual(copy.logs, self.root / "private/logs")
        self.run_doctor(0)

    def test_missing_config_still_checks_tools(self):
        self.local.unlink()
        with patch("pjd.toolchain.check", return_value=(True, "有 工具")):
            text = self.run_doctor()
        self.assertIn("local.properties", text)
        self.assertIn("SETUP", text)
        self.assertIn("有 工具", text)

    def test_unknown_key_never_prints_secrets(self):
        self.add_setting("pjd.releaseStorePassword=top-secret")
        self.add_setting("pjd.releaseKeyPassword=other-secret")
        self.run_doctor(0)
        self.add_setting("pjd.typo=wrong-secret")
        text = self.run_doctor()
        self.assertIn(f"local.properties:{len(self.local.read_text('utf-8-sig').splitlines())}", text)
        self.assertNotIn("secret", text)

    def test_invalid_main_does_not_fall_back(self):
        self.add_setting("pjd.main=不是主目录")
        self.assertIn(str(self.root / "不是主目录"), self.run_doctor())
        with self.assertRaises(ValueError):
            config.load(self.root)
