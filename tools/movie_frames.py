"""仅供门使用，按 USM 的原帧逐项核对 WebM 或 MP4，不调用内核和解码器。"""

import argparse
import hashlib
import json
import mmap
import struct
from itertools import chain
from pathlib import Path


def compare(source: Path, output: Path) -> dict:
    with source.open("rb") as src, output.open("rb") as dst, \
            mmap.mmap(src.fileno(), 0, access=mmap.ACCESS_READ) as usm, \
            mmap.mmap(dst.fileno(), 0, access=mmap.ACCESS_READ) as movie:
        return verify(usm, movie)


def verify(usm, movie):
    try:
        chunks = video_chunks(usm)
        rate, first = next(chunks)
        while len(first) < 4:
            first += next(chunks)[1]
        bodies = chain([first], (body for _, body in chunks))
        if first.startswith(b"DKIF"):
            return webm(movie, *ivf(bodies))
        if first.startswith((b"\0\0\1", b"\0\0\0\1")):
            return mp4(movie, rate, *avc(bodies))
        raise ValueError("USM 不是明文 IVF 或 Annex B")
    except (StopIteration, IndexError, KeyError, struct.error) as error:
        raise ValueError(f"影片字段缺失或截断 {error}") from error


def check(condition, message):
    if not condition:
        raise ValueError(message)


def video_chunks(usm):
    check(usm[:4] == b"CRID", "缺少 USM 头")
    pos, previous = 0, -1
    while pos < len(usm):
        tag, size, skip, pad, flags, stamp, rate = struct.unpack_from(">4sIxBH3xBII8x", usm, pos)
        end = pos + 8 + size
        check(24 <= skip <= size - pad and end <= len(usm), f"USM 块越界，偏移 {pos}")
        if tag == b"@SFV" and flags & 3 == 0:
            check(stamp >= previous, f"USM 视频块次序倒退，偏移 {pos}")
            previous = stamp
            yield rate, usm[pos + 8 + skip:end - pad]
        pos = end


def ivf(parts):
    # 以实际帧长和时间为准，一帧可跨块，一个块也可含多帧。
    buffer = bytearray()

    def read(size):
        while len(buffer) < size:
            buffer.extend(next(parts))
        result = buffer[:size]
        del buffer[:size]
        return result

    version, head, codec, width, height, den, num = struct.unpack_from("<HH4sHHII", read(32), 4)
    check((version, head, codec) == (0, 32, b"VP90") and den and num, "IVF 编码或时间基错误")
    frames = []
    while True:
        if not buffer:
            block = next(parts, None)
            if block is None:
                break
            buffer.extend(block)
        size, stamp = struct.unpack("<IQ", read(12))
        payload = read(size)
        time = round(stamp * num / den * 1000)
        key = payload[0] & 0xcc == 0x80
        check(time > frames[-1][0] if frames else key and not payload[0] & 0x30, "VP9 时间或首帧错误")
        frames.append((time, key, hashlib.sha256(payload).digest()))
    check(len(frames) >= 2, "IVF 帧数不足")
    return width, height, frames


def elements(data, start=0, end=None):
    """EBML 的 ID 保留首位，长度去掉首位，索引位置从 ID 的首字节算起。"""
    if end is None:
        end = len(data)
    pos = start
    while pos < end:
        size_at = pos + 9 - data[pos].bit_length()
        body = size_at + 9 - data[size_at].bit_length()
        check(1 <= size_at - pos <= 4 and 1 <= body - size_at <= 8, f"EBML 变长整数错误，偏移 {pos}")
        tag = int.from_bytes(data[pos:size_at], "big")
        length = int.from_bytes(data[size_at:body], "big") ^ (1 << (7 * (body - size_at)))
        check(body + length <= end, f"EBML 元素越界，偏移 {pos}")
        yield tag, pos, body, body + length
        pos = body + length


def fields(data):
    return {tag: data[begin:end] for tag, _, begin, end in elements(data)}


def number(raw):
    return int.from_bytes(raw, "big")


def webm(data, width, height, frames):
    header, segment = elements(data)
    check(header[0] == 0x1a45dfa3 and fields(data[header[2]:header[3]])[0x4282] == b"webm"
          and segment[0] == 0x18538067, "输出不是 WebM")
    base = segment[2]
    nodes = list(elements(data, base, segment[3]))
    clusters = [node for node in nodes if node[0] == 0x1f43b675]
    meta = {tag: data[begin:end] for tag, _, begin, end in nodes if tag != 0x1f43b675}
    track = fields(fields(meta[0x1654ae6b])[0xae])
    check(track[0x86] == b"V_VP9" and number(track[0x83]) == 1 and number(track[0xd7]) == 1, "WebM 编码错误")
    video = fields(track[0xe0])
    check((number(video[0xb0]), number(video[0xba])) == (width, height), "WebM 尺寸不符")
    fps = (len(frames) - 1) / (frames[-1][0] - frames[0][0]) * 1000
    duration = frames[-1][0] + 1000 / fps
    info = fields(meta[0x1549a966])
    check(number(info[0x2ad7b1]) == 1000000 and number(track[0x23e383]) == round(1e9 / fps)
          and struct.unpack(">d", info[0x4489])[0] == duration,
          "WebM 时间基、默认帧长或时长不符")
    seek = fields(fields(meta[0x114d9b74])[0x4dbb])
    cues = meta[0x1c53bb6b]
    cue_pos = next(pos for tag, pos, _, _ in nodes if tag == 0x1c53bb6b)
    check(number(seek[0x53ab]) == 0x1c53bb6b and number(seek[0x53ac]) == cue_pos - base, "WebM SeekHead 不符")
    index = 0
    for cluster, point in zip(clusters, elements(cues), strict=True):
        _, pos, begin, end = cluster
        blocks = elements(data, begin, end)
        tag, _, lo, hi = next(blocks)
        start = number(data[lo:hi])
        cue = fields(cues[point[2]:point[3]])
        target = fields(cue[0xb7])
        check(tag == 0xe7 and point[0] == 0xbb and number(cue[0xb3]) == start
              and number(target[0xf7]) == 1 and number(target[0xf1]) == pos - base, f"WebM Cues 不符，偏移 {pos}")
        for tag, _, lo, hi in blocks:
            track_id, relative, flags = struct.unpack_from(">BhB", data, lo)
            time, key, digest = frames[index]
            index += 1
            check(tag == 0xa3 and track_id == 0x81 and flags == 128 * key, f"WebM 第 {index} 帧标记不符")
            check(start + relative == time, f"WebM 第 {index} 帧时间不符")
            check(hashlib.sha256(data[lo + 4:hi]).digest() == digest, f"WebM 第 {index} 帧载荷不符")
    check(index == len(frames), "WebM 帧数不符")
    return dict(codec="vp9", width=width, height=height, frames=index,
                duration=duration / 1000, milliseconds=round(duration), fps=fps)


def nals(parts):
    # 起始码也可能跨 @SFV。仅保留尚未结束的 NAL 和两个待判定的字节。
    buffer = bytearray()
    started = False
    for body in parts:
        at = max(0, len(buffer) - 2)
        buffer.extend(body)
        while (end := buffer.find(b"\0\0\1", at)) >= 0:
            if started:
                yield bytes(buffer[:end]).rstrip(b"\0")
            started = True
            del buffer[:end + 3]
            at = 0
    yield bytes(buffer)


class Bits:
    def __init__(self, data):
        rbsp = data.replace(b"\0\0\3", b"\0\0")
        self.bits = bin(int.from_bytes(b"\1" + rbsp, "big"))[3:]
        self.at = 0

    def read(self, length):
        self.at += length
        check(self.at <= len(self.bits), "H.264 位流截断")
        return int(self.bits[self.at - length:self.at], 2)

    def code(self):
        zeros = self.bits.index("1", self.at) - self.at
        self.at += zeros
        return self.read(zeros + 1) - 1


def picture(sps):
    bits = Bits(sps[1:])
    profile = bits.read(8)
    bits.read(16)
    bits.code()
    check(profile in (66, 77, 100), "SPS 不是 Baseline、Main 或 High")
    if profile == 100:
        check((bits.code(), bits.code(), bits.code()) == (1, 0, 0) and not bits.read(2) & 1,
              "SPS 不是 8 位 4:2:0 或带缩放表")
    frame_bits = bits.code() + 4
    check(bits.code() == 0, "H.264 的 POC 类型不支持")
    order_bits = bits.code() + 4
    check(frame_bits <= 16 and order_bits <= 16, "SPS 帧号或 POC 位宽错误")
    bits.code()
    bits.read(1)
    width, height = (bits.code() + 1) * 16, (bits.code() + 1) * 16
    check(bits.read(1), "H.264 不是逐行扫描")
    bits.read(1)
    if bits.read(1):
        width -= 2 * (bits.code() + bits.code())
        height -= 2 * (bits.code() + bits.code())
    return width, height, frame_bits, order_bits


def avc(parts):
    params, order, keys, hashes = {}, [], [], []
    digest = None
    for nal in nals(parts):
        kind = nal[0] & 31
        if kind in (7, 8):
            check(params.setdefault(kind, nal) == nal, "H.264 参数集改变")
        if kind not in (1, 5, 6):
            continue
        if digest is None:
            digest = hashlib.sha256()
        digest.update(len(nal).to_bytes(4, "big"))
        digest.update(nal)
        if kind == 6:
            continue
        if not order:
            check(kind == 5, "H.264 首帧不是 IDR")
            width, height, frame_bits, order_bits = picture(params[7])
            half = 1 << (order_bits - 1)
        bits = Bits(nal[1:40])
        check(bits.code() == 0, "H.264 一帧多片")
        bits.code()
        bits.code()
        bits.read(frame_bits)
        if kind == 5:
            bits.code()
            keys.append(len(order) + 1)
            reference = 0
        # 展开 POC 环，选与上一参考画面最接近的值，等距时向上取。
        low = bits.read(order_bits)
        poc = reference + half - (reference + half - low) % (2 * half)
        if nal[0] & 0x60:
            reference = poc
        order.append((len(keys), poc))
        hashes.append(digest.digest())
        digest = None
    check(bool(order), "H.264 无画面")
    check(digest is None, "H.264 末尾的 SEI 没有对应画面")
    shown = [0] * len(order)
    for rank, decoded in enumerate(sorted(range(len(order)), key=order.__getitem__)):
        shown[decoded] = rank
    return width, height, params, keys, hashes, shown


def boxes(data):
    pos = 0
    while pos < len(data):
        size, tag = struct.unpack_from(">I4s", data, pos)
        check(8 <= size <= len(data) - pos, f"MP4 盒子越界，偏移 {pos}")
        yield tag, pos + 8, pos + size
        pos += size


def children(data):
    return {tag: data[begin:end] for tag, begin, end in boxes(data)}


def rows(table, tag, columns):
    body = table[tag]
    flags, count = struct.unpack_from(">II", body)
    check(flags == 0 and len(body) == 8 + columns * count * 4, f"MP4 的 {tag!r} 表头或条数不符")
    return list(struct.iter_unpack(">" + "I" * columns, body[8:]))


def ticks(table, tag, count):
    result = []
    for repeat, value in rows(table, tag, 2):
        check(0 < repeat <= count - len(result), f"MP4 的 {tag!r} 帧数超界")
        result.extend([value] * repeat)
    check(len(result) == count, f"MP4 的 {tag!r} 帧数不符")
    return result


def samples(data, mdat, table, hashes):
    sizes = table[b"stsz"]
    flags, fixed, count = struct.unpack_from(">III", sizes)
    check(flags == 0 and count == len(hashes), "MP4 帧数不符")
    lengths = [fixed] * count if fixed else struct.unpack(f">{count}I", sizes[12:])
    chunks = rows(table, b"stsc", 3)
    positions = rows(table, b"stco", 1)
    check(chunks[0][0] == 1, "MP4 块号不从 1 开始")
    index, cursor = 0, mdat[0]
    for run, (first, per_chunk, description) in enumerate(chunks):
        stop = chunks[run + 1][0] if run + 1 < len(chunks) else len(positions) + 1
        check(first < stop <= len(positions) + 1 and description == 1 and per_chunk, "MP4 的 stsc 记录错误")
        for chunk in range(first - 1, stop - 1):
            check(positions[chunk][0] == cursor, f"MP4 第 {chunk + 1} 块偏移不符")
            for _ in range(per_chunk):
                end = cursor + lengths[index]
                check(end <= mdat[1] and hashlib.sha256(data[cursor:end]).digest() == hashes[index],
                      f"MP4 第 {index + 1} 帧载荷不符")
                index += 1
                cursor = end
    check(cursor == mdat[1] and index == count, "MP4 的媒体长度与帧表不符")


def mp4(data, rate, width, height, params, keys, hashes, shown):
    index = {tag: (start, end) for tag, start, end in boxes(data)}
    check(b"ftyp" in index and b"moov" in index and b"mdat" in index, "输出不是 MP4")
    moov = children(data[slice(*index[b"moov"])])
    track = children(moov[b"trak"])
    media = children(track[b"mdia"])
    table = children(children(media[b"minf"])[b"stbl"])
    check(struct.unpack_from(">II", table[b"stsd"]) == (0, 1), "MP4 样本描述数不符")
    entry = children(table[b"stsd"][8:])[b"avc1"]
    check(media[b"hdlr"][8:12] == b"vide" and struct.unpack_from(">HH", entry, 24) == (width, height)
          and struct.unpack_from(">II", track[b"tkhd"], 76) == (width << 16, height << 16), "MP4 编码或尺寸不符")
    config = children(entry[78:])[b"avcC"]
    sps, pps = params[7], params[8]
    check(config[:6] == b"\1" + sps[1:4] + b"\xff\xe1"
          and config[6:].startswith(struct.pack(">H", len(sps)) + sps + b"\1" + struct.pack(">H", len(pps)) + pps),
          "MP4 的 SPS 或 PPS 不符")
    check([v for v, in rows(table, b"stss", 1)] == keys, "MP4 关键帧不符")
    samples(data, index[b"mdat"], table, hashes)

    # @SFV +16 是块时标，并非逐帧显示时间。按 W4 第 15 条取解码时基，再按 POC 核每一帧的显示时间。
    num, den = {2397: (24000, 1001), 2997: (30000, 1001), 5994: (60000, 1001)}.get(rate, (rate, 100))
    count = len(hashes)
    scale, total = struct.unpack_from(">II", media[b"mdhd"], 12)
    check(num > 0 and scale > 0 and total * num == count * den * scale, "MP4 媒体时长不符")
    edits = children(track[b"edts"])
    (length, delay, speed), = rows(edits, b"elst", 3)
    movie_scale, movie_length = struct.unpack_from(">II", moov[b"mvhd"], 12)
    check(movie_scale > 0 and movie_length == length == number(track[b"tkhd"][20:24]) == total * movie_scale // scale
          and speed == 65536, "MP4 轨道、编辑表时长或速率不符")
    steps, offsets = ticks(table, b"stts", count), ticks(table, b"ctts", count)
    decoded = 0
    for i, step in enumerate(steps):
        check(step * num == scale * den, f"MP4 第 {i + 1} 帧解码时间不符")
        check((decoded + offsets[i] - delay) * num == shown[i] * scale * den, f"MP4 第 {i + 1} 帧显示时间不符")
        decoded += step
    return dict(codec="h264", width=width, height=height, frames=count,
                duration=count * den / num, milliseconds=count * den * 1000 // num, fps=num / den)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(compare(args.source, args.output)))
    except (OSError, ValueError) as error:
        parser.exit(1, f"影片核对失败，{error}\n")
