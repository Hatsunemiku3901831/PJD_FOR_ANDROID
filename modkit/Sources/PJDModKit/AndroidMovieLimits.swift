import Foundation

// B10。收包只保留格式检查的结果。设备上限仅在列表和应用共用的选片步骤生效。
package struct MovieLimits {
    private var bytes: Int?
    private var vp9Width = 3840, vp9Height = 2160
    private var h264: (width: Int, height: Int, pixels: Int)?

    package init() {}

    package init(_ limits: JSON?) throws {
        guard let limits else { return }
        let size = try limits.get("movieBytes")?.integer ?? allowedFiles["movie"]!.limit
        try require(size >= 0, "影片字节上限不能是负数")
        bytes = size
        if let vp9 = limits.get("vp9") {
            vp9Width = try vp9["width"].integer
            vp9Height = try vp9["height"].integer
            try require(min(vp9Width, vp9Height) >= 0, "VP9 尺寸上限不能是负数")
        }
        if let avc = limits.get("h264") {
            let width = try avc["width"].integer, height = try avc["height"].integer
            let pixels = try avc["pixelsPerSecond"].integer
            try require(min(width, height, pixels) >= 0, "H.264 设备上限不能是负数")
            h264 = (width, height, pixels)
        }
    }

    var doc: JSON? {
        guard let bytes else { return nil }
        let vp9: JSON = ["width": .int(vp9Width), "height": .int(vp9Height)]
        var fields: [(String, JSON)] = [("movieBytes", .int(bytes)), ("vp9", vp9)]
        if let h264 {
            fields.append(("h264", ["width": .int(h264.width), "height": .int(h264.height),
                                    "pixelsPerSecond": .int(h264.pixels)]))
        }
        return .object(fields)
    }

    func refusal(_ file: AndroidUpdate.File) throws -> String? {
        let row = file.row
        if let bytes {
            let size = try max(row["bytes"].integer, row["originalBytes"].integer)
            if size > bytes { return "影片有 \(size) 字节，超过 \(bytes) 字节" }
        }
        if let reason = row.get("movieError") { return try reason.text }
        guard bytes != nil else { return nil }
        let info = try row["movie"], width = try info["width"].integer, height = try info["height"].integer
        let reason = "影片是 \(width)×\(height)，这台手机放不动"
        if try info["codec"].text == "vp9" {
            return width > vp9Width || height > vp9Height ? reason : nil
        }
        guard let h264 else { return nil }
        if width > h264.width || height > h264.height { return reason }
        return try moviePixelRateFits(file.url, width: width, height: height, limit: h264.pixels) ? nil : reason
    }
}
