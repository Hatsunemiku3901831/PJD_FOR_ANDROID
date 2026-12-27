#if canImport(Android)
import Android
#endif
import Foundation

public struct DeviceLibrary {
    let root: URL
    let base: DeviceBase
    let catalog: DeviceCatalog
    package var kernelVersion: String?
}

extension DeviceLibrary {
    public init(mods: URL, base: URL) throws {
        let tables = try DeviceBase(base)
        #if DEBUG
        if let fixture = try androidWorkFixture(tables) {
            self.init(root: mods, base: tables, catalog: fixture)
            return
        }
        #endif
        try self.init(root: mods, base: tables, catalog: DeviceCatalog(tables))
    }

    static func layerRecords(_ mods: URL) throws -> [JSON?] {
        let file = mods.appendingPathComponent("current")
        // A boot failure may have been caused by current itself.
        guard !exists(mods.appendingPathComponent("boot-error.txt")), exists(file) else { return [nil, nil, nil, nil] }
        let current = try JSON.read(file.path)
        let songs: JSON? = try current.get("layer") == nil ? nil
            : .object(current.pairs.filter { $0.0 != "scenes" && $0.0 != "costumes" && $0.0 != "resources" })
        return [songs, current.get("scenes"), current.get("costumes"), current.get("resources")]
    }

    public static func removeUnusedLayers(mods: URL, mounted: [String]) throws {
        let layers = mods.appendingPathComponent("Layers")
        guard !exists(mods.appendingPathComponent("boot-error.txt")), exists(layers) else { return }
        let keep = try mounted + layerRecords(mods).compactMap { try $0?["layer"].text }
        let fm = FileManager.default
        for name in try fm.contentsOfDirectory(atPath: layers.path) where !keep.contains(name) {
            try fm.removeItem(at: layers.appendingPathComponent(name))
        }
    }

    package func list() throws -> JSON {
        let preview = try AndroidPreview(self)
        let plan = preview.plan, packs = try preview.reported()
        let selected = preview.prior?.get("pv")
        let pv = try JSON.object(enabledSongs(packs).compactMap { row -> (String, JSON)? in
            guard try row["status"].text == "ok", let background = row.get("pv") else { return nil }
            let id = try row["id"].text
            if !preview.pending, let item = selected?.get(id) { return (id, item) }
            return try (id, ["shown": background["base"], "notes": .strings(background["charts"].strings + background["movie"].strings)])
        })
        let error = root.appendingPathComponent("boot-error.txt")
        return try ["packs": .array(packs), "pending": .bool(preview.pending), "pv": pv,
                    "deferred": .strings(plan.numbers.deferred), "shortage": .int(plan.numbers.shortage),
                    "bootError": exists(error) ? .string(String(contentsOf: error, encoding: .utf8)) : .null]
    }

    // Songs imported before this was recorded have no entry.
    private func backgrounds(_ packs: [JSON], _ plan: SceneLayerPlan) throws -> JSON {
        try .object(enabledSongs(packs).compactMap { song in
            guard try song["status"].text == "ok", let pv = song.get("pv") else { return nil }
            let id = try song["id"].text
            let state = plan.states[id], shown = state?.shown == true
            var notes = try (state?.notes ?? []) + pv["charts"].strings
            if !shown { notes += try pv["movie"].strings }
            return try (id, ["shown": shown ? .string("3d") : pv["base"], "notes": .strings(notes)])
        })
    }

    public func setEnabled(_ id: String, enabled: Bool) throws {
        let ids = try orderedPackages().map { try $0["id"].text }
        try require(ids.contains(id), "库里没有这个包")
        var disabled = try disabledIDs()
        if enabled { disabled.remove(id) } else { disabled.insert(id) }
        try edit { try $0.saveMods(disabled: disabled, order: ids) }
    }

    public func delete(_ id: String) throws {
        let ids = try packages().map { try $0["id"].text }
        try require(ids.contains(id), "库里没有这个包")
        try edit { update in
            try update.remove("Packs/" + id)
            let remaining = try order().filter { !$0.utf8.elementsEqual(id.utf8) }
            try update.saveMods(disabled: disabledIDs().subtracting([id]), order: remaining)
        }
    }

    public func setOrder(_ ids: [String]) throws {
        let all = try packages().map { Data(try $0["id"].text.utf8) }
        try require(ids.count == all.count && Set(ids.map { Data($0.utf8) }) == Set(all),
                    "排序要正好包含全部包")
        try edit { try $0.saveMods(disabled: disabledIDs(), order: ids) }
    }

    public func apply(mounted: [String]) throws {
        let preview = try AndroidPreview(self)
        let previous = try Self.layerRecords(root)
        let layers = root.appendingPathComponent("Layers")
        let names = try exists(layers) ? FileManager.default.contentsOfDirectory(atPath: layers.path) : []
        try edit { update in
            let cache = try preview.materialize(&update)
            let packs = try preview.rows(in: cache)
            let selected = try cache.selections(packs)
            var keep = mounted, next = names.compactMap(Int.init).max() ?? 0
            var current: JSON = [:]
            let total = selected.choices.filter { !$0.isEmpty }.count
            var done = 0, written = 0
            for (index, key) in ["songs", "scenes", "costumes", "resources"].enumerated() {
                let choices = selected.choices[index]
                if choices.isEmpty { continue }
                try AndroidWork.step("应用", done, total, written)
                let selection = try fingerprint(["choices": .array(choices), "base": .string(catalog.manifest),
                                                 "bindings": key == "songs" ? selected.songs.bindings : .null])
                let record: JSON
                if let old = previous[index], try old.get("selection")?.text == selection {
                    record = old
                } else {
                    next += 1
                    // Undo needs a separate destination for each layer already moved into the library.
                    let output = update.work.appendingPathComponent(key)
                    let hash: String
                    if key == "songs" {
                        hash = try catalog.compose(cache.root, out: output, choices: choices,
                                                   bindings: selected.songs.bindings, labels: selected.songs.labels)
                    } else if key == "scenes" {
                        let layer = try layers.appendingPathComponent(current["layer"].text)
                        let database = layer.appendingPathComponent("romfs/" + databasePath)
                        let facts = try JSON.read(base.files.appendingPathComponent("scenes.json").path)
                        hash = try sceneLayer(selected.scenes, ready: cache.root.appendingPathComponent("ready"),
                                              songs: sceneSongs(packs), database: database,
                                              bones: facts["bones"].strings, out: output, base: catalog.manifest)
                    } else {
                        let folders = try choices.map {
                            try cache.root.appendingPathComponent("ready/\(key)/\($0["id"].text)")
                        }
                        let compose = key == "costumes" ? costumeLayer : resourceLayer
                        hash = try compose(folders, output, catalog.manifest)
                    }
                    if AndroidWork.active { written += try deviceSize(output, directory: true) }
                    try update.move(output, to: "Layers/\(next)")
                    record = ["layer": .string(String(next)), "manifest": .string(hash),
                              "selection": .string(selection)]
                }
                current = try key == "songs" ? record : current.merging(.object([(key, record)]))
                keep.append(try record["layer"].text)
                done += 1
            }
            try AndroidWork.step("应用", done, total, written)
            try preview.plan.ledger.save(to: &update)
            let messages = try JSON.object(packs.compactMap { pack -> (String, JSON)? in
                guard let notes = pack.get("notes") else { return nil }
                return (try pack["id"].text, notes)
            })
            current = try current.merging(["cache": .string(preview.key), "messages": messages,
                                           "pv": backgrounds(packs, selected.scenes)])
            try update.save(current, as: "current")
            for name in names where !keep.contains(name) { try update.remove("Layers/" + name) }
            try update.remove("boot-error.txt")
        }
    }

    func orderedPackages() throws -> [JSON] {
        let packs = try packages()
        let ids = try order().map { Data($0.utf8) }
        let byID = try Dictionary(packs.map { (Data(try $0["id"].text.utf8), $0) }, uniquingKeysWith: { a, _ in a })
        let ordered = Set(ids)
        return try ids.compactMap { byID[$0] } + packs.filter { !ordered.contains(Data(try $0["id"].text.utf8)) }
    }

    private func selections(_ packs: [JSON]) throws
        -> (songs: DeviceSelection, scenes: SceneLayerPlan, choices: [[JSON]]) {
        let songs = try DeviceSelection(enabledSongs(packs))
        func parts(_ key: String) throws -> [JSON] {
            try packs.compactMap { pack in
                guard try pack["enabled"].boolean, let part = pack.get("parts")?.get(key) else { return nil }
                return try ["id": pack["id"], "part": part]
            }
        }
        let (plan, scenes) = try sceneSelection(packs, songs: songs.choices)
        let costumes = try parts("costumes")
        return try (songs, plan, [songs.choices, scenes, costumes, parts("resources")])
    }

    private func sceneSelection(_ packs: [JSON], songs: [JSON]) throws -> (SceneLayerPlan, [JSON]) {
        typealias Pack = (id: String, title: String, part: JSON)
        var shared = [Pack](), tracks = [Pack](), parts = [String: JSON]()
        let selected = Set(try songs.map { try $0["id"].text })
        for pack in packs where try pack["enabled"].boolean {
            guard let part = pack.get("parts")?.get("scenes") else { continue }
            let id = try pack["id"].text
            let file = root.appendingPathComponent("ready/scenes/\(id)/part.json")
            guard exists(file) else { continue }
            let entry: Pack = try (id, displayName(pack), JSON.read(file.path))
            let rows = try entry.part["songs"].pairs
            if rows.isEmpty {
                shared.append(entry)
            } else {
                let active = rows.filter { selected.contains($0.0) }
                if active.isEmpty { continue }
                tracks.append(try (id, entry.title, entry.part.merging(["songs": .object(active)])))
            }
            parts[id] = ["id": .string(id), "part": part]
        }
        let ordered = shared + tracks.sorted { $0.id.utf8.lexicographicallyPrecedes($1.id.utf8) }
        let plan = try scenePlan(ordered)
        if plan.songs.isEmpty { return (plan, []) }
        let used = Set(plan.keys.map(\.pack) + plan.songs.map(\.pack))
        var choices: [JSON] = try [["songs": .string(fingerprint(.array(songs)))]]
        for pack in ordered where used.contains(pack.id) { choices.append(parts[pack.id]!) }
        return (plan, choices)
    }

    private func sceneSongs(_ packs: [JSON]) throws -> [String: (slot: Int, movie: Bool)] {
        var songs = [String: (Int, Bool)]()
        for song in try enabledSongs(packs) where try song["status"].text == "ok" {
            if let pv = song.get("pv") {
                songs[try song["id"].text] = try (song["slot"].integer, pv["base"].text == "movie")
            }
        }
        return songs
    }

    func packages() throws -> [JSON] {
        let packs = root.appendingPathComponent("Packs")
        if !exists(packs) { return [] }
        let disabled = try disabledIDs()
        let names = try FileManager.default.contentsOfDirectory(atPath: packs.path)
        return try names.sorted { $0.utf8.lexicographicallyPrecedes($1.utf8) }.map { name in
            let pack = try JSON.read(packs.appendingPathComponent(name + "/pack.json").path)
            return try pack.merging(["enabled": .bool(!disabled.contains(name))])
        }
    }

    func enabledSongs(_ packs: [JSON]) throws -> [JSON] {
        try packs.filter { try $0["enabled"].boolean }.flatMap { try $0["songs"].items }
    }

    func disabledIDs() throws -> Set<String> {
        let path = root.appendingPathComponent("mods.json")
        return try exists(path) ? Set(JSON.read(path.path)["disabled"].strings) : []
    }

    func order() throws -> [String] {
        let path = root.appendingPathComponent("mods.json")
        return try exists(path) ? JSON.read(path.path).get("order")?.strings ?? [] : []
    }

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
        do {
            try body(&update)
        } catch {
            try update.undo()
            throw error
        }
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

// Keep replaced entries in the operation's temporary directory until all renames succeed.
struct DeviceUpdate {
    let root: URL, work: URL
    var changes = [(URL,URL)]()

    mutating func saveMods(disabled: Set<String>, order: [String]) throws {
        let sorted = disabled.sorted { $0.utf8.lexicographicallyPrecedes($1.utf8) }
        var doc: JSON = ["format": .string("pjdios-device-mods/1"), "disabled": .strings(sorted)]
        if !order.isEmpty { doc = try doc.merging(["order": .strings(order)]) }
        try save(doc, as: "mods.json")
    }

    mutating func save(_ doc: JSON, as name: String) throws {
        let staged = work.appendingPathComponent("new/" + name)
        try doc.save(staged.path)
        let destination = root.appendingPathComponent(name)
        if exists(destination) {
            let previous = work.appendingPathComponent(UUID().uuidString)
            // 安卓测试目录不能给旧的 JSON 建硬链接。先复制清单，替换和回滚次序不变。
            try FileManager.default.copyItem(at: destination, to: previous)
            try replace(staged, destination)
            changes.append((previous, destination))
        } else {
            try move(staged, to: name)
        }
    }

    mutating func move(_ item: URL, to name: String) throws {
        let target = root.appendingPathComponent(name)
        try FileManager.default.createDirectory(at: target.deletingLastPathComponent(), withIntermediateDirectories: true)
        try FileManager.default.moveItem(at: item, to: target)
        changes.append((target, item))
    }

    mutating func remove(_ name: String) throws {
        let item = root.appendingPathComponent(name)
        if !exists(item) { return }
        let previous = work.appendingPathComponent(UUID().uuidString)
        try FileManager.default.moveItem(at: item, to: previous)
        changes.append((previous, item))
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

    func undo() throws {
        for (source, target) in changes.reversed() { try replace(source, target) }
    }

    private func replace(_ source: URL, _ target: URL) throws {
        if rename(source.path, target.path) != 0 {
            throw AndroidWork.fileError(target.path, errno)
        }
    }
}
