"""独立判据也用明写的自制时点和正文检查。"""

import struct
import unittest

from pjd import voice_model


class VoiceModelTests(unittest.TestCase):
    def test_times_and_colours(self):
        data = struct.pack("<16i", 0x14050921, 1, 1201, 25, 24, 0, -1, 24, 3, -2, 1, 1502, 24, -1, -3, 0)
        events = voice_model.events(data)
        self.assertEqual(events, [(1201, 0, -1), (1201, 3, -2), (1502, -1, -3)])
        shown, counts = voice_model.display({0: {"lyric": b"one"}}, [events])
        self.assertEqual(shown, [[(1201, -1, (("lyric", b"one"),)), (1201, -2, None), (1502, -3, None)]])
        self.assertEqual(counts, dict(missing=0, invalid=0, excess=0))

    def test_tail_requires_text_in_every_chart(self):
        lines = voice_model.lyrics({"lyric.001": "甲\t ", "lyric_en.002": "a", "lyric.004": ""})
        charts = [[(1, 1, 1), (2, 2, 1), (3, 3, 1)], [(4, 2, 1), (5, 2, 1), (6, 4, 1)]]
        result, counts = voice_model.display(lines, charts)
        self.assertEqual(result[0][0], (1, 1, (("lyric", "甲".encode()),)))
        self.assertEqual(counts, dict(missing=1, invalid=0, excess=0))

    def test_groups_and_limits(self):
        lines = {i: {"lyric": bytes([i])} for i in range(1, 150)}
        lines[150] = lines[149]
        lines[151] = {**lines[149], "lyric_en": b""}
        lines[152] = {"lyric": b"a" * 256}
        charts = [[(i, i, 1) for i in range(1, 153)] + [(153, 151, 1)], [(1, 151, 1)]]
        result, counts = voice_model.display(lines, charts)
        self.assertEqual(counts, dict(missing=0, invalid=1, excess=1))
        self.assertIsNone(result[0][148][2])
        self.assertIsNone(result[0][149][2])
        self.assertEqual(result[0][150][2], (("lyric", b"\x95"), ("lyric_en", b"")))
        self.assertIsNone(result[0][151][2])
