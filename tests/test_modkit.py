import tempfile
import unittest
from pathlib import Path

from pjd.modkit import check_report


class SwiftReport(unittest.TestCase):
    tests = ('<testcase classname="PJDModKitTests.MergeTests" name="shortLyricsDoNotDisableHostFeatures()" />'
             '<testcase classname="PJDModKitTests.DigestTests" name="nistSHA256()" />')

    def check(self, cases, expected):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "results.xml"
            path.write_text(f"<testsuites><testsuite>{cases}</testsuite></testsuites>", encoding="utf-8")
            return check_report(path, expected)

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
