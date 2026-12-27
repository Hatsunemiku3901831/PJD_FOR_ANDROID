import tempfile
import unittest
from pathlib import Path

from pjd.modkit import EXTRA, PORTABLE, REPO_TEST, check_portable, check_report


class SwiftReport(unittest.TestCase):
    tests = ('<testcase classname="PJDModKitTests.MergeTests" name="shortLyricsDoNotDisableHostFeatures()" />'
             '<testcase classname="PJDModKitTests.DigestTests" name="nistSHA256()" />')

    def check(self, cases, expected):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "results.xml"
            path.write_text(f"<testsuites><testsuite>{cases}</testsuite></testsuites>", encoding="utf-8")
            return check_report(path, expected)

    def test_new_case_does_not_cover_missing_upstream_case(self):
        names = set(PORTABLE.read_text("utf-8").splitlines()) | EXTRA
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "results.xml"

            def write(cases):
                rows = (f'<testcase classname="PJDModKitTests.{suite}" name="{case}()" />'
                        for suite, case in (name.split("/") for name in cases))
                path.write_text("<testsuite>" + "".join(rows) + "</testsuite>", encoding="utf-8")

            write(names)
            check_portable(path, android=False)
            write(names - {REPO_TEST})
            check_portable(path, android=True)
            write(names - {"DeviceLibraryTests/mixedArchive"} | {"AndroidTests/another"})
            with self.assertRaisesRegex(ValueError, "mixedArchive"):
                check_portable(path, android=False)

    def test_requires_repo_and_digest_cases(self):
        self.assertEqual(self.check(self.tests, 2), 2)
        for name in ("nistSHA256", "shortLyricsDoNotDisableHostFeatures"):
            with self.assertRaisesRegex(ValueError, name):
                self.check(self.tests.replace(name, "different"), 2)

    def test_no_counting_missing_duplicate_or_failed_cases(self):
        for cases in (self.tests, self.tests * 2, self.tests + '<testcase classname="T" name="x"><failure/></testcase>'):
            with self.assertRaises(ValueError):
                self.check(cases, 3)

    def test_only_the_python_probe_may_be_disabled(self):
        skipped = '<testcase classname="PJDModKitTests.PresetTests" name="offsetMeasurements()"><skipped/></testcase>'
        self.assertEqual(self.check(self.tests + skipped, 2), 2)
        with self.assertRaisesRegex(ValueError, "another"):
            self.check(self.tests + skipped.replace("offsetMeasurements", "another"), 2)
