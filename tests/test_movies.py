import unittest

from pjd import movies


class MovieGateTests(unittest.TestCase):
    def test_priority_and_shards(self):
        others = [f"A/rom/movie/pv_{i:04}.usm" for i in range(146)]
        chosen = movies.select(list(movies.MUST) + others[::-1])
        self.assertEqual(chosen, sorted([*movies.MUST, *others[:109]]))
        self.assertEqual([len(chosen[i::6]) for i in range(6)], [20] * 6)
        with self.assertRaises(ValueError):
            movies.select([*others, *sorted(movies.MUST)[1:], "A/missing.usm"])
        with self.assertRaises(ValueError):
            movies.select([*others, *movies.MUST, *others[:1]])

    def test_proof(self):
        source = dict(path="a", sourceSHA256="a" * 64, sourceBytes=100, index=1)
        info = dict(codec="vp9", width=320, height=180, frames=4, milliseconds=40001)
        wanted = dict(source, info=info, outputBytes=586, outputSHA256="b" * 64)
        saved = dict(wanted, rssKiB=65536, version="v", fps=0.1)
        self.assertTrue(movies.verified(saved, wanted, "v"))
        self.assertFalse(movies.verified(saved, wanted, "v2"))
        for key in ("sourceSHA256", "sourceBytes", "index", "path", "outputBytes", "outputSHA256", "info"):
            self.assertFalse(movies.verified(dict(saved, **{key: None}), wanted, "v"), key)
        with self.assertRaisesRegex(ValueError, "64 MiB"):
            movies.check_memory(dict(saved, rssKiB=65537))
