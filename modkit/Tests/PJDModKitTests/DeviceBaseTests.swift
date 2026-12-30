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
        try DeviceBase.write(root, sources: sources, occupied: [], romfs: ["b", "a"], kit: kit, images: images, songMax: 24575)
        let base = try DeviceBase(root)
        let files = root.appendingPathComponent("files")
        #expect(try inventory(files.path) == sources.map(\.0))
        #expect(try base.doc["files"].matches(payloadFiles(files.path)))
        #expect(try base.doc["songMax"].integer == 24575)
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
        // U11。通过唯一的路径表读回三处宽表，不能多挂日版原小图集。
        let folder = try appliedFolder(fixture.mods)
        let map = try String(contentsOf: folder.appendingPathComponent("files.map"), encoding: .utf8)
        #expect(!map.contains("/" + albumPath + "\t"))
        #expect(!map.contains("/rom_switch_cn/rom/2d/spr_sel_pvtmb.farc\t"))
        let table = try Data(contentsOf: appliedFile(fixture.mods, spritePath))
        #expect(try Data(contentsOf: appliedFile(fixture.mods, "rom_switch_cn/rom/2d/spr_db.bin")) == table)
        #expect(try Data(contentsOf: appliedFile(fixture.mods, "rom_switch_dlc/dlc_patch/rom/2d/spr_db.bin")) == table)
        let db = try SpriteDB(table, wide: true)
        #expect(db.groups.count == 3926 + 3) // 新歌封面、独立小图和静态背景各一组。
        #expect(db.groups[3927].name == "SPR_SEL_PVTMB_MOD")
        #expect(map.split(separator: "\n").filter { $0.hasPrefix("/rom_switch/rom/2d/spr_sel_pvtmb_mod.farc\t") }.count == 1)
        let slot = try song["slot"].integer
        #expect(try listIDs(unpackList(Data(contentsOf: appliedFile(fixture.mods, listPath)))) == [1, 2, slot])
    }

    @Test func deviceSlotLedger() throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let old: JSON = ["id": .string("old"), "slot": .int(986)]
        let absent: JSON = ["id": .string("absent"), "slot": .int(984)]
        try DeviceBase.write(root, sources: [], occupied: [1, 2], romfs: [], ledger: [old, absent],
                             kit: "fixture", images: "fixture", songMax: 24575)
        let base = try DeviceBase(root), ledger = try base.doc["ledger"].items
        let songs: [JSON] = [["id": .string("old"), "original": .int(1)], ["id": .string("b"), "original": .int(2)],
                             ["id": .string("a"), "original": .int(984)]]
        let result = try base.allocate(ledger: ledger, songs: songs)
        // 原号 984 优先于旧登记。1 继续沿用 986，2 从上限另发，歌单按运行号排序。
        let a: JSON = ["id": .string("a"), "slot": .int(984)]
        let b: JSON = ["id": .string("b"), "slot": .int(24575)]
        #expect(try result["songs"].matches(.array([a.merging(songs[2]), old.merging(songs[0]), b.merging(songs[1])])))
        #expect(try result["ledger"].matches(.array([old, b])))
    }
}
