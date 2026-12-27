import Foundation

// 同一来源里的包要按原顺序分号、试合并。后面的包读前面暂存的结果，正式库在最后一次 edit 之前不动。
struct AndroidBatch {
    let root: URL, work: URL
    var packs: [JSON]
    var ledger: AndroidLedger
    var costumes: JSON?
    private(set) var sources = [String:URL]()
    private var parts = [String:URL]()
    private var prepared = [(doc: JSON, old: JSON?, costumes: JSON?, work: URL)]()

    init(_ library: DeviceLibrary, work: URL) throws {
        root = library.root
        self.work = work
        packs = try library.packages()
        ledger = try library.ledger()
    }

    func part(_ key: String, id: String) -> URL {
        let folder = parts[id]?.appendingPathComponent(key) ?? root.appendingPathComponent("ready/\(key)/\(id)")
        return folder.appendingPathComponent("part.json")
    }

    mutating func stage(_ doc: JSON, old: JSON?, ledger: AndroidLedger, costumes: JSON?, work: URL,
                        sources: [String:URL]) throws {
        let id = try doc["id"].text
        let row = try doc.merging(["enabled": .bool(true)])
        self.ledger = ledger
        if let costumes { self.costumes = costumes }
        if let i = try packs.firstIndex(where: { try $0["id"].text == id }) {
            packs[i] = row
        } else {
            packs.append(row)
            try packs.sort { try $0["id"].text.utf8.lexicographicallyPrecedes($1["id"].text.utf8) }
        }
        self.sources.merge(sources) { _, new in new }
        parts[id] = work
        prepared.append((doc, old, costumes, work))
    }

    func publish(_ library: DeviceLibrary) throws {
        if prepared.isEmpty { return }
        try library.edit { update in
            try ledger.save(to: &update)
            for pack in prepared {
                try library.store(pack.doc, replacing: pack.old, costumes: pack.costumes,
                                  work: pack.work, update: &update)
            }
        }
    }
}
