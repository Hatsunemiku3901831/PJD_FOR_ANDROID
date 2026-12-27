import Foundation

// 导入只收原件和目录清单。同源的各份报告各自保留，包身份相同则只发布最后成功的版本。
struct AndroidIntake {
    let library: DeviceLibrary
    var packs: [JSON], ledger: AndroidLedger
    var notes = [String](), reports = [JSON]()
    var facts: DeviceFacts?
    private var changes = [String: (payload: URL, index: Int)]()

    init(_ library: DeviceLibrary) throws {
        self.library = library
        packs = try library.orderedPackages()
        ledger = try library.ledger()
    }

    mutating func accept(_ input: AndroidInput, original: AndroidOriginals, payload: URL, supplied: JSON?, imported: String,
                         folder: String, origin: JSON, omitted: [String], nested: Bool, step: DeviceStep) throws {
        let songs = try input.songRows { try step("转制", $0, input.tracks.count, 0) }
        let files = input.files
        let depot = try facts ?? DeviceFacts(library.base.files)
        facts = depot
        let assigned = try assignedFiles(input, songs: songs, facts: SceneFacts(library.base.files, depot))
        let parts = try previewParts(files, facts: depot, resources: true, assigned: assigned.paths, step: step)
        let haveParts = try !parts["resources"].items.isEmpty || ["costumes", "items"].contains { key in
            try parts[key].items.contains { try $0["status"].text == "ok" }
        }
        let viable = try songs.contains { try $0["status"].text == "ok" }
        let scene = assigned.scene
        if !haveParts && !viable && !scene && nested {
            notes.append("找到了里面的包，已跳过外层空目录 \(folder)")
            return
        }
        let old = try packs.firstIndex { try $0["id"].text == input.id }
        let enabled = try old.map { try packs[$0]["enabled"].boolean } ?? input.roots.enabled
        var messages = try packNotes(input.folder, input.config) + input.roots.notes + files.notes + parts["notes"].strings
        if input.unnamed { messages.append("这个包没有写名字，换了文件名再导入会当成另一个包") }
        if !enabled && old == nil { messages.append("已导入，暂未启用") }
        for path in omitted where path.lowercased().hasSuffix(".dll") {
            let name = (path as NSString).lastPathComponent
            if !messages.contains(where: { $0.contains(name) }) {
                messages.append("PC 插件 \(name) 不会运行，靠它的效果会没有")
            }
        }
        let info: JSON = [
            "format": .string("pjdfa-pack/1"), "id": .string(input.id),
            "name": .string(files.title), "author": .string(input.config.get("author")?.pythonString ?? ""),
            "version": .string(input.config.get("version")?.pythonString ?? ""), "folder": .string(folder),
            "input": .string(original.hash), "bytes": .int(original.bytes), "source": origin,
            "imported": .string(imported), "songs": .array(songs), "scene": .bool(scene),
            "notes": .strings(messages), "omitted": .strings(omitted),
        ]
        let metadata = try androidMetadata(input.folder, supplied: supplied)
        var doc = try parts.merging(info).merging(metadata).merging(["kit": library.base.doc["kit"]])
        if !haveParts && !viable && !scene {
            let why = !songs.isEmpty ? "没有合格的歌曲" : files.costumes ? "没有合格的衣装" : "没有可以使用的文件"
            doc = try doc.merging(["reason": .string(why)])
        }
        let row = try doc.merging(["enabled": .bool(enabled)])
        var next = packs
        if let old { next[old] = row } else { next.append(row) }
        let plan = try AndroidSongPlan(base: library.base, previous: ledger, packs: next)
        let selected = plan.packs[old ?? packs.count]
        let result = try selected.merging(["result": .string(old == nil ? "imported" : "updated")])
        changes[input.id] = (payload, reports.count)
        reports.append(result)
        packs = next
        ledger = plan.ledger
        try step("入库", changes.count, changes.count, 0)
    }

    mutating func publish() throws {
        guard !changes.isEmpty else { return }
        let plan = try AndroidSongPlan(base: library.base, previous: ledger, packs: packs)
        try updateReports(plan)
        try library.edit { update in
            var disabled = Set<String>(), order = [String]()
            for row in packs {
                let id = try row["id"].text
                order.append(id)
                if try !row["enabled"].boolean { disabled.insert(id) }
                guard let change = changes[id] else { continue }
                let contents = try "files/" + row["input"].text
                try update.remove(contents)
                try update.move(change.payload, to: contents)
                let doc = try JSON.object(row.pairs.filter { $0.0 != "enabled" })
                try update.save(doc, as: "Packs/\(id)/pack.json")
            }
            try ledger.save(to: &update)
            try update.saveMods(disabled: disabled, order: order)
        }
    }

    private mutating func updateReports(_ plan: AndroidSongPlan) throws {
        let last = try Dictionary(uniqueKeysWithValues: plan.packs.map { (try $0["id"].text, $0) })
        for i in reports.indices where try reports[i]["result"].text != "rejected" {
            let id = try reports[i]["id"].text
            let rows = try reports[i]["songs"].items
            let final: [JSON]
            if changes[id]?.index == i {
                let current = try last[id]!["songs"].items
                final = try zip(rows, current).map { prior, row in
                    if let message = prior.get("notice"), try row["status"].text == "ok",
                       try row["slot"].matches(prior["slot"]) {
                        return try row.merging(["notice": message])
                    }
                    return row
                }
            } else {
                final = try rows.map { row in
                    try row["status"].text == "ok"
                        ? row.merging(["status": .string("replaced"), "slot": .null, "reason": .string("已由后面的同一包更新")])
                        : row
                }
            }
            reports[i] = try reports[i].merging(["songs": .array(final)])
        }
    }
}
