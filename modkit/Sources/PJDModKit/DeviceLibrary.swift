#if canImport(Android)
import Android
#endif
import Foundation

public struct DeviceLibrary {
    let root: URL
    let base: DeviceBase
    let catalog: DeviceCatalog
    package var kernelVersion: String?
    package var sceneLimits = SceneLimits()
    package var movieLimits = MovieLimits()
}

extension DeviceLibrary {
    public init(mods: URL, base: URL) throws {
        try AndroidDisk.ready(mods)
        _ = try AndroidDisk.library(mods)
        let tables = try DeviceBase(base)
        #if DEBUG
        if let fixture = try androidWorkFixture(tables) {
            self.init(root: mods, base: tables, catalog: fixture)
            return
        }
        #endif
        try self.init(root: mods, base: tables, catalog: DeviceCatalog(tables))
    }

    public static func removeUnusedLayers(mods: URL, mounted: [String]) throws {
        try AndroidDisk.ready(mods)
        _ = try AndroidDisk.library(mods)
        let applied = mods.appendingPathComponent("applied")
        guard !exists(mods.appendingPathComponent("boot-error.txt")), exists(applied) else { return }
        let file = mods.appendingPathComponent("current")
        let current = try exists(file) ? JSON.read(file.path)["result"].text : ""
        let fm = FileManager.default
        for name in try fm.contentsOfDirectory(atPath: applied.path) where
            !mounted.contains(name) && current != "applied/\(name)/result.json" {
            try fm.removeItem(at: applied.appendingPathComponent(name))
        }
    }

    package func list(available: Int? = nil) throws -> JSON {
        let preview = try AndroidPreview(self)
        let plan = preview.plan, packs = try preview.reported()
        let selected = preview.prior?.get("pv")
        let scenes = try preview.pending ? preview.scenePreview() : nil
        let pv = try JSON.object(enabledSongs(packs).compactMap { row -> (String, JSON)? in
            guard try row["status"].text == "ok", let background = row.get("pv") else { return nil }
            let id = try row["id"].text
            if !preview.pending, let item = selected?.get(id) { return (id, item) }
            return try (id, songBackground(background, scene: scenes?.states[id]))
        })
        let error = root.appendingPathComponent("boot-error.txt")
        let result: JSON = try ["packs": .array(packs), "plans": preview.plans.plans, "current": .string(preview.plans.current),
                    "pending": .bool(preview.pending), "pv": pv,
                    "deferred": .strings(plan.numbers.deferred), "shortage": .int(plan.numbers.shortage),
                    "bootError": exists(error) ? .string(String(contentsOf: error, encoding: .utf8)) : .null]
        guard let available else { return result }
        return try preview.managerList(result, available: available)
    }

    // Songs imported before this was recorded have no entry.
    func backgrounds(_ packs: [JSON], _ plan: SceneLayerPlan) throws -> JSON {
        try .object(enabledSongs(packs).compactMap { song in
            guard try song["status"].text == "ok", let pv = song.get("pv") else { return nil }
            let id = try song["id"].text
            return try (id, songBackground(pv, scene: plan.states[id]))
        })
    }

    func plans() throws -> AndroidPlans {
        let path = root.appendingPathComponent("mods.json")
        let folder = root.appendingPathComponent("Packs")
        try AndroidDisk.ready(root)
        let ids = try AndroidDisk.library(root) ?? (exists(folder) ? FileManager.default.contentsOfDirectory(atPath: folder.path) : [])
        return try AndroidPlans(exists(path) ? JSON.read(path.path) : nil,
                                ids: ids.sorted { $0.utf8.lexicographicallyPrecedes($1.utf8) })
    }

    package func editPlans(_ change: (inout AndroidPlans) throws -> Void) throws {
        _ = try ledger()
        var state = try plans()
        try change(&state)
        try edit { try $0.save(state) }
    }

    public func setEnabled(_ id: String, enabled: Bool) throws {
        try editPlans { state in
            try require(state.order.contains(id), "库里没有这个包")
            var disabled = state.disabled
            if enabled { disabled.remove(id) } else { disabled.insert(id) }
            try state.set(disabled: disabled, order: state.order)
        }
    }

    public func delete(_ id: String) throws {
        _ = try ledger()
        var state = try plans()
        try require(state.order.contains(id), "库里没有这个包")
        state.remove(id)
        try edit { update in
            try update.remove("Packs/" + id)
            try update.save(state)
        }
    }

    public func setOrder(_ ids: [String]) throws {
        try editPlans { try $0.set(disabled: $0.disabled, order: ids) }
    }

    @discardableResult
    public func apply(mounted: [String]) throws -> String {
        try apply(mounted: mounted, preview: AndroidPreview(self))
    }

    func apply(mounted: [String], preview: AndroidPreview) throws -> String {
        let sources = try preview.sources()
        let applied = root.appendingPathComponent("applied")
        let names = try exists(applied) ? FileManager.default.contentsOfDirectory(atPath: applied.path) : []
        let next = String((names.compactMap(Int.init).max() ?? 0) + 1)
        let result = "applied/\(next)/result.json"
        try edit { update in
            let (cache, packs) = try preview.materialize(sources, mounted: mounted, update: &update)
            let out = update.work.appendingPathComponent("result")
            var notes = [String: [String]]()
            let pv = try cache.assemble(packs, sources: sources, preview: preview, out: out, notes: &notes)
            try AndroidWork.check()
            try update.move(out, to: "applied/" + next)
            for pack in packs {
                let id = try pack["id"].text
                notes[id, default: []] += try pack.get("notes")?.strings ?? []
            }
            let messages = JSON.object(notes.keys.sorted().map { ($0, .strings(notes[$0]!)) })
            let current: JSON = ["result": .string(result), "cache": .string(preview.key),
                                 "messages": messages, "pv": pv]
            try AndroidWork.check()
            try update.save(current, as: "current")
            try preview.plan.ledger.save(to: &update)
            for name in names where !mounted.contains(name) { try update.remove("applied/" + name) }
            try update.remove("boot-error.txt")
        }
        return result
    }

    func orderedPackages(_ state: AndroidPlans? = nil) throws -> [JSON] {
        let state = try state ?? plans()
        let installed = exists(root.appendingPathComponent("library.json"))
        return try state.order.map { id in
            let path = root.appendingPathComponent("Packs/\(id)/pack.json")
            let pack = try installed ? installedRecord(id) : JSON.read(path.path)
            return try selectedPackage(pack, enabled: !state.disabled.contains(id))
        }
    }

    func selectedPackage(_ pack: JSON, enabled: Bool) throws -> JSON {
        let limit = try pack.get("atlasBytes")?.integer ?? sceneLimits.atlasBytes
        var row = pack
        if enabled, let key = pack.get("base"), try key.text != catalog.manifest || limit != sceneLimits.atlasBytes {
            let input = try AndroidPack(pack, library: self).input
            row = try refreshParts(pack, input: input, facts: catalog.facts())
        }
        return try row.merging(["enabled": .bool(enabled)])
    }

    func sceneSelection(_ packs: [JSON], songs: [JSON], limits: SceneLimits = SceneLimits()) throws -> SceneLayerPlan {
        typealias Pack = (id: String, title: String, part: JSON)
        var ordered = [Pack]()
        let selected = Set(try songs.map { try $0["id"].text })
        for pack in packs where try pack["enabled"].boolean {
            guard pack.get("parts")?.get("scenes") != nil else { continue }
            let id = try pack["id"].text
            let file = root.appendingPathComponent("ready/scenes/\(id)/part.json")
            guard exists(file) else { continue }
            let entry: Pack = try (id, displayName(pack), JSON.read(file.path))
            let rows = try entry.part["songs"].pairs
            if rows.isEmpty {
                ordered.append(entry)
            } else {
                let active = rows.filter { selected.contains($0.0) }
                if active.isEmpty { continue }
                ordered.append(try (id, entry.title, entry.part.merging(["songs": .object(active)])))
            }
        }
        return try scenePlan(ordered, limits: limits)
    }

    func sceneSongs(_ packs: [JSON]) throws -> [String: (slot: Int, movie: Bool)] {
        var songs = [String: (Int, Bool)]()
        for song in try enabledSongs(packs) where try song["status"].text == "ok" {
            if let pv = song.get("pv") {
                songs[try song["id"].text] = try (song["slot"].integer, pv["base"].text == "movie")
            }
        }
        return songs
    }

    func packages() throws -> [JSON] { try orderedPackages() }

    func enabledSongs(_ packs: [JSON]) throws -> [JSON] {
        try packs.filter { try $0["enabled"].boolean }.flatMap { try $0["songs"].items }
    }

    func order() throws -> [String] { try plans().order }

    func ledger() throws -> AndroidLedger {
        try AndroidLedger.load(root, initial: base.doc["ledger"].items)
    }

    func temporary() throws -> URL {
        let url = root.appendingPathComponent("tmp/" + UUID().uuidString)
        try FileManager.default.createDirectory(at: url, withIntermediateDirectories: true)
        return url
    }

    func edit(_ body: (inout DeviceUpdate) throws -> Void) throws {
        try AndroidWork.check()
        var update = try DeviceUpdate(root: root, work: temporary())
        defer { try? FileManager.default.removeItem(at: update.work) }
        try DeviceUpdate.$draft.withValue(update.folder) {
            try body(&update)
        }
        try update.publish()
    }
}

struct DeviceSelection {
    var choices = [JSON]()
    var bindings: JSON = [:]
    var labels = [String:String]()

    init(_ songs: [JSON]) throws {
        let valid = try songs.filter { try $0["status"].text == "ok" }
        var refs = [(String,JSON)]()
        for song in try valid.sorted(by: { try $0["slot"].integer < $1["slot"].integer }) {
            let id = try song["id"].text, costumes = try song["bindings"]
            choices.append(try ["id": .string(id), "slot": song["slot"], "lock": song["lock"]])
            if costumes.truth { refs.append((id, costumes)) }
            labels[id] = try "\(id) PV\(song["original"].integer)"
        }
        bindings = .object(refs)
    }
}

func exists(_ file: URL) -> Bool {
    FileManager.default.fileExists(atPath: file.path)
}

// 只在暂存区准备文件。生效点和重开后的落位共用 AndroidDisk。
struct DeviceUpdate {
    let root: URL, work: URL
    var changes = [(URL,URL)]()
    var plans: AndroidPlans?
    var titles = [String: String]()

    mutating func save(_ doc: JSON, as name: String) throws {
        let staged = folder.appendingPathComponent("data/" + name)
        try doc.save(staged.path)
        changes.append((root.appendingPathComponent(name), staged))
    }

    @discardableResult
    mutating func move(_ item: URL, to name: String) throws -> URL {
        let target = folder.appendingPathComponent("data/" + name)
        try FileManager.default.createDirectory(at: target.deletingLastPathComponent(), withIntermediateDirectories: true)
        try FileManager.default.moveItem(at: item, to: target)
        changes.append((root.appendingPathComponent(name), target))
        return target
    }

    mutating func remove(_ name: String) throws {
        let item = root.appendingPathComponent(name)
        if exists(item) { changes.append((item, work)) }
    }

    mutating func removePack(_ pack: JSON) throws {
        for song in try pack["songs"].items where try song["status"].text == "ok" {
            try remove("ready/songs/" + song["id"].text)
        }
        let id = try pack["id"].text
        try remove("ready/costumes/" + id)
        try remove("ready/resources/" + id)
        try remove("ready/scenes/" + id)
        try remove("Packs/" + id)
    }
}
