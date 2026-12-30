import Foundation

// 管理器只接收逐项说明，不随 Binder 传整份谱面、寻音和转换记录。
extension AndroidPreview {
    func managerList(_ list: JSON, available: Int) throws -> JSON {
        let pv = try list["pv"], packs = try list["packs"].items
        var covers = [Int: String]()
        for song in try library.enabledSongs(active) {
            if let owner = try song.get("rewrite")?.text, try song["status"].text == "ok" {
                covers[try song["original"].integer] = owner
            }
        }
        let songMax = try library.base.doc["songMax"].integer
        let rows = try packs.map { try managerPack($0, pv: pv, covers: covers, songMax: songMax) }
        let waiting = try rows.flatMap { pack in
            try pack["songs"].items.filter { try $0["status"].text == "deferred" }.map { try "《\($0["title"].text)》" }
        }
        let used = try active.reduce(0) { count, pack in
            try count + (pack.get("costumes")?.items.filter { $0.get("id") != nil }.count ?? 0)
        }
        let capacity = try AndroidNumbers.module.order(occupied: library.catalog.facts().modules).count
        let remaining: JSON = ["songs": .int(plan.numbers.remaining), "costumes": .int(capacity - used),
                               "bytes": .int(available)]
        let warning = "封面图集满了，\(waiting.joined(separator: "、")) 暂未加入。"
        return try list.merging(["packs": .array(rows), "preparing": .bool(false), "remaining": remaining,
                                 "enabledCount": .int(rows.filter { $0.get("enabled")?.isTrue == true }.count),
                                 "warning": waiting.isEmpty ? .null : .string(warning)])
    }
}

private func managerPack(_ pack: JSON, pv: JSON, covers: [Int: String], songMax: Int) throws -> JSON {
    let enabled = try pack["enabled"].boolean, id = try pack["id"].text
    var groups = [(String, JSON)](), labels = [String](), counts = [String: Int]()
    var scenes = [JSON]()
    for (key, label) in [("songs", "song"), ("costumes", "costume"), ("items", "costume"), ("resources", "resource")] {
        var parts = [JSON]()
        for row in try pack.get(key)?.items ?? [] {
            var status = try row.get("status")?.text ?? "ok"
            if status != "rejected" && !enabled { status = "off" }
            let number = row.get("original") ?? row.get("source") ?? .null
            var title = try row.get("title")?.text ?? row.get("path")?.text ?? ""
            if title.isEmpty { title = "原号 " + number.pythonString }
            var notes = try row.get("notes")?.strings ?? []
            if let notice = try row.get("notice")?.text { notes.append(notice) }
            var reason = row.get("reason") ?? .null
            if key == "songs" {
                if case .int(let slot) = row.get("slot"), case .int(let original) = number, slot != original {
                    reason = .string(original > songMax ? "\(original) 超过曲号上限 \(songMax)" : "\(original) 是原版占用的曲号")
                }
                if status == "unbacked" { status = try covers[number.integer] == id ? "ok" : "rejected" }
                if status == "ok", let song = try row.get("id")?.text, let background = pv.get(song) {
                    notes += try background["notes"].strings
                    if try background["shown"].text == "3d" {
                        scenes.append(["title": .string(title), "status": .string(status), "original": number])
                    }
                }
            }
            let slot = key == "songs" ? row.get("slot") : key == "resources" ? nil : row.get("id")
            parts.append(["title": .string(title), "status": .string(status), "original": number,
                          "slot": slot ?? .null, "winner": row.get("winner") ?? .null,
                          "reason": reason,
                          "notice": notes.isEmpty ? .null : .string(notes.joined(separator: "；"))])
            counts[status, default: 0] += 1
        }
        if key == "resources" {
            for skip in try pack.get("skipped")?.items ?? [] {
                for path in try skip["paths"].strings {
                    parts.append(try ["title": .string(path), "status": .string("rejected"), "reason": skip["reason"]])
                    counts["rejected", default: 0] += 1
                }
            }
        }
        if !parts.isEmpty && !labels.contains(label) { labels.append(label) }
        groups.append((key, .array(parts)))
    }
    if scenes.isEmpty && pack.get("scene")?.isTrue == true {
        scenes.append(["title": .string("场景素材"), "status": .string(enabled ? "ok" : "off")])
    }
    if !scenes.isEmpty { labels.append("scene") }
    let summary = [("deferred", "项待用"), ("covered", "项被盖住"), ("rejected", "项未收下")]
        .compactMap { key, message in counts[key].map { "\($0) " + message } }.joined(separator: "、")
    let brief: JSON = try [
        "id": .string(id), "name": .string(displayName(pack)), "enabled": .bool(enabled),
        "author": pack.get("author") ?? .string(""), "version": pack.get("version") ?? .string(""),
        "bytes": pack.get("bytes") ?? .int(0), "source": pack.get("source") ?? [:],
        "description": pack.get("description") ?? .string(""), "notes": pack.get("notes") ?? .array([]),
        "summary": pack.get("reason") ?? pack.get("kind") ?? .string(summary),
        "labels": .strings(labels), "scenes": .array(scenes),
    ]
    return try brief.merging(.object(groups))
}
