import Foundation

// 预览和应用从同一份有序清单出发。转换输入包括生效顺序、底、内核版本和实际分配结果。
struct AndroidPreview {
    let library: DeviceLibrary, plan: AndroidSongPlan, active: [JSON], key: String
    let prior: JSON?
    let plans: AndroidPlans
    let selection: AndroidSelection

    init(_ library: DeviceLibrary, unavailable: Set<String> = []) throws {
        self.library = library
        let current = library.root.appendingPathComponent("current")
        let failed = library.root.appendingPathComponent("boot-error.txt")
        prior = !exists(failed) && exists(current) ? try? JSON.read(current.path) : nil
        let base = library.base
        var state = try library.plans()
        if !unavailable.isEmpty {
            try state.set(disabled: state.disabled.union(unavailable), order: state.order)
        }
        plans = state
        plan = try AndroidSongPlan(base: base, previous: library.ledger(), packs: library.orderedPackages(plans))
        selection = try AndroidSelection(plan, library: library)
        active = try selection.packs.filter { try $0["enabled"].boolean && $0.get("reason") == nil }
        let inputs: [JSON] = try active.map { pack in
            let selected: [JSON] = try pack["songs"].items.compactMap { song in
                guard try song["status"].text == "ok" else { return nil }
                return try .array([song["id"], song["slot"]])
            }
            return try .array([pack["id"], pack["input"], .array(selected)])
        }
        // 动态库用自己编入的版本。独立测试没有该符号值，使用造底时的内核摘要。
        let kit = try library.kernelVersion.map(JSON.string) ?? base.doc["kit"]
        key = try fingerprint(["base": .string(library.catalog.manifest), "kit": kit,
                               "inputs": .array(inputs)])
    }

    var pending: Bool {
        if let prior { return prior.get("cache")?.pythonString != key }
        return !active.isEmpty
    }

    func sources() throws -> AndroidSources {
        try AndroidSources(active, library: library)
    }

    func materialize(_ sources: AndroidSources, mounted: [String], update: inout DeviceUpdate) throws -> DeviceLibrary {
        var store = library.root.appendingPathComponent("cache/" + key)
        let damaged = try cacheDamaged()
        if damaged { try require(mounted.isEmpty, "转换文件不完整，请退出游戏再重新应用") }
        if !exists(store) || damaged {
            let work = update.work.appendingPathComponent("assembled")
            try FileManager.default.createDirectory(at: work, withIntermediateDirectories: true)
            let generated = DeviceLibrary(root: work, base: library.base, catalog: library.catalog)
            try generated.convert(sources.packs, ledger: plan.ledger)
            try AndroidWork.check()
            store = try update.move(work, to: "cache/" + key)
        }
        return DeviceLibrary(root: store, base: library.base, catalog: library.catalog)
    }

    // 上次结果直接引用转换缓存。缺件时在暂存重新生成，不在原目录边读边修。
    private func cacheDamaged() throws -> Bool {
        guard prior?.get("cache")?.pythonString == key,
              let path = try? prior?["result"].text,
              let doc = try? JSON.read(checkedFile(library.root.path, path)),
              let files = try? doc["files"].pairs else { return false }
        for (name, size) in files where name.hasPrefix("../../cache/\(key)/") {
            let stored = try checkedFile(library.root.path, String(name.dropFirst(6)))
            if try !validResultFile(stored, expected: size.integer) { return true }
        }
        return false
    }

    func rows(in cache: DeviceLibrary) throws -> [JSON] {
        let docs = try Dictionary(uniqueKeysWithValues: cache.packages().map { (try $0["id"].text, $0) })
        return try active.compactMap { docs[try $0["id"].text] }
    }

    func reported() throws -> [JSON] {
        guard !pending, let messages = prior?.get("messages") else { return selection.packs }
        return try selection.packs.map { pack in
            guard let items = messages.get(try pack["id"].text) else { return pack }
            return try pack.merging(["notes": .array((pack.get("notes")?.items ?? []) + items.items)])
        }
    }
}
