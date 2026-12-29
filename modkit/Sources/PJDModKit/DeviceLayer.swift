import Foundation

extension DeviceBase {
    package func compose(_ root: URL, out: URL, choices: [JSON], bindings: JSON, labels: [String:String]) throws -> String {
        try DeviceCatalog(self).compose(root, out: out, choices: choices, bindings: bindings, labels: labels).layer
    }
}

// A whole import uses the same signed catalog for every trial.
struct DeviceCatalog {
    let inputs: MergeInputs
    let manifest: String
    let product: Product
    let romfs: Set<Data>
    let facts: () throws -> DeviceFacts
    let font: ChineseFont
    let sprites: SharedSprites
    let hasAtlas: Bool
    let coreVoices: [JSON]
}

extension DeviceCatalog {
    init(_ base: DeviceBase, font: ChineseFont? = nil, sprites: SharedSprites = .jp, coreVoices: [JSON]? = nil) throws {
        let inputs = base.inputs
        self.inputs = inputs
        manifest = try sha256(base.doc.stored)
        product = try inputs.deviceProduct()
        romfs = try Set(base.doc["romfs"].strings.map { Data($0.utf8) })
        // 列表和开关不用解析资源表。收包、换底和转制按需读一次，共用同一份路径。
        var cached: DeviceFacts?
        facts = { [files = base.files] in
            if let cached { return cached }
            let data = try DeviceFacts(files)
            cached = data
            return data
        }
        self.font = try font ?? inputs.chineseFont()
        self.sprites = sprites
        hasAtlas = base.hasAtlas
        self.coreVoices = try coreVoices ?? voiceFiles(true)
    }

    func compose(_ root: URL, out: URL, choices: [JSON], bindings: JSON, labels: [String:String],
                 sources: [String:URL] = [:], originals: [String:AndroidPack] = [:],
                 order: [FontSource] = [], reference: ((String, URL) throws -> Void)? = nil) throws -> (layer: String, missing: Glyphs) {
        try AndroidWork.check()
        let layer = try DeviceLayer(out, base: manifest, files: product.doc["files"])
        var merged = product
        let sorted = try choices.sorted { try $0["slot"].integer < $1["slot"].integer }
        let additions = try inputs.collect(root, product: &merged, choices: sorted, bindings: bindings, labels: labels,
                                           sources: sources, originals: originals)
        let plan: FontPlan
        if sorted.isEmpty {
            plan = try font.allocate(order.flatMap(\.names))
            if plan.raw != nil {
                let dir = out.appendingPathComponent(fontPath).deletingLastPathComponent()
                try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
                try applyFont(plan.files(), to: out)
            }
        } else {
            try AndroidWork.check()
            let atlas = try hasAtlas ? sprites.member(inputs.jp) : nil
            let patch = try inputs.mergedTables(merged, additions, wide: true, deviceAtlas: atlas)
            let links = try layer.write(patch, media: additions.media, romfs: romfs, reference: reference)
            try AndroidWork.check()
            plan = try font.devicePlan(out, catalog: merged.songs, order: order) { path in
                if reference != nil, let file = additions.media[path]?.0 { return file }
                return out.appendingPathComponent("romfs/" + path)
            }
            try layer.localize(self, product: merged, choices: sorted, font: plan, links: links)
            _ = try checkExtension(out.appendingPathComponent("romfs"), slots: additions.identities.map(\.slot), wide: true, fromJP: true, stills: additions.stills)
        }
        try layer.tables(additions.identities, rows: Array(merged.songs.suffix(sorted.count)), font: plan)
        return (try layer.finish(), plan.missing)
    }
}

struct DeviceLayer {
    let out: URL, base: String
    let original: [Data:JSON]

    init(_ out: URL, base: String, files: JSON) throws {
        self.out = out
        self.base = base
        original = try Dictionary(uniqueKeysWithValues: files.pairs.map { (Data($0.0.utf8), $0.1) })
        try FileManager.default.createDirectory(at: out.appendingPathComponent("romfs"), withIntermediateDirectories: true)
    }

    @discardableResult
    func write(_ patch: [String:Data], media: [String:(URL,String)], romfs: Set<Data>,
               reference: ((String, URL) throws -> Void)? = nil) throws -> JSON {
        let fm = FileManager.default
        var links = [(String, JSON)]()
        for (path, data) in patch {
            let name = "romfs/" + path
            if try original[Data(name.utf8)]?.matches(data.fileRecord) != true {
                try data.writeFile(out.appendingPathComponent(name))
            }
        }
        for (path, (source, expected)) in media {
            let name = "romfs/" + path
            try require(original[Data(name.utf8)] == nil && patch[path] == nil && !romfs.contains(Data(path.utf8)),
                        "文件冲突 \(path)")
            if let reference {
                // loadPack 已逐项核过摘要。实物交给路径表，逻辑清单仍需包含这些文件。
                let bytes = try deviceSize(source, directory: false)
                try reference("/" + path, source)
                links.append((name, ["bytes": .int(bytes), "sha256": .string(expected)]))
                continue
            }
            let target = out.appendingPathComponent(name)
            try fm.createDirectory(at: target.deletingLastPathComponent(), withIntermediateDirectories: true)
            try fm.copyItem(at: source, to: target)
            try require(digest(target.path) == expected, "文件回读不符 \(path)")
        }
        return .object(links)
    }

    func localize(_ base: DeviceCatalog, product: Product, choices: [JSON], font: FontPlan, links: JSON) throws {
        let inputs = base.inputs, romfs = base.romfs
        let parent = try product.doc["files"].merging(links)
        let catalog = try JSON.array(product.songs).stored.fileRecord
        let merged = try parent.merging(payloadFiles(out.path)).merging(["catalog/songs.json": catalog])
        let source = try product.doc.merging(["files": merged, "packs": .array(product.doc["packs"].items + choices)])
        let files = try font.files()
        let overlay = try localized("ensemble", source: source, active: product.rules, parent: sha256(source.stored), font: files)
        _ = try base.sprites.apply(out, rom: inputs.rom, jp: inputs.jp, sprites: inputs.sprites,
                                   wide: true, fromJP: true) { archive in
            let path = "romfs/" + switchRoot + "2d/" + archive
            return !romfs.contains(Data(("rom_switch_cn/rom/2d/" + archive).utf8)) && merged.get(path) != nil
        }
        let changed = try files.filter { try original[Data($0.key.utf8)]?.matches($0.value.fileRecord) != true }
        try applyFont(changed, to: out)
        // Reconstruct the logical payload in memory. Only the delta belongs on disk.
        let actual = try parent.merging(payloadFiles(out.path)).merging([
            "catalog/songs.json": catalog, "rules/active.json": overlay.rules.stored.fileRecord,
        ])
        _ = try validateContents(overlay.doc, profile: inputs.profile, payload: actual, rules: overlay.rules, songs: product.songs)
    }

    func tables(_ identities: [SongIdentity], rows: [JSON], font: FontPlan) throws {
        let masks = try extraMasks(rows)
        var roster = "", glyphs = ""
        for song in identities {
            let mask = try masks[song.key].integer
            roster += "\(song.slot)\t\(song.key)\t\(song.revision)\t\(mask)\n"
        }
        for cell in font.cells { glyphs += "cell\t" + cell.map(String.init).joined(separator: "\t") + "\n" }
        for char in font.extra { glyphs += "extra\t" + String(char.unicodeScalars.first!.value, radix: 16) + "\n" }
        try Data(roster.utf8).writeFile(out.appendingPathComponent("tables/roster.tsv"))
        try Data(glyphs.utf8).writeFile(out.appendingPathComponent("tables/font.tsv"))
    }

    func finish() throws -> String {
        let doc: JSON = try ["format": .string("pjdios-device-layer/1"), "base": .string(base),
                              "files": payloadFiles(out.path)]
        let path = out.appendingPathComponent("layer.json").path
        try doc.save(path)
        return try digest(path)
    }
}
