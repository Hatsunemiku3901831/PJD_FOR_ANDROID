import Foundation

// T13–T16。只给这次有效的歌发号。包内的原号按数值排，先后次序不取决于包名字典或登记文件。
extension AndroidLedger {
    package mutating func numberSongs(_ candidates: [AndroidNumber], occupied: Set<Int>,
                                      songMax: Int, artSpace: Int) throws -> AndroidNumberResult {
        var owners = Set<String>()
        let priority = candidates.compactMap { owners.insert($0.pack).inserted ? $0.pack : nil }
        let groups = Dictionary(grouping: candidates, by: \.pack)
        let sorted = priority.flatMap { groups[$0]!.sorted { $0.original < $1.original } }
        var result = AndroidNumberResult(remaining: max(0, artSpace))
        let selected = try AndroidNumbers.song.admit(sorted, result: &result)
        let previous = records[.song, default: []].filter { row in
            guard let original = row.original else { return true }
            return original > songMax || occupied.contains(original)
        }
        let allocation = originalNumbers(selected.map { ($0.id, $0.original) }, reserved: occupied,
                                         maximum: songMax, previous: Dictionary(uniqueKeysWithValues: previous.map { ($0.id, $0.slot) }))
        result.assigned = allocation.assigned
        var kept = previous.filter { allocation.ledger[$0.id] == $0.slot }
        let retained = Set(kept.map(\.id))
        for song in selected {
            if let slot = allocation.ledger[song.id], !retained.contains(song.id) {
                kept.append(AndroidRegistration(song, slot: slot))
            } else if result.assigned[song.id] == nil {
                result.deferred.append(song.id)
                result.notices[song.id] = AndroidNumbers.song.full
            }
        }
        records[.song] = kept
        return result
    }
}

// 列表、试合并与应用都按同一份登记和生效的包顺序计算。预览不写盘。
struct AndroidSongPlan {
    let ledger: AndroidLedger
    let numbers: AndroidNumberResult
    let packs: [JSON]

    init(library: DeviceLibrary, previous: AndroidLedger, packs: [JSON], storage: AndroidStorage,
         recycle: Bool = true) throws {
        let base = library.base
        var ledger = previous
        let occupied = Set(try base.doc["occupied"].items.map { try $0.integer })
        let packs = try voiceSelection(packs.map(library.withSongMedia), occupied: occupied, storage: storage)
        var candidates = [AndroidNumber](), installed = Set<String>()
        // S06、S08。按原号选完整的一首，再给入选者发号。不同的包可能有同一个 Eden 歌曲身份。
        var winners = [Int: (pack: String, title: String)]()
        for pack in packs {
            let owner = try pack["id"].text
            installed.insert(owner)
            guard try pack["enabled"].boolean else { continue }
            for row in try pack["songs"].items where try row["status"].text == "ok" {
                let pv = try row["original"].integer
                guard winners[pv] == nil else { continue }
                winners[pv] = try (owner, displayName(pack))
                candidates.append(try AndroidNumber(id: row["id"].text, pack: owner, original: pv))
            }
        }
        let result = try ledger.numberSongs(candidates, occupied: occupied, songMax: base.doc["songMax"].integer,
                                            artSpace: base.doc["artSpace"].integer)
        let selected = try ledger.numberCostumes(packs, library: library, installed: installed, recycle: recycle)
        self.ledger = ledger
        numbers = result
        self.packs = try resourceNotices(selected).map { pack in
            let owner = try pack["id"].text, enabled = try pack["enabled"].boolean
            let rows = try pack["songs"].items.map { row -> JSON in
                guard enabled, try row["status"].text == "ok" else { return try row.merging(["slot": .null]) }
                if let winner = winners[try row["original"].integer], winner.pack != owner {
                    return try row.merging(["status": .string("covered"), "slot": .null, "winner": .string(winner.pack),
                                            "reason": .string("被《\(winner.title)》盖住，拖到它上面才生效")])
                }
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
