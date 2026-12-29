"""K11 的分片、缓存和两次验收均用自制数据。"""
import unittest

from tools import packs


class PackTests(unittest.TestCase):
    def test_shards(self):
        sizes = {f"样本{i}": 100 - i for i in range(19)}
        sizes.update({"EdenProject_Core": 5000, "X Song Pack": 3000})
        shards = packs.partition(sizes)
        self.assertEqual(len(shards), 8)
        self.assertEqual(shards[:2], [["EdenProject_Core"], ["X Song Pack"]])
        self.assertCountEqual([n for part in shards for n in part], sizes)
        self.assertTrue(all(shards))

    def test_inputs_and_expectations_invalidate_the_cache(self):
        old = packs.cache_key("版本", {"甲": "a", "乙": "b"}, "期望")
        for version, group, expected in [
            ("版本二", {"甲": "a", "乙": "b"}, "期望"),
            ("版本", {"甲": "c", "乙": "b"}, "期望"),
            ("版本", {"乙": "b", "甲": "a"}, "期望"),
            ("版本", {"甲": "a", "乙": "b"}, "期望二"),
        ]:
            self.assertNotEqual(old, packs.cache_key(version, group, expected))

    def test_comparison_catches_changed_content_and_missing_modes(self):
        reference = {"all": "1", "no-core": "2", "swap": "3", "off": "4"}
        packs.identical(reference, dict(reference))
        for other in (dict(reference, swap="9"), {"all": "1"}):
            with self.assertRaisesRegex(ValueError, "两次"):
                packs.identical(reference, other)
