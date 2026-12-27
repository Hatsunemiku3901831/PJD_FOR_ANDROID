import Foundation

// T13–T16。只给这次有效的歌发号。包内的原号按数值排，先后次序不取决于包名字典或登记文件。
extension AndroidLedger {
    mutating func numberSongs(_ candidates: [AndroidNumber], installed: Set<String>,
                              occupied: Set<Int>, artSpace: Int) throws -> AndroidNumberResult {
        var owners = Set<String>()
        let priority = candidates.compactMap { owners.insert($0.pack).inserted ? $0.pack : nil }
        let groups = Dictionary(grouping: candidates, by: \.pack)
        let sorted = priority.flatMap { groups[$0]!.sorted { $0.original < $1.original } }
        let fixed = sorted.filter { AndroidNumbers.eden[$0.original]?.id == $0.id }.count
        let order = AndroidNumbers.songOrder(occupied: occupied)
        return try assign(.song, order: order, candidates: sorted, installed: installed,
                          limit: max(0, artSpace - fixed))
    }
}

// 列表、试合并与应用都按同一份登记和生效的包顺序计算。预览不写盘。
struct AndroidSongPlan {
    let ledger: AndroidLedger
    let numbers: AndroidNumberResult
    let packs: [JSON]

    init(base: DeviceBase, previous: AndroidLedger, packs: [JSON]) throws {
        var ledger = previous
        var candidates = [AndroidNumber](), installed = Set<String>()
        for pack in packs {
            let owner = try pack["id"].text
            installed.insert(owner)
            guard try pack["enabled"].boolean else { continue }
            let songs = try pack["songs"].items.filter { try $0["status"].text == "ok" }
            candidates += try songs.map { try AndroidNumber(id: $0["id"].text, pack: owner, original: $0["original"].integer) }
        }
        let occupied = Set(try base.doc["occupied"].items.map { try $0.integer })
        let result = try ledger.numberSongs(candidates, installed: installed, occupied: occupied,
                                            artSpace: base.doc["artSpace"].integer)
        self.ledger = ledger
        numbers = result
        self.packs = try packs.map { pack in
            let rows = try pack["songs"].items.map { row -> JSON in
                guard try row["status"].text == "ok" else { return try row.merging(["slot": .null]) }
                let id = try row["id"].text
                if let reason = result.invalid[id] {
                    return try row.merging(["status": .string("rejected"), "reason": .string(reason), "slot": .null])
                }
                if let slot = result.assigned[id] {
                    var active = try row.merging(["slot": .int(slot)])
                    if let notice = result.notices[id] { active = try active.merging(["notice": .string(notice)]) }
                    return active
                }
                if let reason = result.notices[id] {
                    return try row.merging(["status": .string("deferred"), "reason": .string(reason), "slot": .null])
                }
                return try row.merging(["slot": .null])
            }
            return try pack.merging(["songs": .array(rows)])
        }
    }
}
