import Foundation

// S09–S14。只在原歌的行上换展示内容。发号、场景归属和成绩仍由原包决定。
func voiceSelection(_ packs: [JSON], occupied: Set<Int>, storage: AndroidStorage) throws -> [JSON] {
    let files = try AudioLibrary(packs)
    var rows = try packs.map { try $0["songs"].items }
    var originals = [Int: Int](), covers = [Int: Int]()
    for (i, pack) in packs.enumerated() where try pack["enabled"].boolean {
        let id = try pack["id"].text
        for (j, song) in rows[i].enumerated() {
            let row = try files.resolve(song, owner: id)
            rows[i][j] = row
            guard case .int(let pv) = row.get("original") else { continue }
            switch try row["status"].text {
            case "ok" where originals[pv] == nil:
                originals[pv] = i
            case "unbacked" where originals[pv] == nil && covers[pv] == nil && row.get("audio") != nil:
                covers[pv] = i
            default: break
            }
        }
    }
    // 只有真正在用的翻唱才需打开两份登记，用本次歌词和原谱计算缺句提示。
    var opened = [Int: AndroidInput]()
    func input(_ index: Int) throws -> AndroidInput {
        if let existing = opened[index] { return existing }
        let doc = packs[index], view = try storage.load(doc["input"].text)
        let result = try AndroidInput(view, name: doc["name"].text, originals: view.folder, selected: rows[index])
        opened[index] = result
        return result
    }
    var participating = Set<String>()
    for (i, pack) in packs.enumerated() where try pack["enabled"].boolean {
        for row in rows[i] {
            guard case .int(let pv) = row.get("original"),
                  try row["status"].text == "ok" || (covers[pv] == i && originals[pv] != nil) else { continue }
            participating.insert(try pack["id"].text)
            for file in try row.get("audio")?.items ?? [] {
                if let provider = file.get("owner") { participating.insert(try provider.text) }
            }
        }
    }
    return try packs.enumerated().map { i, pack in
        guard try pack["enabled"].boolean else { return pack }
        let songs = try rows[i].map { row -> JSON in
            guard row.get("voice") != nil else { return row }
            let pv = try row["original"].integer
            if try row["status"].text == "unbacked" {
                let reason: String
                if let source = originals[pv] {
                    let winner = covers[pv] ?? source
                    if let error = row.get("audioError") {
                        reason = try error.text
                    } else if winner == i {
                        reason = try voiceNotice(pack, packs[source])
                    } else {
                        reason = try "翻唱被《\(displayName(packs[winner]))》盖住，拖到它上面才生效"
                        return try row.merging(["status": .string("covered"), "reason": .string(reason),
                                                "winner": packs[winner]["id"]])
                    }
                } else if occupied.contains(pv) {
                    reason = "没有自带谱，没有改动原版歌曲"
                } else {
                    reason = "没有自带谱。这是给别的歌用的翻唱，先导入原来的歌曲包"
                }
                return try row.merging(["reason": .string(reason)])
            }
            guard originals[pv] == i, let cover = covers[pv],
                  let other = try rows[cover].first(where: { try $0["original"].matches(row["original"]) }) else {
                return row
            }
            let note = try voiceNotice(packs[cover], pack)
            let source = try input(i), overlay = try input(cover)
            guard let item = source.tracks.first(where: { $0.pv == pv }),
                  let presentation = overlay.tracks.first(where: { $0.pv == pv }) else {
                throw ModKitError("原号 \(pv) 的翻唱或原歌登记已变化")
            }
            var fields = item.presented(by: presentation).song
            let picked = try PickedCharts(&fields, pv: pv, files: source.files, movie: false, out: nil)
            let changed = ["title", "needs", "officialAudio", "audio", "voiceNotes", "moviePaths", "movieStock"]
            let kept = try row.pairs.filter { !changed.contains($0.0) }
            let additions = try other.pairs.filter { changed.contains($0.0) }
            return try JSON.object(kept + additions).merging([
                "rewrite": packs[cover]["id"],
                "pv": AudioLibrary.background(row, presentation: other, first: [note], rewritten: picked.notes),
            ])
        }
        // P07。保留空包、坏歌包原有的原因。真正供给了媒体的包才参加本次应用和恢复。
        let live = try participating.contains(pack["id"].text)
        let projected = try live ? JSON.object(pack.pairs.filter { $0.0 != "reason" }) : pack
        return try projected.merging(["songs": .array(songs)])
    }
}

private func voiceNotice(_ cover: JSON, _ source: JSON) throws -> String {
    try "使用《\(displayName(cover))》的翻唱，保留《\(displayName(source))》的难度和成绩"
}
