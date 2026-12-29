import Foundation

// BC3 的透明度块和 BC5 的两个通道共用同一种 8 字节编码。
struct BCChannel {
    let values: [UInt8]
    let indices: UInt64

    init(_ data: Data, _ offset: Int) {
        let start = data.startIndex + offset
        let a = Int(data[start]), b = Int(data[start+1]), divisor = a > b ? 7 : 5
        var table = [UInt8(a), UInt8(b)]
        for i in 1..<divisor { table.append(UInt8(((divisor - i) * a + i * b) / divisor)) }
        if a <= b { table += [0, 255] }
        values = table
        indices = data.withUnsafeBytes { $0.loadUnaligned(fromByteOffset: offset, as: UInt64.self).littleEndian } >> 16
    }

    subscript(_ index: Int) -> UInt8 { values[Int((indices >> (3 * index)) & 7)] }
}

// 只在 LOGO 的原点已出界时找实际有墨迹的框。错误矩形不能交给通用读图器。
func opaqueBox(_ level: DeviceMip) -> (x: Int, y: Int, width: Int, height: Int)? {
    let w = level.width, h = level.height
    guard (1...16384).contains(w), (1...16384).contains(h),
          level.pixels.count == ((w + 3) / 4) * ((h + 3) / 4) * 16 else { return nil }
    var x0 = w, x1 = -1, y0 = h, y1 = -1
    for offset in stride(from: 0, to: level.pixels.count, by: 16) {
        let bx = offset / 16 % ((w + 3) / 4), by = offset / 16 / ((w + 3) / 4)
        let alpha = BCChannel(level.pixels, offset + 8)
        for i in 0..<16 where alpha[i] > 0 {
            let x = bx * 4 + i % 4, y = h - 1 - by * 4 - i / 4
            if x >= w || y < 0 { continue }
            x0 = min(x0, x); x1 = max(x1, x)
            y0 = min(y0, y); y1 = max(y1, y)
        }
    }
    if x1 < x0 { return nil }
    return (x0, y0, x1 - x0 + 1, y1 - y0 + 1)
}

// 图集保留原始压缩块。取 JK 像素或裁小图时用全范围 BT.601，第二级每格对应第一级 2×2 像素。
func decodeBC5(_ data: Data, _ levels: [Mip], x: Int, y: Int, width: Int, height: Int) -> Data {
    let full = levels[0], half = levels[1], bottom = full.height - y - height
    var pixels = [UInt8](repeating: 0, count: width * height * 4)
    for by in bottom/4...(bottom + height - 1)/4 {
        for bx in x/4...(x + width - 1)/4 {
            let pos = full.offset + 16 * (by * ((full.width + 3) / 4) + bx)
            let luma = BCChannel(data, pos), alpha = BCChannel(data, pos + 8)
            let cx = min(bx * 2, half.width - 1), cy = min(by * 2, half.height - 1)
            let uv = half.offset + 16 * (cy / 4 * ((half.width + 3) / 4) + cx / 4)
            let blue = BCChannel(data, uv), red = BCChannel(data, uv + 8)
            for n in 0..<16 {
                let u = bx * 4 + n % 4, v = by * 4 + n / 4
                let i = u - x, j = full.height - 1 - v - y
                if !(0..<width).contains(i) || !(0..<height).contains(j) { continue }
                let k = min(v / 2, half.height - 1) % 4 * 4 + min(u / 2, half.width - 1) % 4
                let a = Int(luma[n]) * 65536 + 32768, cb = Int(blue[k]) - 128, cr = Int(red[k]) - 128
                let out = (j * width + i) * 4
                pixels[out] = UInt8(clamping: (a + 91881 * cr) >> 16)
                pixels[out+1] = UInt8(clamping: (a - 22554 * cb - 46802 * cr) >> 16)
                pixels[out+2] = UInt8(clamping: (a + 116130 * cb) >> 16)
                pixels[out+3] = alpha[n]
            }
        }
    }
    return Data(pixels)
}
