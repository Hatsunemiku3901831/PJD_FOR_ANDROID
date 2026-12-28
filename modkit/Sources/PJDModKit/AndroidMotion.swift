import Foundation

// G05。原登记的下标决定动作正文的位置，动作头还要看它自己声明的首尾号。
// 只留下检查结果，不把归档正文放进整包缓存。
struct AndroidMotion {
    let usableCount: Int
    private let missing: [Int: String]
    private let heads: [Int?]

    init(_ pack: DevicePackFiles, group: String, rows: [MotionRow], whole: Bool) throws {
        let name = group.lowercased()
        let archive = try DeviceArchive(pack.read("rob/mot_\(name).farc"))
        let body = try archive.member("mot_\(group).bin")
        let positions = try Self.segments(body, group)
        let head = try pack.read("rob/mothead_\(name).bin")
        let mapping = try Self.heads(head, group, rows)
        var errors = [Int: String]()
        for i in rows.indices {
            if !positions.indices.contains(i) {
                errors[i] = "缺少正文"
            } else if !positions[i] {
                errors[i] = "正文偏移越界"
            } else if !head.isEmpty && mapping[i] == nil {
                errors[i] = "缺少动作头"
            }
        }
        let count = errors.keys.min() ?? rows.count
        if whole {
            for i in rows.indices where errors[i] == nil {
                try require(i < count, "动作组 \(group) 中间缺少动作，不能整组使用")
                if let position = mapping[i] {
                    try require(position.index == i, "动作组 \(group) 第 \(i + 1) 个动作头错位")
                }
            }
        }
        usableCount = count
        missing = errors
        heads = mapping.map { $0?.number }
    }

    func check(_ index: Int, name: String) throws {
        if let why = missing[index] {
            throw ModKitError("缺动作 \(name)，第 \(index + 1) 个动作\(why)")
        }
    }

    func head(_ index: Int) -> Int? { heads[index] }

    private static func segments(_ data: Data, _ group: String) throws -> [Bool] {
        var offsets = [[Int]]()
        for offset in stride(from: 0, through: data.count - 16, by: 16) {
            let row = try data.words(offset, 4)
            if row.allSatisfy({ $0 == 0 }) {
                return offsets.map { values in
                    let first = values[0]
                    return first >= offset + 16 && values.allSatisfy { first <= $0 && $0 < data.count }
                }
            }
            offsets.append(row)
        }
        throw ModKitError("动作组 \(group) 的正文偏移表没有结束段")
    }

    private static func heads(_ data: Data, _ group: String, _ rows: [MotionRow]) throws
        -> [(index: Int, number: Int)?] {
        if data.isEmpty { return Array(repeating: nil, count: rows.count) }
        let header = try data.words(32, 4)
        let first = header[1], last = header[2], count = last - first + 1
        try require(count > 0 && header[3] >= 16 && 32 + header[3] + count * 4 <= data.count,
                    "动作组 \(group) 的动作头指针表越界")
        let fallback = count == rows.count && !rows.contains { first...last ~= $0.id }
        return try rows.enumerated().map { i, row in
            let number = fallback ? first + i : row.id
            guard first...last ~= number else { return nil }
            let index = number - first
            let spot = try data.word(32 + header[3] + 4 * index)
            if spot != 0 && spot != 0xffffffff && !(16..<header[3]).contains(spot) { return nil }
            return (index, number)
        }
    }
}
