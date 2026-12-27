import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "tools/upstream.py"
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

    def tool(self, *args, fails=False):
        done = subprocess.run([sys.executable, "-B", "tools/upstream.py", *map(str, args)], cwd=self.ours, text=True,
                              encoding="utf-8", stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              env={**os.environ, "PYTHONIOENCODING": "utf-8", "GIT_CONFIG_COUNT": "2",
                                   "GIT_CONFIG_KEY_0": "user.name", "GIT_CONFIG_VALUE_0": "t",
                                   "GIT_CONFIG_KEY_1": "user.email", "GIT_CONFIG_VALUE_1": "t@localhost"})
        self.assertEqual(bool(done.returncode), fails, done.stdout)
        return done.stdout

    def files(self):
        return set(self.git(self.ours, "ls-files").splitlines())

    def write(self, root, files):
        for path, text in files.items():
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / path).write_text(text, newline="\n")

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


class ConflictTest(Repositories):
    def test_check_reports_a_conflict_and_changes_nothing(self):
        self.tool("take", "lib", self.theirs, self.first)
        self.commit(self.ours)
        self.write(self.ours, {"vendor/a.c": "ONE\ntwo\nthree\nfour\nfive\n"})
        before = self.commit(self.ours)
        self.write(self.theirs, {"lib/a.c": "uno\ntwo\nthree\nfour\nfive\n"})
        second = self.commit(self.theirs)
        self.assertIn("vendor/a.c", self.tool("check", "lib", self.theirs, second, fails=True))
        self.assertEqual(self.git(self.ours, "rev-parse", "HEAD"), before)
        self.assertEqual(self.git(self.ours, "status", "--porcelain"), "")


class LimitsTest(Repositories):
    def test_delta_wants_every_change_registered_and_small(self):
        self.tool("take", "lib", self.theirs, self.first)
        self.commit(self.ours)
        self.tool("delta")
        self.write(self.ours, {"vendor/a.c": "one\nour\ntwo\nthree\nfour\nfive\n", "vendor/ext_x.c": "x\n"})
        self.assertIn("not registered in DELTA.tsv: vendor/ext_x.c", self.tool("delta", fails=True))
        self.write(self.ours, {"DELTA.tsv": "path\tkind\nvendor/a.c\tline\nvendor/ext_x.c\tnew\n"})
        self.tool("delta")
        self.write(self.ours, {"vendor/a.c": "one\nour\nour\nour\nfour\nfive\n"})
        said = self.tool("delta", fails=True)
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


if __name__ == "__main__":
    unittest.main()
