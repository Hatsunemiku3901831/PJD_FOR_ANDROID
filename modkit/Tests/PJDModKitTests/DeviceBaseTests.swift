import Foundation
import Testing
@testable import PJDModKit

struct DeviceBaseTests {
    @Test func deviceBaseInventory() throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let sources = [("game.tsv", Data("fixture".utf8)), ("rom/" + databasePath, Data("pv_001.song_name=甲\n".utf8))]
        let images = String(repeating: "c", count: 64)
        let kit = String(repeating: "a", count: 64)
        try DeviceBase.write(root, sources: sources, occupied: [], romfs: ["b", "a"], kit: kit, images: images)
        let base = try DeviceBase(root)
        let files = root.appendingPathComponent("files")
        #expect(try inventory(files.path) == sources.map(\.0))
        #expect(try base.doc["files"].matches(payloadFiles(files.path)))
        #expect(try base.doc["kit"].text == kit)
        #expect(try base.doc["images"].text == images)
        #expect(try base.doc["romfs"].strings == ["a", "b"])
        #expect(try base.doc["preset"].text == "jp")
        #expect(try base.doc["artSpace"].integer == 8192 - 3926)
        for change: JSON in [["format": .string("unknown")], ["preset": .string("other")]] {
            try base.doc.merging(change).save(root.appendingPathComponent("base.json").path)
            #expect(throws: ModKitError.self) { try DeviceBase(root) }
        }
    }

    @Test func japaneseParent() throws {
        let fixture = try DeviceFixture()
        let base = fixture.library.base, catalog = fixture.library.catalog
        #expect(catalog.product.fromJP)
        #expect(catalog.product.rom == base.inputs.rom)
        #expect(catalog.product.songs.isEmpty)
        #expect(try catalog.product.doc["packs"].items.isEmpty)
        #expect(try base.doc["occupied"].items.map { try $0.integer } == [1, 2])
        let files = try inventory(base.files.path)
        #expect(!files.contains { $0.hasPrefix("preset/") || $0.contains("spr_sel_pvtmb") })
        #expect(Set(DeviceBase.romPaths.map { "rom/" + $0 }).isSubset(of: Set(files)))
        #expect(try listIDs(unpackList(Data(contentsOf: base.inputs.originalMenu))) == [1, 2])

        let source = try fixture.pack("sample", charts: [1])
        let report = try fixture.library.importSource(source, available: .max, media: fixture.media, imported: "fixture")
        let song = try #require(report["packs"].items.first?["songs"].items.first)
        try #require(song["status"].text == "ok", "\(song.pythonString)")
        try fixture.library.apply(mounted: [])
        let current = try JSON.read(fixture.mods.appendingPathComponent("current").path)
        let rom = try fixture.mods.appendingPathComponent("Layers/\(current["layer"].text)/romfs")
        #expect(!exists(rom.appendingPathComponent(albumPath)))
        #expect(!exists(rom.appendingPathComponent("rom_switch_cn/rom/2d/spr_sel_pvtmb.farc")))
        let table = try Data(contentsOf: rom.appendingPathComponent(spritePath))
        #expect(try Data(contentsOf: rom.appendingPathComponent("rom_switch_cn/rom/2d/spr_db.bin")) == table)
        #expect(try Data(contentsOf: rom.appendingPathComponent("rom_switch_dlc/dlc_patch/rom/2d/spr_db.bin")) == table)
        let db = try SpriteDB(table, wide: true)
        #expect(db.groups.count == 3926 + 2) // 新歌封面和静态背景各一组。
        let slot = try song["slot"].integer
        #expect(try listIDs(unpackList(Data(contentsOf: rom.appendingPathComponent(listPath)))) == [1, 2, slot])
    }

    @Test func deviceSlotLedger() throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let old: JSON = ["id": .string("old"), "slot": .int(986)]
        let absent: JSON = ["id": .string("absent"), "slot": .int(984)]
        let occupied = Set(1...999).subtracting(983...986)
        try DeviceBase.write(root, sources: [], occupied: occupied, romfs: [], ledger: [old, absent], kit: "fixture", images: "fixture")
        let base = try DeviceBase(root), ledger = try base.doc["ledger"].items
        let songs: [JSON] = [["id": .string("old"), "original": .int(1)], ["id": .string("b"), "original": .int(2)],
                             ["id": .string("a"), "original": .int(3)]]
        let result = try base.allocate(ledger: ledger, songs: songs)
        // T13 先按原曲号分配，T15 保留旧号。输出列表仍按运行号排。
        let a: JSON = ["id": .string("a"), "slot": .int(985)]
        let b: JSON = ["id": .string("b"), "slot": .int(983)]
        #expect(try result["songs"].matches(.array([b.merging(songs[1]), a.merging(songs[2]), old.merging(songs[0])])))
        #expect(try result["ledger"].matches(.array([absent, old, b, a])))
        // T14、T15 第四首可收回已离库的号，超额的第五首留在库里。
        let extra: [JSON] = [["id": .string("c"), "original": .int(4)], ["id": .string("d"), "original": .int(5)]]
        let more = try base.allocate(ledger: ledger, songs: songs + extra)
        #expect(try more["songs"].items.map { try $0["id"].text } == ["b", "c", "a", "old"])
        #expect(try more["deferred"].strings == ["d"])
        #expect(try more["shortage"].integer == 1)
    }
}
