import Foundation

package func storeGameKeys(_ request: JSON) throws -> JSON {
    let file = try GamePackage(name: "prod.keys", fd: request.descriptor())
    let keys = GameKeys(try file.bytes(0, file.size))
    try require(keys.usable, GameText.noHeaderKey(file.name))
    let target = try request.output
    try FileManager.default.createDirectory(at: target.deletingLastPathComponent(), withIntermediateDirectories: true)
    try Data(keys.text.utf8).write(to: target, options: .atomic)
    return [:]
}

package func scanGame(_ request: JSON) throws -> JSON {
    try GameImport(request).scan
}

package func importGame(_ request: JSON) throws -> JSON {
    try GameImport(request).run(available: request["available"].integer)
}

private extension JSON {
    func descriptor() throws -> Int32 {
        guard let fd = try Int32(exactly: self["fd"].integer), fd >= 0 else { throw ModKitError(GameText.gone) }
        return fd
    }
}

private extension GameNote {
    var json: JSON { .strings([what, fix, kept]) }
}

private struct GameImport {
    let scan: JSON
    private static let modules = ["main", "subsdk0", "subsdk1", "subsdk2", "sdk"]
    private var jobs = [(record: GameRecord, image: GameImage?, files: [(name: String, file: GameSlice)])]()
    private let game: URL

    init(_ request: JSON) throws {
        let game = try request.url("game"), file = try request.url("keys")
        self.game = game
        let manifest = try request.url("profile").appendingPathComponent("images.tsv")
        let records = try GameRecord.read(manifest).values.sorted { $0.number < $1.number }
        try require(records.first?.name == "romfs", "镜像清单缺少本体")
        let fm = FileManager.default
        let exefs = game.appendingPathComponent("exefs")
        let targets = records.map { $0.url(game) } + Self.modules.map { exefs.appendingPathComponent($0) }
        for target in targets {
            let part = target.appendingPathExtension("part")
            if exists(part) { try fm.removeItem(at: part) }
        }
        var pile = GamePile(records: records)
        for source in try request["sources"].items {
            try pile.add(source["name"].text, source.descriptor())
        }
        let hasKeys = exists(file)
        let keys = GameKeys(try hasKeys ? Data(contentsOf: file) : Data())
        let shelf = try GameShelf(&pile, keys)
        var images = [JSON]()
        for record in records {
            var state = "missing", note = JSON.null
            let url = record.url(game)
            let installed = (try? url.resourceValues(forKeys: [.fileSizeKey]).fileSize) == record.bytes
            let missing = record.name == "romfs" ? Self.modules.filter { !exists(exefs.appendingPathComponent($0)) } : []
            do {
                let image = try installed ? nil : shelf.image(record)
                let files: [(name: String, file: GameSlice)] = try missing.isEmpty ? [] : shelf.modules(record, names: missing)
                if image != nil || (installed && !files.isEmpty) {
                    state = "ready"
                    jobs.append((record, image, files))
                } else if installed {
                    state = "installed"
                } else if exists(url) {
                    throw ModKitError(GameText.broken + GameText.repair)
                }
            } catch {
                (state, note) = ("wrong", GameNote(GameText.reading(error)).json)
            }
            images.append(["id": .string(record.name), "title": .string(record.label), "bytes": .int(record.bytes),
                           "state": .string(state), "note": note])
        }
        var status = keys.wrong.isEmpty ? "fine" : "wrong"
        if !keys.missing.isEmpty { status = hasKeys ? "missing" : "none" }
        scan = ["images": .array(images), "keys": .string(status), "missingKeys": .strings(keys.missing.sorted()),
                "refused": .array(pile.refused.map { ["source": .string($0.source), "note": $0.note.json] })]
    }

    func run(available: Int) throws -> JSON {
        var total = 0, done = 0
        for job in jobs {
            total += job.image?.size ?? 0
            for part in job.files { total += part.file.size }
        }
        guard total + GameText.reserve <= available else {
            throw AndroidFailure.space(GameText.shortfall(need: total, available: available))
        }
        var written = [String](), failed = [JSON]()
        for (record, image, files) in jobs {
            func step(_ count: Int) throws {
                done += count
                try AndroidWork.step("导入游戏", done, total, done)
            }
            do {
                if let image {
                    try write(record.url(game), step) { sink in
                        let sum = try image.stream(sink)
                        try require(sum == record.sha256, GameText.mismatch)
                    }
                }
                for (name, file) in files {
                    try write(game.appendingPathComponent("exefs/" + name), step) { sink in
                        _ = try gameStream([{ file }], sink)
                    }
                }
                written.append(record.name)
            } catch {
                try AndroidWork.propagate(error)
                failed.append(["id": .string(record.name), "note": GameNote(error).json])
                if !(error is ModKitError) { break }
            }
        }
        return ["written": .strings(written), "failed": .array(failed)]
    }

    private func write(_ target: URL, _ step: @escaping (Int) throws -> Void,
                       stream: ((UnsafeRawBufferPointer) throws -> Void) throws -> Void) throws {
        let part = target.appendingPathExtension("part"), fm = FileManager.default
        try fm.createDirectory(at: target.deletingLastPathComponent(), withIntermediateDirectories: true)
        try Data().write(to: part)
        do {
            let out = try FileHandle(forWritingTo: part)
            try stream {
                try out.write(contentsOf: $0)
                try step($0.count)
            }
            try out.close()
            try AndroidDisk.sync(part)
            try AndroidDisk.replace(part, target)
        } catch {
            try? fm.removeItem(at: part)
            throw error
        }
    }
}

private struct GamePile {
    let records: [GameRecord]
    var entries = [GameEntry]()
    var refused = [(source: String, note: GameNote)]()
    var counts = [String: Int]()

    mutating func refuse(_ source: String, _ message: String) {
        let item = (source, GameNote(message))
        if !refused.contains(where: { $0 == item }) { refused.append(item) }
    }

    mutating func add(_ name: String, _ fd: Int32) {
        counts[name, default: 0] += 1
        let number = counts[name]!
        let source = number == 1 ? name : "\(name)（\(number)）"
        do {
            let file = try GamePackage(name: source, fd: fd)
            switch (name as NSString).pathExtension.lowercased() {
            case "nca", "tik":
                entries.append(GameEntry(name: name, package: file, start: 0, size: file.size))
            case "nsp", "xci":
                let parts = try gameEntries(file)
                if parts.isEmpty { refuse(source, GameText.nothing) }
                entries += parts
            case "nsz", "xcz": refuse(source, GameText.packed)
            default: refuse(source, GameText.nothing)
            }
        } catch { refuse(source, GameText.reading(error)) }
    }
}

func gameVersion(_ version: Int) -> String { "1.0.\(version >> 16)" }

private struct GameShelf {
    private let keys: GameKeys, tickets: GameTickets, base: String
    private var ncas = [String: NCA](), packed = Set<String>(), titles = [GameTitle]()

    init(_ pile: inout GamePile, _ keys: GameKeys) throws {
        self.keys = keys
        tickets = try GameTickets(pile.entries)
        // An update's id is 0x800 above the application's.
        base = String(format: "%016lX", UInt64(pile.records[0].title, radix: 16)! - 0x800)
        let known = Set(pile.records.map(\.title) + [base])
        var skipped = [(source: String, title: String)]()
        for entry in pile.entries where entry.name.hasSuffix(".nca") || entry.name.hasSuffix(".ncz") {
            try AndroidWork.check()
            let source = entry.package.name, id = String(entry.name.prefix(32))
            do {
                guard let nca = try NCA(entry, keys) else { continue }
                if entry.name.hasSuffix(".ncz") { packed.insert(id) } else { ncas[id] = nca }
                guard nca.isMeta else { continue }
                let title = try GameTitle(nca, keys, tickets)
                if known.contains(title.id) { titles.append(title) } else { skipped.append((source, title.id)) }
            } catch let error as ModKitError {
                if !keys.complaints.contains(error.message) {
                    pile.refuse(source, GameText.reading(error))
                }
            }
        }
        let groups = Dictionary(grouping: skipped, by: \.source)
        for source in groups.keys.sorted(by: { $0.utf8.lexicographicallyPrecedes($1.utf8) }) {
            pile.refuse(source, GameText.otherTitles(groups[source]!.map(\.title)))
        }
    }

    func image(_ record: GameRecord) throws -> GameImage? {
        let hits = titles.filter { $0.id == record.title }
        let base = record.name == "romfs" ? titles.first { $0.id == self.base } : nil
        guard let title = hits.first(where: { $0.version == record.version }) ?? hits.first else {
            try require(base == nil, GameText.noUpdate)
            return nil
        }
        try require(title.version == record.version, record.name == "romfs"
            ? GameText.otherVersion("更新", gameVersion(title.version), gameVersion(record.version))
            : GameText.otherVersion(" DLC ", "v\(title.version)", "v\(record.version)"))
        try require(record.name != "romfs" || base != nil, GameText.noBase)
        let main = try nca(title), under = try base.map(nca)
        let section = try main.section(NCA.rom, keys, tickets)
        guard let rom = try section.rom(over: under?.section(NCA.rom, keys, tickets)),
              let tree = try GameNode.tree(rom: rom) else {
            throw section.key.map { keys.reject($0.name) } ?? ModKitError(GameText.damaged)
        }
        let image = GameImage(tree)
        try require(image.size == record.bytes, GameText.altered)
        return image
    }

    func modules(_ record: GameRecord, names: [String]) throws -> [(name: String, file: GameSlice)] {
        guard let update = titles.first(where: { $0.id == record.title && $0.version == record.version }) else { return [] }
        return try nca(update).files(keys, tickets).filter { names.contains($0.name) }
    }

    private func nca(_ title: GameTitle) throws -> NCA {
        let id = title.main ?? ""
        guard let nca = ncas[id] else {
            throw ModKitError(packed.contains(id) ? GameText.packed : GameText.lost(id))
        }
        return nca
    }
}
