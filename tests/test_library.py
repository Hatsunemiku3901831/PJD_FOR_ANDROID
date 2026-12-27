"""K5 的分片选择、独立报告和逐项核对。"""

import re
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from pjd import library, modkit
from tools import gate


class LibraryGateTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.cfg = SimpleNamespace(root=root, build=root / "private/build", tools={"wsl": root})
        self.runner = "/root/test/PJDModKitTests-test-runner"

    def test_fixed_names_cover_the_new_cases(self):
        self.assertEqual(gate.GATES["library"], [*gate.PYTHON, "-m", "pjd.library"])
        self.assertEqual(set(library.SHARDS), {"intake", "plans", "order", "songs", "apply"})
        registered = modkit.EXTRA | set(modkit.PORTABLE.read_text("utf-8").splitlines())
        selected = set()
        for cases in library.SHARDS.values():
            self.assertTrue(cases)
            self.assertTrue(cases <= registered)
            self.assertFalse(selected & cases)
            selected.update(cases)
        self.assertTrue(set().union(*modkit.LIBRARY.values()) <= selected)
        self.assertIn("AndroidPartTests/r06OtherMergesTablesInRootOrder", library.SHARDS["intake"])
        self.assertIn("DeviceLibraryTests/resourceOrder", library.SHARDS["order"])
        self.assertIn("DeviceLibraryTests/duplicateAcrossPacks", library.SHARDS["songs"])
        self.assertIn("DeviceScenesTests/cancelBetweenAssets", library.SHARDS["apply"])

    def test_all_shards_share_one_build_and_run_in_parallel(self):
        barrier = threading.Barrier(5)

        def run(cfg, runner, name):
            self.assertEqual(runner, self.runner)
            barrier.wait(5)
            return name

        with patch("pjd.library.library_check.fixed_cases") as cases, \
                patch("pjd.library.modkit.swift", side_effect=[None, "/root/test"]) as swift, \
                patch("pjd.library.shard", side_effect=run) as shard, patch("builtins.print"):
            library.run(self.cfg)
        cases.assert_called_once_with()
        self.assertEqual(swift.call_count, 2)
        self.assertIn("--build-tests", swift.call_args_list[0].args)
        self.assertIn("--show-bin-path", swift.call_args_list[1].args)
        self.assertTrue(all(call.kwargs["library"] for call in swift.call_args_list))
        self.assertEqual({call.args[2] for call in shard.call_args_list}, set(library.SHARDS))

    def test_deadline_stops_a_shard_in_linux_or_in_the_host(self):
        failures = [subprocess.CalledProcessError(124, ["timeout"], output=b""),
                    subprocess.TimeoutExpired(["wsl.exe"], 60)]
        for failure in failures:
            with self.subTest(error=type(failure).__name__), patch("pjd.library.subprocess.run", side_effect=failure), \
                    self.assertRaisesRegex(ValueError, "应用.*60 秒"):
                library.shard(self.cfg, self.runner, "apply")

    def test_single_shard_rejects_stale_missing_and_incorrect_reports(self):
        group = "plans"
        expected = sorted(library.SHARDS[group])
        mode = "ok"

        def invoke(command, **options):
            self.assertEqual(options["timeout"], 60)
            self.assertIn(self.runner, command)
            pattern = command[command.index("--filter") + 1]
            for name in expected:
                self.assertRegex(f"PJDModKitTests.{name}()", pattern)
                self.assertIsNone(re.search(pattern, f"PJDModKitTests.{name}Extra()"))
            report = self.cfg.root / command[command.index("--xunit-output") + 1]
            self.assertFalse(report.exists())
            if mode == "missing":
                return
            rows = []
            for name in expected:
                suite, test = name.split("/")
                if mode == "substitute" and name == expected[0]:
                    test = "unrelated"
                outcome = "<skipped/>" if mode == "skip" and name == expected[0] else ""
                rows.append(f'<testcase classname="PJDModKitTests.{suite}" name="{test}()">{outcome}</testcase>')
            report.write_text("<testsuite>" + "".join(rows) + "</testsuite>", "utf-8")

        with patch("pjd.library.subprocess.run", side_effect=invoke):
            library.shard(self.cfg, self.runner, group)
            for mode in ["missing", "substitute", "skip"]:
                with self.subTest(mode=mode), self.assertRaises((OSError, ValueError)):
                    library.shard(self.cfg, self.runner, group)
