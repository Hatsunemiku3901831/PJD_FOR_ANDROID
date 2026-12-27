import Foundation

// 导入只收原件和目录清单。同源的各份报告各自保留，包身份相同则只发布最后成功的版本。
struct AndroidIntake {
    let library: DeviceLibrary
    private let installed: [JSON]
    var packs: [JSON], ledger: AndroidLedger
    var notes = [String](), reports = [JSON]()
    var facts: DeviceFacts?
    var storage: AndroidStorage
    private var changes = [String: (sources: Set<String>, index: Int)]()

    init(_ library: DeviceLibrary) throws {
        self.library = library
        storage = AndroidStorage(library)
        installed = try library.orderedPackages()
        packs = installed
        ledger = try library.ledger()
    }

    mutating func accept(_ input: AndroidInput, choice: AndroidChoice, payload: URL, supplied: JSON?, imported: String,
                         folder: String, origin: JSON, omitted: [String], nested: Bool, step: DeviceStep) throws {
        let songs = try input.songRows { try step("转制", $0, input.tracks.count, 0) }
        let files = input.files
        let depot = try facts ?? DeviceFacts(library.base.files)
        facts = depot
        let parts = try library.inspectParts(input, songs: songs, facts: depot, step: step)
        if parts.get("reason") != nil && nested {
            notes.append("找到了里面的包，已跳过外层空目录 \(folder)")
            return
        }
        let old = choice.old, original = choice.original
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
        if let old {
            messages += try choice.messages(packs[old], title: files.title, enabled: enabled, songs: songs)
        }
        let info: JSON = [
            "format": .string("pjdfa-pack/1"), "id": .string(input.id),
            "name": .string(files.title), "author": .string(input.config.get("author")?.pythonString ?? ""),
            "version": .string(input.config.get("version")?.pythonString ?? ""), "folder": .string(folder),
            "input": .string(original.hash), "bytes": .int(original.bytes), "source": origin,
            "imported": .string(imported), "songs": .array(songs), "base": .string(library.catalog.manifest),
            "notes": .strings(messages), "omitted": .strings(omitted),
        ]
        let metadata = try androidMetadata(input.folder, supplied: supplied, view: choice.view)
        let doc = try parts.merging(info).merging(metadata).merging(["kit": library.base.doc["kit"]])
        var row = try doc.merging(["enabled": .bool(enabled)])
        if let rule = choice.rule { row = try row.merging(["updateRule": .string(rule)]) }
        let kept = try repeatedVersion(choice, row: row)
        if let kept { row = kept }
        var next = packs
        if let old { next[old] = row } else { next.append(row) }
        let plan = try AndroidSongPlan(base: library.base, previous: ledger, packs: next)
        let selected = plan.packs[old ?? packs.count]
        let result = try selected.merging(["result": .string(old == nil ? "imported" : "updated")])
        var sources = Set<String>()
        if try row["input"].text == original.hash {
            storage.staged[original.hash] = payload
            sources = Set(choice.view.originals.map { $0.from ?? original.hash })
        }
        changes[input.id] = (sources, reports.count)
        reports.append(result)
        packs = next
        ledger = plan.ledger
        try step("入库", changes.count, changes.count, 0)
    }

    // 01 和 02 属于同一包时，02 应与整批导入前的最终记录比。中途生成的相同内容不另存一份。
    private func repeatedVersion(_ choice: AndroidChoice, row: JSON) throws -> JSON? {
        guard let old = choice.old, installed.indices.contains(old) else { return nil }
        let previous = installed[old]
        for key in ["source", "base", "folder"] where try !previous[key].matches(row[key]) { return nil }
        let hash = try previous["input"].text
        if hash == choice.original.hash { return previous }
        guard choice.rule != nil, changes[try row["id"].text] != nil else { return nil }
        let prior = try AndroidStorage(library).load(hash)
        return try choice.view.sameContents(as: prior) ? previous : nil
    }

    mutating func publish() throws {
        guard !changes.isEmpty else { return }
        let plan = try AndroidSongPlan(base: library.base, previous: ledger, packs: packs)
        try updateReports(plan)
        var plans = try library.plans()
        try library.edit { update in
            try publishFiles(&update)
            for row in packs {
                let id = try row["id"].text
                guard changes[id] != nil else { continue }
                try plans.add(id, enabled: row["enabled"].boolean)
                let doc = try JSON.object(row.pairs.filter { $0.0 != "enabled" })
                try update.save(doc, as: "Packs/\(id)/pack.json")
            }
            try ledger.save(to: &update)
            try update.save(plans.doc, as: "mods.json")
        }
    }

    private func publishFiles(_ update: inout DeviceUpdate) throws {
        for hash in Set(changes.values.flatMap(\.sources)).sorted() {
            guard let payload = storage.staged[hash] else { continue }
            let contents = "files/" + hash
            try update.remove(contents)
            try update.move(payload, to: contents)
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
