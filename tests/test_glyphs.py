"""用手写的 BC3 块和非对称小图验证方向，不需要游戏输入或字体。"""

import unittest

from PIL import Image

from pjd import glyphs, glyph_check


class GlyphTest(unittest.TestCase):
    def test_bc3(self):
        # 一个 4×4 块，上方第一行的左角不透明，对应 BC3 自底向上第 13 个索引。其余 alpha 索引全为 1。
        block = bytes.fromhex("ff00499224498224ffffffff00000000")
        self.assertEqual(glyphs.bc3(bytes([255]) + bytes(15), 4), block)
        self.assertEqual(glyph_check.decode(block, 4).tobytes(), bytes([255]) + bytes(15))

    def test_orientation(self):
        pixels = Image.new("L", (40, 40))
        pixels.paste(255, (8, 4, 31, 10))
        pixels.paste(110, (8, 10, 12, 30))
        raw = glyphs.bc3(pixels.tobytes(), 40)
        self.assertEqual(len(raw), 1600)
        glyph_check.verify(raw, pixels)
        with self.assertRaisesRegex(ValueError, "方向"):
            glyph_check.verify(raw, pixels.transpose(Image.Transpose.FLIP_TOP_BOTTOM))
        for box, why in ((None, "空白"), ((4, 0, 10, 22), "碰边")):
            pixels = Image.new("L", (40, 40))
            if box:
                pixels.paste(255, box)
            with self.assertRaisesRegex(ValueError, why):
                glyph_check.verify(glyphs.bc3(pixels.tobytes(), 40), pixels)
