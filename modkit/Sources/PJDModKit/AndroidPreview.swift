import Foundation

// 预览和应用从同一份有序清单出发。转换输入包括生效顺序、底、内核版本和实际分配结果。
struct AndroidPreview {
    let library: DeviceLibrary, plan: AndroidSongPlan, active: [JSON], key: String
    let prior: JSON?
    let plans: AndroidPlans
    let selection: AndroidSelection

    init(_ library: DeviceLibrary) throws {
        self.library = library
        let current = library.root.appendingPathComponent("current")
        let failed = library.root.appendingPathComponent("boot-error.txt")
        prior = try !exists(failed) && exists(current) ? JSON.read(current.path) : nil
        let base = library.base
        plans = try library.plans()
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

    func materialize(_ sources: AndroidSources, update: inout DeviceUpdate) throws -> DeviceLibrary {
        let store = library.root.appendingPathComponent("cache/" + key)
        if !exists(store) {
            let work = update.work.appendingPathComponent("assembled")
            try FileManager.default.createDirectory(at: work, withIntermediateDirectories: true)
            let generated = DeviceLibrary(root: work, base: library.base, catalog: library.catalog)
            try generated.convert(sources.packs, ledger: plan.ledger)
            try AndroidWork.check()
            try update.move(work, to: "cache/" + key)
        }
        return DeviceLibrary(root: store, base: library.base, catalog: library.catalog)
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
