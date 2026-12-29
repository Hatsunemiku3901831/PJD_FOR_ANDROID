import Foundation

// 导入只收原件和目录清单。同源的各份报告各自保留，包身份相同则只发布最后成功的版本。
struct AndroidIntake {
    let library: DeviceLibrary
    var hashes = [String: [String]]()
    var packs: [JSON], ledger: AndroidLedger
    var notes = [String](), reports = [JSON]()
    var storage: AndroidStorage
    private var changes = [String: (sources: Set<String>, index: Int)]()

    init(_ library: DeviceLibrary) throws {
        self.library = library
        storage = AndroidStorage(library)
        packs = try library.orderedPackages()
        ledger = try library.ledger()
    }

    mutating func accept(_ input: AndroidInput, choice: AndroidChoice, item: AndroidSubmission, replay: Int?,
                         supplied: JSON?, imported: String, folder: String, origin: JSON, step: DeviceStep) throws {
        let songs = try input.songRows { try step("转制", $0, input.tracks.count, 0) }
        let files = input.files
        let parts = try library.inspectParts(input, songs: songs, facts: library.catalog.facts(), step: step)
        if parts.get("reason") != nil && item.nested && parts.get("audio") == nil && parts.get("movies") == nil
            && !songs.contains(where: { $0.get("voice") != nil }) {
            notes.append("找到了里面的包，已跳过外层空目录 \(folder)")
            return
        }
        let old = choice.old, original = choice.original
        let omitted = item.original.omitted
        let enabled = try old.map { try packs[$0]["enabled"].boolean } ?? input.roots.enabled
        var messages = try packNotes(input, omitted: omitted, view: choice.view)
        messages += try input.roots.notes + files.notes + input.notes + parts["notes"].strings
        if input.unnamed { messages.append("这个包没有写名字，换了文件名再导入会当成另一个包") }
        if !enabled && old == nil { messages.append("已导入，暂未启用") }
        if replay == nil, let old {
            messages += try choice.messages(packs[old], title: files.title, enabled: enabled,
                                             songs: songs, audio: AudioLibrary(packs))
        }
        let info: JSON = [
            "format": .string("pjdfa-pack/1"), "id": .string(input.id),
            "name": .string(files.title), "author": .string(input.config.get("author")?.pythonString ?? ""),
            "version": .string(input.config.get("version")?.pythonString ?? ""), "folder": .string(folder),
            "input": .string(original.hash), "bytes": .int(original.bytes), "source": origin,
            "inputs": ["hashes": .strings(hashes[item.id]!), "accepted": .int(replay ?? item.number)],
            "imported": .string(imported), "songs": .array(songs), "base": .string(library.catalog.manifest),
            "notes": .strings(messages), "omitted": .strings(omitted),
        ]
        let metadata = try androidMetadata(input.folder, supplied: supplied, view: choice.view)
        let doc = try parts.merging(info).merging(metadata).merging(["kit": library.base.doc["kit"]])
        var row = try doc.merging(["enabled": .bool(enabled)])
        if case .string(let text) = input.config.get("description"), !text.isEmpty {
            row = try row.merging(["description": .string(text)])
        }
        if let rule = choice.rule { row = try row.merging(["updateRule": .string(rule)]) }
        // 重导不让中间版本参加选歌和发号。只有上一次最后收下的那份可以更新外部资料。
        if let replay {
            if replay == item.number, let old {
                row = try replayRecord(packs[old], refreshed: row)
                packs[old] = row
                changes[item.id] = ([], reports.count)
                try step("入库", changes.count, changes.count, 0)
            }
            reports.append(try row.merging(["result": .string("updated")]))
            return
        }
        var next = packs
        if let old { next[old] = row } else { next.append(row) }
        var reading = storage
        reading.staged[original.hash] = item.payload
        let plan = try AndroidSongPlan(library: library, previous: ledger, packs: next, storage: reading)
        let selected = plan.packs[old ?? packs.count]
        // 导入回执和清单保留衣装、发型、配饰的原号。运行号随列表和应用方案变化。
        let result = try selected.merging([
            "result": .string(old == nil ? "imported" : "updated"),
            "costumes": row["costumes"], "items": row["items"],
        ])
        storage = reading
        let sources = Set(choice.view.originals.map { $0.from ?? original.hash })
        changes[input.id] = (sources, reports.count)
        reports.append(result)
        packs = next
        ledger = plan.ledger
        try step("入库", changes.count, changes.count, 0)
    }

    // 同一归档里的别的包变了会改变整个归档的大小和摘要，不能因此改写本包。
    private func replayRecord(_ saved: JSON, refreshed: JSON) throws -> JSON {
        let old = try saved["source"], new = try refreshed["source"]
        let same = try old.get("name")?.matches(new.get("name") ?? .null) ?? old.matches(new)
        if try same && saved["base"].matches(refreshed["base"]) && saved["folder"].matches(refreshed["folder"]) {
            return saved
        }
        return try refreshed.merging(["input": saved["input"], "bytes": saved["bytes"]])
    }

    mutating func publish() throws {
        guard !changes.isEmpty else { return }
        // 导入期间短队列可以切换方案、排序或拨开关。用最后一次选择重算回执和登记。
        var plans = try library.plans()
        let rows = try Dictionary(uniqueKeysWithValues: packs.map { (try $0["id"].text, $0) })
        for row in packs {
            try plans.add(row["id"].text, enabled: row["enabled"].boolean)
        }
        packs = try plans.order.map { id in
            try rows[id]!.merging(["enabled": .bool(!plans.disabled.contains(id))])
        }
        let plan = try AndroidSongPlan(library: library, previous: ledger, packs: packs, storage: storage)
        try updateReports(plan)
        try library.edit { update in
            try publishFiles(&update)
            for row in packs {
                let id = try row["id"].text
                guard changes[id] != nil else { continue }
                let doc = try JSON.object(row.pairs.filter { $0.0 != "enabled" })
                update.titles[id] = try displayName(doc)
                try update.save(doc.withRecordDigest(), as: "Packs/\(id)/pack.json")
            }
            try plan.ledger.save(to: &update)
            try update.save(plans)
        }
    }

    private func publishFiles(_ update: inout DeviceUpdate) throws {
        for hash in Set(changes.values.flatMap(\.sources)).sorted() {
            guard let payload = storage.staged[hash] else { continue }
            let contents = "files/" + hash
            try update.originals(payload, to: contents)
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
                if last[id]?.get("reason") == nil, reports[i].get("reason") != nil {
                    reports[i] = try .object(reports[i].pairs.filter { $0.0 != "reason" })
                }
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
