import Foundation
import Testing
@testable import PJDModKit

struct AndroidBaseTests {
    private let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)

    @Test func rejectBeforePublishing() throws {
        defer { try? FileManager.default.removeItem(at: root) }
        let out = root.appendingPathComponent("base")
        let last = out.appendingPathComponent("previous/proof")
        try Data([42]).writeFile(last)
        let image = androidRomFixture(["A/t": Data([1])])
        var cycle = image, past = image
        cycle.put(57, [1,0])
        past.put(81, [33,0])
        for bytes in [image.dropLast(), cycle, past] {
            try bytes.writeFile(root.appendingPathComponent("romfs.img"))
            try androidManifestFixture(["romfs": bytes]).writeFile(root.appendingPathComponent("images.tsv"))
            let error = #expect(throws: ModKitError.self) {
                try buildAndroidBase(images: root, profile: root, selected: [], kit: "test", out: out)
            }
            #expect(error?.message.contains("romfs.img") == true)
            #expect(try FileManager.default.contentsOfDirectory(atPath: out.path) == ["previous"])
            #expect(try Data(contentsOf: last) == Data([42]))
        }
    }

    @Test func sharedThumbnailLayer() throws {
        let pages = (0..<4).map { ("MERGE_D5COMP_\($0)", texture(4, 4, 9, Data(repeating: UInt8($0), count: 16))) }
        let labels = (0..<258).map { (String(format: "%03d", 4000 + $0), Data(count: 40)) }
        let original = spriteData(pages, labels)
        let f = try DeviceFixture(atlas: original)
        let before = try Atlas(original)
        #expect(try f.library.base.androidKey() == "c82a9eb4fb9312e1732572dd7c5f15612a773449b49c3e7069311c3d49642b52")
        #expect(try androidBaseKey(images: "fixture", kit: "fixture", atlas: false) == "de5b90ff599a6065bd4340923e382ca78210fdbaf1f1d458ce24f94f02d53b9d")
        let input = try f.pack("thumb", charts: [1, 2, 3], first: 900)
        _ = try f.library.importSource(input, available: .max, media: f.media, imported: "2026-12-24T00:00:00Z")
        try f.library.apply(mounted: [])
        let album = try Data(contentsOf: appliedFile(f.mods, albumPath))
        let cn = try Data(contentsOf: appliedFile(f.mods, "rom_switch_cn/rom/2d/spr_sel_pvtmb.farc"))
        #expect(album == cn)
        let (name, data) = try farcUnpack(album)
        let added = try Atlas(data)
        #expect(name == "spr_sel_pvtmb.bin")
        #expect(added.blocks.prefix(4).elementsEqual(before.blocks))
        #expect(added.sprites.prefix(258).elementsEqual(before.sprites))
        #expect(added.nt == 5 && added.ns == 261)
        let table = try Data(contentsOf: appliedFile(f.mods, spritePath))
        let db = try SpriteDB(table, wide: true)
        for (i, code) in added.sprites.dropFirst(258).enumerated() {
            let entries = db.rows.filter { $0.name == "SPR_SEL_PVTMB_" + code }
            #expect(entries.map(\.info) == [(3915 << 15) | (258 + i)])
            let archive = try Data(contentsOf: appliedFile(f.mods, "rom_switch/rom/2d/spr_sel_pv\(code).farc"))
            #expect(try Atlas(farcUnpack(archive).1).ns == 3)
        }
        // 内核版本和镜像都相同，换底时只跟随本次成员的有无，不能叠两份图。
        #expect(!db.groups.contains { $0.name == tileGroup })
        let plain = try DeviceFixture()
        let separate = DeviceLibrary(root: f.mods, base: plain.library.base, catalog: plain.library.catalog)
        _ = try separate.reapply(mounted: [])
        let folder = try appliedFolder(f.mods)
        let doc = try JSON.read(folder.appendingPathComponent("result.json").path)
        #expect(try doc["base"].text == plain.library.base.androidKey())
        let map = try String(contentsOf: folder.appendingPathComponent("files.map"), encoding: .utf8)
        #expect(!map.contains("spr_sel_pvtmb.farc"))
        let extra = try Atlas(farcUnpack(Data(contentsOf: appliedFile(f.mods, tileArchive))).1)
        #expect(extra.sprites == Array(added.sprites.suffix(3)))
        _ = try f.library.reapply(mounted: [])
        #expect(try Data(contentsOf: appliedFile(f.mods, albumPath)) == album)
        let current = try appliedFolder(f.mods)
        var bad = original
        bad[bad.count - 1] ^= 1
        try bad.write(to: f.library.base.inputs.jp.appendingPathComponent("spr_sel_pvtmb.bin"))
        #expect(throws: ModKitError.self) { try f.library.apply(mounted: []) }
        #expect(try appliedFolder(f.mods) == current)
        #expect(try Data(contentsOf: appliedFile(f.mods, albumPath)) == album)
    }

    @Test func privateMemberBeforePublish() throws {
        defer { try? FileManager.default.removeItem(at: root) }
        let file = root.appendingPathComponent("spr_sel_pvtmb.bin")
        try Data("wrong".utf8).writeFile(file)
        let out = root.appendingPathComponent("base")
        try Data([9]).writeFile(out.appendingPathComponent("previous/proof"))
        let image = androidRomFixture(["A/t": Data([1])])
        try image.writeFile(root.appendingPathComponent("romfs.img"))
        try androidManifestFixture(["romfs": image]).writeFile(root.appendingPathComponent("images.tsv"))
        let error = #expect(throws: ModKitError.self) {
            try buildAndroidBase(images: root, profile: root, selected: [], kit: "test", out: out, jp: root)
        }
        #expect(error?.message.contains("spr_sel_pvtmb.bin") == true)
        #expect(try FileManager.default.contentsOfDirectory(atPath: out.path) == ["previous"])
    }

    @Test func rgbaSheetBounds() throws {
        let rect = rectangle(0, 2, 2, 128, 64, 132, 68)
        let tile: Tile = (texture(132, 68, 2, Data(repeating: 91, count: 132 * 68 * 4)), rect)
        for (count, width, height) in [(21,512,512), (22,1024,512), (49,1024,512), (50,1024,1024),
                                      (54,1024,1024), (105,1024,1024), (106,2048,1024), (225,2048,1024)] {
            let (page, rows) = try sheet(Array(repeating: tile, count: count), 7)
            #expect(try page.words(20, 3) == [width, height, 2])
            let last = try SpriteBounds(rows[count - 1])
            #expect(last.texture == 7)
            #expect(Int(last.x) == ((count - 1) % (width / 132)) * 132 + 2)
            #expect(Int(last.y) == ((count - 1) / (width / 132)) * 68 + 2)
        }
    }

    @Test func correctBeforeWidening() throws {
        let groups = [SpriteGroup(10, "A", "a.bin", 0), SpriteGroup(11, "B", "b.bin", 1)]
        let source = try SpriteDB(groups, [SpriteRow(5, "ABC", 0x10010022)]).serialized()
        let change: JSON = ["row": .int(0), "oldId": .int(5), "oldName": .string("ABC"),
                            "newId": .int(12), "newName": .string("ABC2")]
        let result = try correctedSprites(source, changes: [change])
        #expect(result.rows == [SpriteRow(12, "ABC2", 0x10010022)])
        #expect(try SpriteDB(result.wideSerialized(), wide: true).rows == [SpriteRow(12, "ABC2", 0x10008022)])
        for field: JSON in [["oldId": .int(99)], ["oldName": .string("other")], ["row": .int(1)]] {
            let bad = try change.merging(field)
            #expect(throws: ModKitError.self) { try correctedSprites(source, changes: [bad]) }
        }
    }
}
