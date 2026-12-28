import Foundation

// 预览和应用从同一份有序清单出发。转换输入包括生效顺序、底、内核版本和实际分配结果。
struct AndroidPreview {
    let library: DeviceLibrary, plan: AndroidSongPlan, active: [JSON], key: String
    let prior: JSON?
    let plans: AndroidPlans
    let selection: AndroidSelection
    private let originals: [JSON]

    init(_ library: DeviceLibrary, restoring: [JSON]? = nil) throws {
        self.library = library
        let current = library.root.appendingPathComponent("current")
        let failed = library.root.appendingPathComponent("boot-error.txt")
        prior = !exists(failed) && exists(current) ? try? JSON.read(current.path) : nil
        let base = library.base
        plans = try library.plans()
        let rows = try restoring ?? library.orderedPackages(plans)
        plan = try AndroidSongPlan(library: library, previous: library.ledger(), packs: rows,
                                   storage: AndroidStorage(library), recycle: restoring == nil)
        selection = try AndroidSelection(plan, library: library)
        active = try selection.packs.filter { try $0["enabled"].boolean && $0.get("reason") == nil }
        let participating = try Set(active.map { try $0["id"].text })
        originals = try rows.filter { try participating.contains($0["id"].text) }
        let inputs: [JSON] = try active.map { pack in
            let selected: [JSON] = try pack["songs"].items.compactMap { song in
                guard try song["status"].text == "ok" else { return nil }
                return try .array([song["id"], song["slot"]])
            }
            var entry = try [pack["id"], pack["input"], JSON.array(selected)]
            for field in ["costumes", "items"] {
                let assigned: [JSON] = try (pack.get(field)?.items ?? []).compactMap { row in
                    guard let number = row.get("id") else { return nil }
                    return try .array([row["source"], number, row.get("cos") ?? .null])
                }
                if !assigned.isEmpty { entry.append([field: .array(assigned)]) }
            }
            return .array(entry)
        }
        // 动态库用自己编入的版本。独立测试没有该符号值，使用造底时的内核摘要。
        let kit = try library.kernelVersion.map(JSON.string) ?? base.doc["kit"]
        var stamp: JSON = ["base": .string(library.catalog.manifest), "kit": kit, "inputs": .array(inputs)]
        if library.sceneLimits != SceneLimits() {
            stamp = try stamp.merging(["limits": library.sceneLimits.doc])
        }
        if let limits = library.movieLimits.doc {
            stamp = try stamp.merging(["movieLimits": limits])
        }
        key = try fingerprint(stamp)
    }

    var pending: Bool {
        if let prior { return prior.get("cache")?.pythonString != key }
        return !active.isEmpty
    }

    func sources() throws -> AndroidSources {
        for row in plan.packs where row.get("input") == nil {
            if try row["enabled"].boolean { throw ModKitError(try row["reason"].text) }
        }
        return try AndroidSources(active, library: library)
    }

    func materialize(_ sources: AndroidSources, mounted: [String],
                     update: inout DeviceUpdate) throws -> (DeviceLibrary, [JSON]) {
        let store = library.root.appendingPathComponent("cache/" + key)
        let ids = sources.packs.map(\.input.id)
        if exists(store) {
            if !cacheDamaged(), let cached = try? AndroidCache(store, ids: ids) {
                return (DeviceLibrary(root: store, base: library.base, catalog: library.catalog), cached.converted)
            }
            try AndroidWork.check()
            try require(mounted.isEmpty, "转换文件不完整，请退出游戏再重新应用")
        }
        let work = update.work.appendingPathComponent("assembled")
        try FileManager.default.createDirectory(at: work, withIntermediateDirectories: true)
        let generated = DeviceLibrary(root: work, base: library.base, catalog: library.catalog)
        try generated.convert(sources, ledger: plan.ledger, reuse: SceneReuse(self))
        let rows = try AndroidCache.save(generated, packs: originals)
        try AndroidWork.check()
        let staged = try update.move(work, to: "cache/" + key)
        return (DeviceLibrary(root: staged, base: library.base, catalog: library.catalog), rows)
    }

    // 上次结果直接引用转换缓存。缺件时在暂存重新生成，不在原目录边读边修。
    private func cacheDamaged() -> Bool {
        guard prior?.get("cache")?.pythonString == key,
              let path = try? prior?["result"].text,
              let doc = try? JSON.read(checkedFile(library.root.path, path)),
              let files = try? doc["files"].pairs else { return false }
        for (name, size) in files where name.hasPrefix("../../cache/\(key)/") {
            guard let expected = try? size.integer,
                  let stored = try? checkedFile(library.root.path, String(name.dropFirst(6))),
                  validResultFile(stored, expected: expected) else { return true }
        }
        return false
    }

    func reported() throws -> [JSON] {
        guard !pending, let messages = prior?.get("messages") else { return selection.packs }
        return try selection.packs.map { pack in
            guard let items = messages.get(try pack["id"].text) else { return pack }
            return try pack.merging(["notes": .array((pack.get("notes")?.items ?? []) + items.items)])
        }
    }
}
