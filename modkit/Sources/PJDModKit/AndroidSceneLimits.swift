import Foundation

// 由调用方在列包和应用时给出。缺省值沿用原内核，字节按十进制 MB 换算。
package struct SceneLimits: Equatable {
    private(set) var bytes = 220_000_000
    private var stages = 37, effects = 256
    static let defaultAtlasBytes = 192 << 20
    private(set) var atlasBytes = SceneLimits.defaultAtlasBytes

    package init() {}

    package init(_ requested: JSON?) throws {
        guard let requested else { return }
        _ = try requested.pairs
        bytes = try requested.get("bytes")?.integer ?? bytes
        stages = try requested.get("stages")?.integer ?? stages
        effects = try requested.get("auth3d")?.integer ?? effects
        atlasBytes = try requested.get("atlasBytes")?.integer ?? atlasBytes
        try require(atlasBytes >= 0, "图集限额不能是负数")
        try require(min(bytes, stages, effects) >= 0, "场景限额不能是负数")
    }

    var doc: JSON {
        var fields: [(String, JSON)] = [("bytes", .int(bytes)), ("stages", .int(stages)), ("auth3d", .int(effects))]
        if atlasBytes != Self.defaultAtlasBytes { fields.append(("atlasBytes", .int(atlasBytes))) }
        return .object(fields)
    }

    func refusal(_ usage: JSON) throws -> String? {
        let size = try usage["bytes"].integer, count = try usage["stages"].integer
        let auth = try usage["auth3d"].integer
        if size > bytes {
            if bytes >= 1_000_000 && bytes % 1_000_000 == 0 {
                return "素材有 \(size) 字节，超过 \(bytes / 1_000_000) MB"
            }
            return "素材有 \(size) 字节，超过 \(bytes) 字节"
        }
        if count > stages { return "用了 \(count) 个舞台，超过 \(stages) 个" }
        if auth > effects { return "用了 \(auth) 个特效，超过 \(effects) 个" }
        return nil
    }
}
