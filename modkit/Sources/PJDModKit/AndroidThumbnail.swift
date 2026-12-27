import Foundation

// 坐标原点在左上。每像素取 4×4 个子样本，按不透明度加权，避免透明边缘渗色。
func androidThumbnail(_ jacket: Jacket) -> Data {
    let step = Double(jacket.width) / 100
    let source = [UInt8](jacket.pixels)
    var rgba = [UInt8](repeating: 0, count: 128 * 64 * 4)
    for y in 1...61 {
        for x in 28...127 {
            var r = 0, g = 0, b = 0, alpha = 0
            for row in 0..<4 {
                let py = Double(y) + (Double(row) + 0.5) / 4
                let t = (py - 1.3) / 60
                guard t >= 0, t < 1 else { continue }
                let sy = Int(floor((py - 31.3) * step + Double(jacket.height) / 2))
                guard sy >= 0, sy < jacket.height else { continue }
                let left = 28.3 + 17 * t, right = 107.6 + 19.8 * t
                for column in 0..<4 {
                    let px = Double(x) + (Double(column) + 0.5) / 4
                    guard px >= left, px < right else { continue }
                    let sx = Int((px - 27.85) * step)
                    let i = (sy * jacket.width + sx) * 4, a = Int(source[i + 3])
                    r += Int(source[i]) * a
                    g += Int(source[i + 1]) * a
                    b += Int(source[i + 2]) * a
                    alpha += a
                }
            }
            if alpha > 0 {
                let dst = (y * 128 + x) * 4
                rgba[dst] = UInt8((r + alpha / 2) / alpha)
                rgba[dst + 1] = UInt8((g + alpha / 2) / alpha)
                rgba[dst + 2] = UInt8((b + alpha / 2) / alpha)
                rgba[dst + 3] = UInt8((alpha + 8) / 16)
            }
        }
    }
    return Data(rgba)
}
