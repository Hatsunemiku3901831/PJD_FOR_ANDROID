import Foundation

// 发型和配饰分别登记类型，游戏查找时使用同一组编号。
package enum AndroidItemKind: String {
    case hair, accessory
}

package struct AndroidNumber {
    package let id: String, pack: String, original: Int
    package let kind: AndroidItemKind?

    package init(id: String, pack: String, original: Int, kind: AndroidItemKind? = nil) {
        self.id = id
        self.pack = pack
        self.original = original
        self.kind = kind
    }

    init(song id: String, pack: String?, original: Int) {
        self.init(id: id, pack: pack ?? AndroidNumbers.songParts(id).pack, original: original)
    }
}

package struct AndroidNumberResult {
    package var assigned = [String:Int]()
    package var invalid = [String:String]()
    package var deferred = [String]()
    package var notices = [String:String]()
    package var remaining: Int
    package var shortage: Int { deferred.count }
}

package enum AndroidNumbers: String, CaseIterable {
    case song = "songs", module = "modules", item = "items"

    // 与上游使用同一份版本表。没有安装 Eden 时也保留所有固定位置。
    package static let eden: [Int:(id: String, slot: Int, lock: String)] = Dictionary(
        uniqueKeysWithValues: try! edenPacks.map { row in
            let id = try row["id"].text
            let original = Int(id.split(separator: "-").last!)!
            return try (original, (id, row["slot"].integer, row["lock"].text))
        })
    package static let fixed = Dictionary(uniqueKeysWithValues: eden.values.map { ($0.id, $0.slot) })
    private static let reserved = Set(try! featureConfig["reservedSlots"].items.map { try $0.integer })
    static let unavailable = reserved.union(fixed.values)

    // 请求和旧两列登记都可能省略包身份。预制单曲包允许用数字结尾，不能只看末段。
    static func songParts(_ id: String) -> (pack: String, original: Int?) {
        let dml = id.wholeMatch(of: #/mods-[a-z0-9][a-z0-9-]{0,31}-[0-9a-f]{8}-[0-9]+/#) != nil
        guard dml || fixed[id] != nil, let separator = id.lastIndex(of: "-") else { return (id, nil) }
        return (String(id[..<separator]), Int(id[id.index(after: separator)...]))
    }

    static func matchesSong(_ id: String, pack: String, original: Int?) -> Bool {
        if fixed[id] != nil { return original.flatMap { eden[$0]?.id } == id }
        let owner = id == pack ? songParts(id).pack : pack
        if id == owner { return true }
        guard let original else { return false }
        return id.utf8.elementsEqual("\(owner)-\(original)".utf8)
    }

    var range: ClosedRange<Int> {
        switch self {
        case .song: 1...999
        case .module: 1...1023
        case .item: 0...1535
        }
    }

    var full: String {
        switch self {
        case .song: "曲号用完了，停用别的包就能放进来"
        case .module: "衣装号用完了，停用其他衣装就能放进来"
        case .item: "发型和配饰号用完了，停用其他发型或配饰就能放进来"
        }
    }

    package static func songOrder(occupied: Set<Int>) -> [Int] {
        let order = Array(983...999) + (1...982).reversed()
        return order.filter { !occupied.contains($0) && !unavailable.contains($0) }
    }

    package func order(occupied: Set<Int>) -> [Int] {
        if self == .song { return Self.songOrder(occupied: occupied) }
        return range.filter { !occupied.contains($0) }
    }

    fileprivate func admit(_ candidates: [AndroidNumber], fixed: [String:Int],
                           result: inout AndroidNumberResult) throws -> [AndroidNumber] {
        var seen = Set<String>(), selected = [AndroidNumber]()
        for candidate in candidates {
            let id = candidate.id
            try require(!id.isEmpty && !candidate.pack.isEmpty && seen.insert(id).inserted,
                        "\(rawValue) 有空白或重复身份 \(id)")
            try require((self == .item) == (candidate.kind != nil), "\(id) 的发型或配饰类型不符")
            if self == .song && !(1...maxSourcePV).contains(candidate.original) {
                result.invalid[id] = "曲号 \(candidate.original) 用不了"
                continue
            }
            if self == .song && !AndroidNumbers.matchesSong(id, pack: candidate.pack, original: candidate.original) {
                result.invalid[id] = "原曲号 \(candidate.original) 与歌曲身份 \(id) 不符"
                continue
            }
            if fixed[id] == nil {
                if result.remaining == 0 {
                    result.deferred.append(id)
                    result.notices[id] = full
                    continue
                }
                result.remaining -= 1
            }
            selected.append(candidate)
        }
        return selected
    }
}

extension AndroidLedger {
    // 输入已按包的总次序、包内原号排好，停用、无效和被盖住的条目不传入。
    // 先决定入选者，再分号。排在后面的旧登记不能挤掉前面的新条目。
    package mutating func assign(_ pool: AndroidNumbers, order: [Int], candidates: [AndroidNumber],
                                 installed: Set<String>, limit: Int = .max,
                                 recycle: Bool = true) throws -> AndroidNumberResult {
        let fixed = pool == .song ? AndroidNumbers.fixed : [:]
        let slots = pool == .song ? order.filter { !AndroidNumbers.unavailable.contains($0) } : order
        let available = Set(slots)
        try require(slots.count == available.count && slots.allSatisfy(pool.range.contains) && limit >= 0,
                    "\(pool.rawValue) 号池有重复或无效编号")
        let previous = records[pool, default: []]
        for row in previous where fixed[row.id] == nil {
            try require(available.contains(row.slot), "ledger.json：\(row.id) 的 \(row.slot) 号不在可用范围内")
        }

        var result = AndroidNumberResult(remaining: min(slots.count, limit))
        let selected = try pool.admit(candidates, fixed: fixed, result: &result)
        let protected = Set(selected.map(\.id)).union(fixed.keys)
        let prior = Dictionary(uniqueKeysWithValues: previous.indices.map { (previous[$0].id, $0) })
        let taken = Set(previous.map(\.slot))
        var fresh = slots.filter { !taken.contains($0) }.makeIterator()
        let idle = previous.filter { !protected.contains($0.id) }
        let gone = idle.filter { !installed.contains($0.pack) }
        let inactive = idle.filter { installed.contains($0.pack) }
        var recycled = (gone + inactive).makeIterator()
        var removed = Set<String>(), updated = previous
        for candidate in selected {
            let id = candidate.id
            let slot: Int
            if let known = prior[id].map({ previous[$0].slot }) ?? fixed[id] ?? fresh.next() {
                slot = known
            } else if !recycle {
                // 损坏恢复不能拿走旧登记。空号用尽时沿用 T14 的待用提示。
                result.deferred.append(id)
                result.notices[id] = pool.full
                continue
            } else {
                guard let old = recycled.next() else { throw ModKitError("ledger.json：\(id) 找不到可回收的号") }
                removed.insert(old.id)
                slot = old.slot
                if pool == .song { result.notices[id] = "这个曲号已重新分配，请检查播放列表" }
            }
            result.assigned[id] = slot
            let entry = AndroidRegistration(candidate, slot: slot)
            if let index = prior[id] { updated[index] = entry }
            else { updated.append(entry) }
        }
        records[pool] = updated.filter { !removed.contains($0.id) }
        return result
    }
}
