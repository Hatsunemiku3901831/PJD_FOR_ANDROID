import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import upstream

TOOL = upstream.ROOT / "tools/upstream.py"
WHO = ["-c", "user.name=t", "-c", "user.email=t@localhost", "-c", "core.autocrlf=false"]


class Repositories(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.theirs, self.ours = Path(folder.name, "theirs"), Path(folder.name, "ours")
        self.write(self.theirs, {"lib/a.c": "one\ntwo\nthree\nfour\nfive\n", "lib/drop.txt": "x\n", "top.md": "top\n"})
        self.first = self.commit(self.theirs)
        (self.ours / "tools").mkdir(parents=True)
        shutil.copy(TOOL, self.ours / "tools/upstream.py")
        table = {"lib": {"url": "https://example.invalid/lib", "license": "MIT", "first": self.first,
                         "map": [["lib/", "vendor/"]], "drop": ["lib/drop*"],
                         "limits": {"files": 1, "added": 2, "removed": 0, "new": "ext_*"}}}
        self.write(self.ours, {"upstream.json": json.dumps(table), "DELTA.tsv": "path\tkind\n", "own.txt": "own\n", ".gitattributes": "* -text\n"})
        self.commit(self.ours)

    def tool(self, *args, code=0):
        done = subprocess.run([sys.executable, "-B", "tools/upstream.py", *map(str, args)], cwd=self.ours, text=True,
                              encoding="utf-8", stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              env={**os.environ, "PYTHONIOENCODING": "utf-8", "GIT_CONFIG_COUNT": "2",
                                   "GIT_CONFIG_KEY_0": "user.name", "GIT_CONFIG_VALUE_0": "t",
                                   "GIT_CONFIG_KEY_1": "user.email", "GIT_CONFIG_VALUE_1": "t@localhost"})
        self.assertEqual(done.returncode, code, done.stdout)
        return done.stdout

    def files(self):
        return set(self.git(self.ours, "ls-files").splitlines())

    def write(self, root, files):
        for path, text in files.items():
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / path).write_text(text, "utf-8", newline="\n")

    def commit(self, root):
        if not (root / ".git").exists():
            self.git(root, "init", "-q")
        self.git(root, "add", "-A")
        self.git(root, "commit", "-q", "-m", "step")
        return self.git(root, "rev-parse", "HEAD")

    def git(self, root, *args):
        return subprocess.run(["git", *WHO, *args], cwd=root, check=True, stdout=subprocess.PIPE, text=True).stdout.strip()


class TakeTest(Repositories):
    def test_takes_mapped_files_and_merges_the_next_version(self):
        self.tool("take", "lib", self.theirs, self.first)
        self.assertEqual(self.files(), {".gitattributes", "DELTA.tsv", "own.txt", "tools/upstream.py", "upstream.json", "vendor/a.c"})
        self.commit(self.ours)
        self.write(self.ours, {"vendor/a.c": "zero\none\ntwo\nthree\nfour\nfive\n"})
        self.commit(self.ours)
        self.write(self.theirs, {"lib/a.c": "one\ntwo\nthree\nfour\nfive\nsix\n", "lib/b.c": "new\n"})
        second = self.commit(self.theirs)
        self.tool("check", "lib", self.theirs, second)
        self.tool("take", "lib", self.theirs, second)
        self.commit(self.ours)
        self.assertEqual((self.ours / "vendor/a.c").read_text(), "zero\none\ntwo\nthree\nfour\nfive\nsix\n")
        self.assertTrue((self.ours / "vendor/b.c").is_file())
        self.tool("thin", "lib", self.theirs)


class HistoryTest(Repositories):
    def setUp(self):
        super().setUp()
        self.write(self.theirs, {"lib/main.c": "main\n"})
        self.base = self.commit(self.theirs)
        self.tool("take", "lib", self.theirs, self.base)
        self.head = self.commit(self.ours)

    def fork(self):
        self.git(self.theirs, "checkout", "-q", "--detach", self.first)
        self.write(self.theirs, {"lib/pr.c": "topic\n"})
        return self.commit(self.theirs)

    def test_descendant_keeps_the_baseline(self):
        self.write(self.theirs, {"lib/next.c": "next\n"})
        new = self.commit(self.theirs)
        self.tool("check", "lib", self.theirs, new)
        self.tool("take", "lib", self.theirs, new)
        self.assertTrue({"vendor/main.c", "vendor/next.c"} <= self.files())

    def test_fork_cannot_remove_the_baseline(self):
        fork = self.fork()
        for command in ("check", "take"):
            with self.subTest(command=command):
                message = self.tool(command, "lib", self.theirs, fork, code=1)
                self.assertIn(f"基线 {self.base[:12]} 独有 1", message)
                self.assertIn(f"候选 {fork[:12]} 独有 1", message)
                self.assertIn("第一父", message)
                self.assertEqual(self.git(self.ours, "rev-parse", "HEAD"), self.head)
                self.assertEqual(self.git(self.ours, "status", "--porcelain"), "")
                self.assertFalse((self.ours / ".git/MERGE_HEAD").exists())

    def test_two_parent_commit_keeps_both_sides(self):
        fork = self.fork()
        self.git(self.theirs, "checkout", "-q", "--detach", self.base)
        self.git(self.theirs, "merge", "-q", "--no-ff", "-m", "trial", fork)
        trial = self.git(self.theirs, "rev-parse", "HEAD")
        self.tool("check", "lib", self.theirs, trial)
        self.tool("take", "lib", self.theirs, trial)
        self.assertTrue({"vendor/main.c", "vendor/pr.c"} <= self.files())

    def test_missing_old_commit_is_not_a_fork(self):
        other = self.theirs.with_name("other")
        self.write(other, {"lib/a.c": "elsewhere\n"})
        new = self.commit(other)
        message = self.tool("check", "lib", other, new, code=1)
        self.assertIn("副本缺少旧提交", message)
        self.assertIn(self.base, message)
        self.assertIn("fatal:", message)
        self.assertNotIn("独有", message)

    def test_broken_clone_keeps_the_git_error(self):
        broken = self.theirs.with_name("broken")
        self.write(broken, {".git": "broken\n"})
        for command in ("check", "take"):
            with self.subTest(command=command):
                message = self.tool(command, "lib", broken, self.base, code=1)
                self.assertIn("fatal:", message)
                self.assertNotIn("独有", message)
                self.assertNotIn("副本缺少旧提交", message)


class ConflictTest(Repositories):
    def test_check_needs_an_explicit_commit(self):
        message = self.tool("check", "lib", self.theirs, code=1)
        self.assertIn("check <name> <local clone> <commit>", message)
        self.assertEqual(self.git(self.ours, "status", "--porcelain"), "")

    def test_check_reports_a_conflict_and_changes_nothing(self):
        self.tool("take", "lib", self.theirs, self.first)
        self.commit(self.ours)
        self.write(self.ours, {"vendor/a.c": "ONE\ntwo\nthree\nfour\nfive\n"})
        before = self.commit(self.ours)
        self.write(self.theirs, {"lib/a.c": "uno\ntwo\nthree\nfour\nfive\n"})
        second = self.commit(self.theirs)
        self.assertIn("vendor/a.c", self.tool("check", "lib", self.theirs, second, code=1))
        self.assertEqual(self.git(self.ours, "rev-parse", "HEAD"), before)
        self.assertEqual(self.git(self.ours, "status", "--porcelain"), "")

    def test_check_names_missing_switches_and_messages_before_take(self):
        table = json.loads((self.ours / "upstream.json").read_text("utf-8"))["lib"]
        table["map"] = [["lib/", "native/runtime/nxnative/dm/"]]
        self.write(self.ours, {
            "upstream.json": json.dumps({"nx2android": table}),
            "android/app/src/main/java/Sample.kt": 'put("DM_APP", "1")\nmapOf("DM_SAVE" to "x")',
            "android/app/src/debug/java/Probe.kt": 'putString("DM_DEBUG", "x")',
            "profiles/v1/sample/android.tsv": "# env\tDM_SKIP=1\nenv\tDM_OK=1 DM_GAME=2\n",
            "native/ext/input_log.h": 'LOG("[input] sample ns=%llu")',
            "pjd/play_device.py": "# 演奏脚本\n",
            "native/session/session.c": "",
            "features/play-events/native/events.c": "",
        })
        before = self.commit(self.ours)
        files = {"lib/" + path: "\n".join(messages) for path, messages in upstream.RUNTIME_LOGS.items()}
        files["lib/settings.tsv"] = "DM_OK\tint\t0\nDM_APP_EXTRA\tstr\tDM_APP\n# DM_DEBUG\tbool\n"
        files["lib/android/gfx_vk_present.c"] = 'VKLOG("replay up to present %llu: omitted");'
        files["lib/android/gfx_vk_tex.c"] = ""
        files["lib/host/hle_fpslock.c"] = ""
        files["lib/gfx/nvn/hle_nvn.c"] = ""
        files["lib/host/hle_audio.c"] = ""
        self.write(self.theirs, files)
        errors = self.tool("check", "nx2android", self.theirs, self.commit(self.theirs), code=2)
        for item in ("DM_APP", "DM_SAVE", "DM_DEBUG", "DM_GAME", "gfx_vk_present.c", "presents shown",
                     "no program", "images: %llu live", "DM_CTL: peek", "not readable",
                     "[longframe]", "whole frame", "graphics suspended", "graphics resumed", "audio %s",
                     "suspended (background", "resumed (foreground", "input_log.h", "buttons=0x%x",
                     "[play] session", "[play] select", "[play] result"):
            self.assertIn(item, errors)
        self.assertNotIn("DM_OK", errors)
        self.assertNotIn("DM_SKIP", errors)
        self.assertEqual(self.git(self.ours, "rev-parse", "HEAD"), before)
        self.assertEqual(self.git(self.ours, "status", "--porcelain"), "")


class LimitsTest(Repositories):
    def test_delta_wants_every_change_registered_and_small(self):
        self.tool("take", "lib", self.theirs, self.first)
        self.commit(self.ours)
        self.tool("delta")
        self.write(self.ours, {"vendor/a.c": "one\nour\ntwo\nthree\nfour\nfive\n", "vendor/ext_x.c": "x\n"})
        self.assertIn("not registered in DELTA.tsv: vendor/ext_x.c", self.tool("delta", code=1))
        self.write(self.ours, {"DELTA.tsv": "path\tkind\nvendor/a.c\tline\nvendor/ext_x.c\tnew\n"})
        self.tool("delta")
        self.write(self.ours, {"vendor/a.c": "one\nour\nour\nour\nfour\nfive\n"})
        said = self.tool("delta", code=1)
        self.assertIn("added 3 is over the limit of 2", said)
        self.assertIn("removed 2 is over the limit of 0", said)


class FreshCloneTest(Repositories):
    def test_a_fresh_clone_can_check_the_delta(self):
        self.tool("take", "lib", self.theirs, self.first)
        self.commit(self.ours)
        clone = self.ours.with_name("clone")
        self.git(self.ours, "clone", "-q", str(self.ours), str(clone))
        self.ours = clone
        self.tool("delta")


class RuntimeTest(unittest.TestCase):
    def test_runtime_keeps_the_switches_and_messages(self):
        errors = list(upstream.runtime_issues(lambda path: (upstream.ROOT / path).read_text("utf-8")))
        self.assertFalse(errors, "\n".join(errors))

    def test_upstream_can_use_encoders_without_loading_an_image(self):
        # 上游直接用 read_text() 读源码。Windows 的默认代码页可能是 GBK。
        subprocess.run([sys.executable, "-B", "-m", "unittest", "test_x18_window_exits",
                        "test_x18_thread_pointer", "test_x18_tail_calls"],
                       cwd=upstream.ROOT / "native/runtime/tests", env={**os.environ, "PYTHONUTF8": "1"}, check=True)


if __name__ == "__main__":
    unittest.main()
