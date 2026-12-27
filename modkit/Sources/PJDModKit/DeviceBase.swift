import Foundation

package struct DeviceBase {
    // 合表会回读的本体原件。修正两行后的窄表另存为 spriteSourcePath。
    package static let romPaths = [
        databasePath, listPath, spritePath, "rom_switch_cn/rom/2d/spr_db.bin", String(fontPath.dropFirst(6)),
        switchRoot + "chritm_prop.farc", "rom_ps4_patch/rom/chritm_prop.farc", "rom_ps4_dlc/rom/mdata_chritm_prop.farc",
    ]
    package static let spriteSourcePath = spriteSource

    let doc: JSON
    let inputs: MergeInputs
    let files: URL

    package init(_ root: URL) throws {
        files = root.appendingPathComponent("files")
        doc = try JSON.read(root.appendingPathComponent("base.json").path)
        try require(doc["format"].text == "pjdios-device-base/1" && doc["preset"].text == "jp",
                    "base.json 不是日版原版底，请重新做底")
        func path(_ name: String) -> JSON { .string(root.appendingPathComponent("files/" + name).path) }
        inputs = try MergeInputs(["rom": path("rom"), "jp": path("jp"), "profile": path("game.tsv"),
                                  "preset": path("rom"), "dlc": [:], "index": path("index"), "modules": path("modules")])
    }

    package static func write(_ root: URL, sources: [(String, Data)], occupied: Set<Int>, romfs: [String],
                              ledger: [JSON] = [], kit: String, images: String, mount: JSON = [:]) throws {
        let files = root.appendingPathComponent("files")
        var records = [(String, JSON)]()
        for (name, bytes) in sources {
            try bytes.writeFile(files.appendingPathComponent(name))
            records.append((name, bytes.fileRecord))
        }
        let doc: JSON = try [
            "format": .string("pjdios-device-base/1"), "base": .string(baseHash), "preset": .string("jp"),
            "files": .object(records), "occupied": .array(occupied.sorted().map(JSON.int)),
            "artSpace": .int(wideCapacity - jpSets), "images": .string(images), "mount": mount,
            "romfs": .strings(romfs.sorted { $0.utf8.lexicographicallyPrecedes($1.utf8) }),
            "ledger": ledgerRows(ledger), "kit": .string(kit),
        ]
        try doc.save(root.appendingPathComponent("base.json").path)
    }

    package func allocate(ledger: [JSON], songs: [JSON]) throws -> JSON {
        var book = try AndroidLedger(songs: ledger)
        let candidates = try songs.map { song -> AndroidNumber in
            let id = try song["id"].text
            return try AndroidNumber(id: id, pack: song.get("pack")?.text ?? id, original: song["original"].integer)
        }
        let occupied = Set(try doc["occupied"].items.map { try $0.integer })
        let result = try book.numberSongs(candidates, installed: Set(candidates.map(\.pack)),
                                          occupied: occupied, artSpace: doc["artSpace"].integer)
        let rows = try songs.compactMap { song -> JSON? in
            guard let slot = result.assigned[try song["id"].text] else { return nil }
            return try song.merging(["slot": .int(slot)])
        }.sorted { try $0["slot"].integer < $1["slot"].integer }
        return ["songs": .array(rows), "ledger": .array(book.songRows),
                "invalid": .fields(result.invalid), "notices": .fields(result.notices),
                "deferred": .strings(result.deferred), "shortage": .int(result.shortage)]
    }
}

func ledgerRows(_ rows: [JSON]) throws -> JSON {
    let entries = try rows.map { try ($0["slot"].integer, $0["id"].text) }
    return .array(entries.sorted { $0.0 < $1.0 }.map { ["slot": .int($0.0), "id": .string($0.1)] })
}
