import Foundation

// 同一来源里的包要按原顺序分号、试合并。后面的包读前面暂存的结果，正式库在最后一次 edit 之前不动。
struct AndroidBatch {
    let root: URL, work: URL
    var packs: [JSON]
    var ledger: AndroidLedger
    var costumes: JSON?
    private(set) var sources = [String:URL]()
    private var parts = [String:URL]()
    private var numbered = [JSON]()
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

    mutating func stage(_ doc: JSON, old: JSON?, plan: AndroidSongPlan, costumes: JSON?, work: URL,
                        sources: [String:URL]) throws {
        let id = try doc["id"].text
        let row = try doc.merging(["enabled": .bool(true)])
        ledger = plan.ledger
        numbered = plan.packs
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

    // 后进的包可能排在前面，收回本批已经发出的号。保留未换号的歌在本次导入得到的提示。
    func finalReports(_ reports: [JSON]) throws -> [JSON] {
        guard prepared.count > 1 else { return reports }
        let latest = try Dictionary(uniqueKeysWithValues: numbered.map { (try $0["id"].text, try $0["songs"].items) })
        return try reports.map { report in
            guard try report["result"].text != "rejected", let songs = latest[try report["id"].text] else {
                return report
            }
            var notices = [String: (slot: Int, message: JSON)]()
            for row in try report["songs"].items {
                if let notice = row.get("notice") { notices[try row["id"].text] = (try row["slot"].integer, notice) }
            }
            let final = try songs.map { row -> JSON in
                guard try row["status"].text == "ok", let prior = notices[try row["id"].text],
                      try row["slot"].integer == prior.slot else { return row }
                return try row.merging(["notice": prior.message])
            }
            return try report.merging(["songs": .array(final)])
        }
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
