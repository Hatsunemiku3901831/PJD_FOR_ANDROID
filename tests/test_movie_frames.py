"""影片门的独立反例。全部容器都在内存里用自制字节组装。"""

import struct
import unittest

from tools.movie_frames import verify


def usm(parts, rate=2500):
    def chunk(tag, body, stamp=0):
        return struct.pack(">4sIxBH3xBII8x", tag, len(body) + 27, 24, 3, 0, stamp, rate) + body + b"pad"

    return chunk(b"CRID", b"") + chunk(b"@SFA", b"").join(
        chunk(b"@SFV", body, stamp) for stamp, body in parts)


def vp9():
    # 故意写错 IVF 声明帧数和 USM 帧率。真实时间为 0、40.5、80 毫秒。
    header = struct.pack("<4sHH4sHHIIII", b"DKIF", 0, 32, b"VP90", 320, 180, 2000, 1, 99, 0)
    units = b"".join(struct.pack("<IQ", 2, stamp) + body for stamp, body in
                     [(0, b"\x82A"), (81, b"\x86B"), (160, b"\x82C")])
    return usm([(0, header + units[:13]), (0, units[13:21]), (99, units[21:])], rate=1000)


def element(tag, body):
    return bytes.fromhex(tag) + struct.pack(">H", 0x4000 | len(body)) + body


def webm(stamp=40, middle=b"\x86B", width=320, cue_offset=0):
    header = element("1a45dfa3", element("4282", b"webm"))
    info = element("1549a966", element("2ad7b1", bytes.fromhex("0f4240"))
                   + element("4489", struct.pack(">d", 120)))
    video = element("e0", element("b0", struct.pack(">H", width)) + element("ba", b"\xb4"))
    track = element("d7", b"\1") + element("83", b"\1") + element("86", b"V_VP9")
    tracks = element("1654ae6b", element("ae", track + element("23e383", struct.pack(">I", 40000000)) + video))
    start = element("1f43b675", element("e7", b"\0") + element("a3", b"\x81\0\0\x80\x82A")
                    + element("a3", bytes([0x81, 0, stamp, 0]) + middle))
    end = element("1f43b675", element("e7", b"P") + element("a3", b"\x81\0\0\x80\x82C"))

    def seek(at):
        return element("114d9b74", element("4dbb", element("53ab", bytes.fromhex("1c53bb6b"))
                       + element("53ac", struct.pack(">I", at))))

    def point(at, stamp):
        where = element("f7", b"\1") + element("f1", struct.pack(">I", at))
        return element("bb", element("b3", bytes([stamp])) + element("b7", where))

    before = len(seek(0) + info + tracks)
    first = before + len(element("1c53bb6b", point(0, 0) * 2))
    cues = element("1c53bb6b", point(first, 0) + point(first + len(start) + cue_offset, 80))
    return header + element("18538067", seek(before) + info + tracks + cues + start + end)


def avc(rate=2500):
    # 64×64，三个片的 POC 为 0、4、2。第一帧的片头和内容都跨 @SFV 块。
    header = bytes.fromhex("000001 674d001ef42132 00000001 68ce3880 000001 066480 0000")
    return usm([(0, header), (0, b"\x01\x65"), (0, bytes.fromhex("888420")),
                (99, bytes.fromhex("000001 419a29")), (199, bytes.fromhex("000001 019e45"))], rate)


def box(name, body):
    return struct.pack(">I4s", len(body) + 8, name.encode()) + body


def words(*values):
    return struct.pack(f">{len(values)}I", *values)


def mp4(delay=40, offsets=(40, 80, 0), steps=(40, 40), second=0x29, clock=(1000, 120, 120)):
    # 默认 1000 刻每秒。解码 0/40/80，显示 0/80/40。第一块两帧，第二块一帧。
    scale, total, length = clock
    file_type = box("ftyp", b"isom" + bytes(4))
    first = bytes.fromhex("00000003 066480 00000004 65888420")
    middle = words(3) + bytes([0x41, 0x9a, second])
    last = bytes.fromhex("00000003 019e45")
    media = box("mdat", first + middle + last)
    start = len(file_type) + 8
    params = box("avcC", bytes.fromhex("01 4d001e ff e1 0007 674d001ef42132 01 0004 68ce3880"))
    avc1 = box("avc1", bytes(24) + struct.pack(">HH", 64, 64) + bytes(50) + params)
    tables = (box("stsd", words(0, 1) + avc1) + box("stts", words(0, 2, 2, steps[0], 1, steps[1]))
              + box("ctts", words(0, 3, 1, offsets[0], 1, offsets[1], 1, offsets[2]))
              + box("stss", words(0, 1, 1)) + box("stsc", words(0, 2, 1, 2, 1, 2, 1, 1))
              + box("stsz", words(0, 0, 3, 15, 7, 7)) + box("stco", words(0, 2, start, start + 22)))
    mdia = box("mdia", box("mdhd", words(0, 0, 0, scale, total)) + box("hdlr", bytes(8) + b"vide")
               + box("minf", box("stbl", tables)))
    edit = box("edts", box("elst", words(0, 1, length, delay, 65536)))
    header = box("tkhd", words(3, 0, 0, 1, 0, length) + bytes(52) + words(64 << 16, 64 << 16))
    track = box("trak", header + edit + mdia)
    return file_type + media + box("moov", box("mvhd", words(0, 0, 0, 1000, length)) + track)


class MovieFramesTests(unittest.TestCase):
    def test_split_ivf_and_two_clusters(self):
        self.assertEqual(verify(vp9(), webm()), dict(codec="vp9", width=320, height=180, frames=3,
                                                    duration=0.12, milliseconds=120, fps=25.0))

    def test_split_annex_b_and_reordered_pictures(self):
        self.assertEqual(verify(avc(), mp4()), dict(codec="h264", width=64, height=64, frames=3,
                                                   duration=0.12, milliseconds=120, fps=25.0))

    def test_ntsc_fraction(self):
        output = mp4(1001, (1001, 2002, 0), (1001, 1001), clock=(30000, 3003, 100))
        self.assertEqual(verify(avc(2997), output), dict(codec="h264", width=64, height=64, frames=3,
                                                       duration=0.1001, milliseconds=100, fps=30000 / 1001))

    def test_bad_webm(self):
        for name, bad in [("中帧载荷", webm(middle=b"\x86D")), ("中帧时间", webm(stamp=41)),
                          ("Cluster 时间", webm().replace(element("e7", b"P"), element("e7", b"Q"))),
                          ("尺寸", webm(width=322)), ("编码", webm().replace(b"V_VP9", b"V_VP8")),
                          ("索引", webm(cue_offset=1)), ("截断", webm()[:-1])]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                verify(vp9(), bad)

    def test_bad_mp4(self):
        no_entry = mp4().replace(b"stsd" + words(0, 1), b"stsd" + words(0, 0))
        bad_length = mp4().replace(words(3, 0, 0, 1, 0, 120), words(3, 0, 0, 1, 0, 119))
        for name, bad in [("中帧载荷", mp4(second=0x28)), ("显示次序", mp4(offsets=(40, 40, 40))),
                          ("一条 ctts", mp4(offsets=(40, 81, 0))),
                          ("解码步长", mp4(steps=(41, 38))), ("编辑时间", mp4(delay=39)),
                          ("没有样本描述", no_entry), ("轨道时长", bad_length),
                          ("编码", mp4().replace(b"avc1", b"hvc1")), ("截断", mp4()[:-1])]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                verify(avc(), bad)

    def test_missing_frame_or_wrong_container(self):
        trailing_sei = avc() + usm([(299, bytes.fromhex("000001 066480"))])[35:]
        for source, output in [(vp9()[:-1], webm()), (avc()[:-76], mp4()), (vp9(), mp4()),
                               (trailing_sei, mp4()), (avc(), webm()), (b"CRID", webm())]:
            with self.subTest(size=len(source)), self.assertRaises(ValueError):
                verify(source, output)
