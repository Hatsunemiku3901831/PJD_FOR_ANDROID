import Foundation

// 数组的顺序就是首次领到现号的先后。沿用原号不换行，回收后再发才追加一行。
package struct AndroidLedger {
    var records = [AndroidNumbers:[AndroidRegistration]]()

    package init() {}

    package init(songs: [JSON]) throws {
        records[.song] = try Self.read(songs, pool: .song, legacy: true)
    }

    package init(_ doc: JSON) throws {
        do {
            switch try doc["format"].text {
            case "pjdios-device-ledger/1":
                records[.song] = try Self.read(doc["songs"].items, pool: .song, legacy: true)
            case "pjdfa-ledger/1":
                for pool in AndroidNumbers.allCases {
                    records[pool] = try Self.read(doc[pool.rawValue].items, pool: pool, legacy: false)
                }
            default:
                throw ModKitError("未知的登记格式")
            }
        } catch {
            throw ModKitError("ledger.json 登记有误：\(importReason(error))")
        }
    }

    package static func load(_ root: URL, initial: [JSON] = []) throws -> Self {
        let path = root.appendingPathComponent("ledger.json")
        let doc: JSON
        do {
            doc = try JSON.read(path.path)
        } catch let error as CocoaError where error.code == .fileReadNoSuchFile || error.code == .fileNoSuchFile {
            return try Self(songs: initial)
        } catch let error as ModKitError {
            throw ModKitError("无法读取编号登记：\(error.message)")
        }
        return try Self(doc)
    }

    package var songs: [JSON] { records[.song, default: []].map(\.doc) }
    package var songRows: [JSON] {
        records[.song, default: []].map { ["id": .string($0.id), "slot": .int($0.slot)] }
    }

    package var doc: JSON {
        .object([("format", .string("pjdfa-ledger/1"))] + AndroidNumbers.allCases.map { pool in
            (pool.rawValue, .array(records[pool, default: []].map(\.doc)))
        })
    }

    func save(to update: inout DeviceUpdate) throws {
        try update.save(doc, as: "ledger.json")
    }

    private static func read(_ rows: [JSON], pool: AndroidNumbers, legacy: Bool) throws -> [AndroidRegistration] {
        var ids = Set<String>(), slots = Set<Int>()
        return try rows.enumerated().map { index, json in
            do {
                let row = try AndroidRegistration(json, pool: pool, legacy: legacy)
                try require(ids.insert(row.id).inserted, "重复身份 \(row.id)")
                try require(slots.insert(row.slot).inserted, "重复用号 \(row.slot)")
                return row
            } catch {
                throw ModKitError("\(pool.rawValue) 第 \(index + 1) 行：\(importReason(error))")
            }
        }
    }
}

struct AndroidRegistration {
    let id: String, pack: String, slot: Int
    let original: Int?
    let kind: AndroidItemKind?

    init(_ entry: AndroidNumber, slot: Int) {
        id = entry.id
        pack = entry.pack
        original = entry.original
        kind = entry.kind
        self.slot = slot
    }

    init(_ row: JSON, pool: AndroidNumbers, legacy: Bool) throws {
        id = try row["id"].text
        slot = try row["slot"].integer
        // 旧版只有 id 和 slot。普通歌的末段就是原号，旧的独立包可能没有这一段。
        if legacy && row.get("pack") == nil {
            if let separator = id.lastIndex(of: "-"), let source = Int(id[id.index(after: separator)...]) {
                original = try row.get("original")?.integer ?? source
                pack = String(id[..<separator])
            } else {
                original = try row.get("original")?.integer
                pack = id
            }
        } else {
            pack = try row["pack"].text
            let source = try row["original"]
            if case .null = source, pool == .song, pack == id {
                original = nil
            } else {
                original = try source.integer
            }
        }
        try require(!id.isEmpty && !pack.isEmpty, "身份为空")
        try require(pool.range.contains(slot), "\(id) 的 \(slot) 号越界")
        if pool == .song {
            if let original { try require((1...maxSourcePV).contains(original), "曲号 \(original) 用不了") }
            try require(AndroidNumbers.matchesSong(id, pack: pack, original: original), "\(id) 与登记的原曲号不符")
            if let expected = AndroidNumbers.fixed[id] {
                try require(expected == slot, "\(id) 固定为 \(expected) 号")
            } else {
                try require(!AndroidNumbers.unavailable.contains(slot), "\(id) 占用了保留号 \(slot)")
            }
        }
        if pool == .item {
            guard let type = try AndroidItemKind(rawValue: row["kind"].text) else {
                throw ModKitError("\(id) 的发型或配饰类型不明")
            }
            kind = type
        } else {
            kind = nil
        }
    }

    var doc: JSON {
        var fields: [(String,JSON)] = [
            ("id", .string(id)), ("pack", .string(pack)), ("original", original.map(JSON.int) ?? .null),
            ("slot", .int(slot)),
        ]
        if let kind { fields.append(("kind", .string(kind.rawValue))) }
        return .object(fields)
    }
}
