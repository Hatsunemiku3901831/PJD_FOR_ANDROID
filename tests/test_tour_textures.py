"""自制调试库布局和三项纹理统计。没有设备进程。"""

import unittest

from pjd import tour_textures as tex


# 三个自制计数器和一个虚构的 APK 映射。
SYMBOLS = ("0000000000009090 0000000000000008 b g_img_n\n"
           "0000000000009098 0000000000000008 b g_img_bytes\n"
           "00000000000090a0 0000000000000008 B g_tex_frame\n")
APK = "/demo/base.apk"
MAPS = ("10000-11000 r--p 00004000 01:01 3 /demo/base.apk\n"
        "15000-17000 r-xp 00006000 01:01 3 /demo/base.apk\n"
        "80000-90000 r-xp 00004000 01:01 3 /other/base.apk\n")
# LOAD 的字段为类型、权限、文件偏移、虚拟地址、物理地址、文件长度、内存长度、对齐。
LOADS = [(1, 4, 0, 0, 0, 4096, 4096, 4096),
         (1, 5, 0x2120, 0x5120, 0, 0x1200, 0x1200, 4096),
         (1, 6, 0x4000, 0x9000, 0, 0x20, 0x200, 4096)]


def reading(stamp, frame, n=7, size=10485760):
    return dict(at_s=stamp, frame=frame, live=n, bytes=size, pid=17, started=123, label="首判后10秒")


class TextureTests(unittest.TestCase):
    def test_offset_in_apk_includes_load_displacement(self):
        layout = tex.layout(SYMBOLS, LOADS, 0x4000)
        self.assertEqual(tex.counters(layout, MAPS, APK), (0x19090, 0x19098, 0x190a0))
        with self.assertRaisesRegex(ValueError, "唯一"):
            tex.counters(layout, MAPS + MAPS.replace("15000-17000", "25000-27000"), APK)
        with self.assertRaisesRegex(ValueError, "唯一"):
            tex.counters(layout, MAPS, "/wrong/base.apk")

    def test_three_exact_symbols(self):
        for text in [SYMBOLS.split("\n", 1)[1], SYMBOLS + SYMBOLS, SYMBOLS.replace("8 b g_img_n", "4 b g_img_n")]:
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, "g_img_n"):
                tex.layout(text, LOADS, 0x4000)
        with self.assertRaisesRegex(ValueError, "LOAD"):
            tex.layout(SYMBOLS, LOADS[:-1], 0x4000)

    def test_little_endian_bits_not_float_format(self):
        items = ["0 0 0 0 (00000007 00000000 00000000 00000000)",
                 "0 0 0 0 (00000013 00000001 00000000 00000000)",
                 "0 0 0 0 (00000bba 00000000 00000000 00000000)"]
        self.assertEqual(tex.decode(items), (7, 4294967315, 3002))
        with self.assertRaisesRegex(ValueError, "not readable"):
            tex.decode(["not readable", *items[1:]])
        with self.assertRaisesRegex(ValueError, "高低字"):
            tex.decode(["0 0 0 0 (00000000 00000007 00000000 00000000)", *items[1:]])

    def test_previous_menu_return_and_absent_are_unknown(self):
        for samples in [[reading(2, 100)], [reading(17, 900)], [reading(42, 2700)], [],
                        [dict(reading(20, 950), label="确认前"), dict(reading(40, 2500), label="回选曲后")]]:
            with self.subTest(samples=samples):
                stats = tex.in_song(samples, 17, 123, 20, 40)
                self.assertIsNone(stats["texture"])
                self.assertIsNone(stats["texture_max"])
        a, b = reading(30, 1800, size=20971520), reading(39, 2340)
        stats = tex.in_song([reading(1, 20), a, b, reading(60, 3600)], 17, 123, 20, 40)
        self.assertEqual((stats["texture"], stats["texture_max"]), (b, a))

    def test_changed_session_or_reversed_frame(self):
        for change, message in [(dict(pid=42), "会话"), (dict(started=456), "会话"), (dict(frame=12), "倒退")]:
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, message):
                tex.in_song([reading(21, 30), dict(reading(26, 32), **change)], 17, 123, 20, 40)

    def test_calibration_brackets_the_same_marker(self):
        a, b = reading(49.9, 2997), reading(50.2, 3010)
        mark = dict(live=7, mib=10, at_s=50)
        self.assertTrue(tex.brackets(a, mark, b))
        self.assertFalse(tex.brackets(a, mark, dict(b, live=8)))
        self.assertFalse(tex.brackets(a, mark, dict(b, frame=2999)))
        self.assertFalse(tex.brackets(a, dict(mark, at_s=49), b))
        with self.assertRaisesRegex(ValueError, "校准"):
            tex.brackets(a, dict(mark, live=9), b)
