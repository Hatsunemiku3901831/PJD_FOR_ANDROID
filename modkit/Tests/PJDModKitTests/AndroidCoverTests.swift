import Foundation
import Testing
@testable import PJDModKit

struct AndroidCoverTests {
    let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    var file: URL { root.appendingPathComponent("rom/2d/spr_sel_pv007.farc") }

    func bands(_ count: Int, stored: Bool = false) -> Data {
        let red = Data.words(Array(repeating: 0xff0000ff, count: count))
        let blue = Data.words(Array(repeating: 0xffff0000, count: count))
        return stored ? blue + red : red + blue
    }

    func writeCover(_ name: String = "LOGO", _ row: Data? = nil) throws {
        let full = rectangle(1, 0, 0, 16, 8, 16, 8)
        let images = [("A", texture(8, 8, 2, bands(32, stored: true))),
                      ("B", texture(16, 8, 2, bands(64, stored: true)))]
        let sprites = ["BG", "JK", "LOGO"].map { kind in
            let valid = kind == "JK" ? rectangle(0, 0, 0, 8, 8, 8, 8) : full
            return ("SONG_\(kind)007", kind == name ? row ?? valid : valid)
        }
        try farcPack("cover.bin", spriteData(images, sprites)).writeFile(file)
    }

    func writeTile() throws {
        let image = texture(128, 64, 2, bands(4096, stored: true))
        let raw = spriteData([("T", image)], [("007", rectangle(0, 0, 0, 128, 64, 128, 64))])
        try farcPack("tile.bin", raw).writeFile(root.appendingPathComponent("rom/2d/spr_sel_pvtmb.farc"))
    }

    func files() throws -> DevicePackFiles { try DevicePackFiles(root, config: [:], roots: [root]) }

    @Test func fullLogo() throws {
        defer { try? FileManager.default.removeItem(at: root) }
        try writeCover()
        let expected = try deviceArt([root], pv: 7).cover
        try writeCover("LOGO", rectangle(1, 0, 0, 16, 8, 16, 8, bad: true))
        #expect(try deviceArt([root], pv: 7).cover == expected)
        var row = rectangle(1, 2, 2, 16, 8, 16, 8)
        row.put(16, [0x3f400000, 0x3f400000])
        try writeCover("LOGO", row)
        let output = try deviceArt([root], pv: 7).cover
        #expect(output == expected)
        let art = try Artwork(output)
        #expect(try art.decode("SONG_LOGO007").2 == bands(64))
        #expect(art.sprites[2].bounds.uv == [0, 0, 1, 1])
    }

    @Test func rejectBounds() throws {
        defer { try? FileManager.default.removeItem(at: root) }
        let shifted = rectangle(1, 2, 2, 16, 8, 16, 8)
        var zero = shifted
        zero.put(8, [0, 0])
        for (kind, row) in [("BG", shifted), ("JK", shifted), ("LOGO", zero),
                            ("LOGO", rectangle(1, 3, 2, 16, 8, 16, 8)),
                            ("LOGO", rectangle(1, 2, 2, 15, 8, 16, 8)),
                            ("LOGO", rectangle(1, 2, 2, 17, 8, 16, 8))] {
            try writeCover(kind, row)
            let error = #expect(throws: ModKitError.self) { try deviceArt([root], pv: 7) }
            #expect(error?.message == "封面图的格式不认识")
        }
    }

    @Test func combinations() throws {
        defer { try? FileManager.default.removeItem(at: root) }
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        let blank = try androidArt(files(), pv: 7)
        #expect(blank.note == "没有封面，用了占位图")
        _ = try Jacket(blank.cover)
        try (Data("FARC".utf8) + Data([0,0,0,4,0,0,0,6])).writeFile(file)
        let locked = try androidArt(files(), pv: 7)
        #expect(locked.note == "封面是加密的，用了占位图")
        #expect(locked.cover == blank.cover && locked.thumbs == blank.thumbs)
        try Data([1]).write(to: file)
        #expect(try androidArt(files(), pv: 7).note == "封面图的格式不认识，用了占位图")
        try writeTile()
        let tile = try androidArt(files(), pv: 7)
        #expect(try Artwork(tile.thumbs).decode("007").2 == bands(4096))
        let jacket = try Jacket(tile.cover)
        #expect(jacket.width == 128 && jacket.height == 128)
        #expect(jacket.pixels == Data(count: 16384) + bands(4096) + Data(count: 16384))
        try writeCover()
        let both = try androidArt(files(), pv: 7)
        #expect(both.note == nil && both.thumbs == tile.thumbs)
        #expect(try Jacket(both.cover).pixels == bands(32))
        try FileManager.default.removeItem(at: root.appendingPathComponent("rom/2d/spr_sel_pvtmb.farc"))
        let single = try androidArt(files(), pv: 7)
        #expect(single.cover == both.cover && single.thumbs != both.thumbs)
        #expect(try deviceArt([root], pv: 7).thumbs == single.thumbs)
    }

    @Test func splitNames() throws {
        defer { try? FileManager.default.removeItem(at: root) }
        let dir = root.appendingPathComponent("rom/2d")
        let rect = rectangle(0, 0, 0, 128, 64, 128, 64)
        func put(_ file: String, _ title: String, _ pixels: Data) throws {
            let raw = spriteData([("T", texture(128, 64, 2, pixels))], [(title, rect)])
            try farcPack(file + ".bin", raw).writeFile(dir.appendingPathComponent(file + ".farc"))
        }
        func pixels() throws -> Data { try Artwork(androidArt(files(), pv: 7).thumbs).decode("007").2 }
        // _EX 可以单独用，仍要先找齐所有分集的普通图。
        try put("a", "007_EX", bands(4096))
        #expect(try pixels() == bands(4096, stored: true))
        try put("b", "SPR_SEL_PVTMB_007", bands(4096, stored: true))
        #expect(try pixels() == bands(4096))
        try put("c", "arbitrary", bands(4096))
        let table = SpriteDB([SpriteGroup(2, "OTHER", "c.bin", 0)], [SpriteRow(9, "SPR_SEL_PVTMB_007", 0)])
        try table.serialized().writeFile(dir.appendingPathComponent("mod_spr_db.bin"))
        #expect(try pixels() == bands(4096, stored: true))
        try put("c", "arbitrary", Data(count: 16))
        #expect(try pixels() == bands(4096))
        // 重复路径选高优先级根。
        let other = root.appendingPathComponent("other")
        try put("z", "007", Data(count: 128 * 64 * 4))
        try writeCover()
        try Data([0]).writeFile(other.appendingPathComponent("rom/2d/spr_sel_pv007.farc"))
        let indexed = try DevicePackFiles(root, config: [:], roots: [root, other])
        #expect(try androidArt(indexed, pv: 7).note == nil)
    }

    @Test func independent() throws {
        defer { try? FileManager.default.removeItem(at: root) }
        try writeCover()
        try writeTile()
        let item = try androidArt(files(), pv: 7)
        let slots = [900, 901, 902, 903, 904, 905]
        let out = ProcessInfo.processInfo.environment["PJD_WIDE_CASE"].map { URL(fileURLWithPath: $0) }
        let db: SpriteDB
        if let out {
            db = try SpriteDB(Data(contentsOf: out.appendingPathComponent("original.bin")))
        } else {
            let fixture = try DeviceFixture()
            db = try withExtendedLifetime(fixture) { try SpriteDB(Data(contentsOf: fixture.library.base.inputs.sprites)) }
        }
        let applied = try appendArt(db, nil, slots.map { (7, $0, item.cover, item.thumbs) }, jpShape, wide: true)
        let wide = try SpriteDB(#require(applied.first { $0.0 == spritePath }).1, wide: true)
        let group = try #require(wide.groups.last)
        #expect(group.name == "SPR_SEL_PVTMB_MOD" && group.index == db.groups.count + 6)
        let album = try #require(applied.first { $0.0 == "rom_switch/rom/2d/spr_sel_pvtmb_mod.farc" })
        let tiles = try Artwork(album.1)
        #expect(tiles.textures.count == 1 && tiles.textures[0].levels[0].format == 9)
        for (index, slot) in slots.enumerated() {
            #expect(wide.rows.contains { $0.name == "SPR_SEL_PVTMB_\(slot)" && $0.info == group.index << 15 | index })
            let file = try #require(applied.first { $0.0.hasSuffix("/spr_sel_pv\(slot).farc") })
            #expect(try farcUnpack(file.1).1 == farcUnpack(item.cover).1)
            #expect(try tiles.decode(String(slot)).2 == bands(4096))
        }
        #expect(!applied.contains { $0.0 == albumPath })
        if let out {
            for (path, bytes) in applied { try bytes.writeFile(out.appendingPathComponent(path)) }
        }
    }

    @Test func thumbnailCapacity() throws {
        defer { try? FileManager.default.removeItem(at: root) }
        try writeCover()
        try writeTile()
        let item = try androidArt(files(), pv: 7)
        let fixture = try DeviceFixture()
        let base = try SpriteDB(Data(contentsOf: fixture.library.base.inputs.sprites))
        var full = base
        for i in base.groups.count..<8191 { full.groups.append(SpriteGroup(i, "G\(i)", "g\(i).bin", i)) }
        let failure = #expect(throws: ModKitError.self) {
            try appendArt(full, nil, [(7, 1, item.cover, item.thumbs)], jpShape, wide: true)
        }
        #expect(failure?.message.contains("还差 1 组") == true)
    }

    @Test func thumbnailLifecycle() throws {
        let f = try DeviceFixture()
        let source = try f.pack("demo", charts: [1, 2], first: 1200)
        let report = try f.library.importSource(source, available: .max, media: f.media, imported: "fixture")
        let pack = try #require(report["packs"].items.first)
        let id = try pack["id"].text
        let slots = try pack["songs"].items.map { try $0["slot"].integer }.sorted()
        #expect(slots.count == 2 && slots.allSatisfy { (1...999).contains($0) })
        try f.library.apply(mounted: [])
        let current = try appliedFolder(f.mods)
        let archive = try appliedFile(f.mods, "rom_switch/rom/2d/spr_sel_pvtmb_mod.farc")
        let first = try Data(contentsOf: archive)
        #expect(try Artwork(first).sprites.map(\.name) == slots.map { String(format: "%03d", $0) })
        try f.library.setEnabled(id, enabled: false)
        try f.library.apply(mounted: [current.lastPathComponent])
        let off = try appliedFolder(f.mods)
        #expect(exists(archive) && !exists(off.appendingPathComponent("files.map")))
        for table in AndroidResult.tables { #expect(try Data(contentsOf: off.appendingPathComponent(table)).isEmpty) }
        try f.library.setEnabled(id, enabled: true)
        try f.library.apply(mounted: [])
        #expect(!exists(current) && !exists(off))
        #expect(try Data(contentsOf: appliedFile(f.mods, "rom_switch/rom/2d/spr_sel_pvtmb_mod.farc")) == first)
    }

    @Test func spriteLimit() throws {
        let names = (0..<8191).map { SpriteGroup($0, "G\($0)", "\($0).bin", $0) }
        var patch = try [spritePath: SpriteDB(names, [SpriteRow(0, "S", 0)]).serialized()]
        try registerStills(["SPR_FIRST"], in: &patch, wide: true)
        let old = patch
        let error = #expect(throws: ModKitError.self) {
            try registerStills(["SPR_TWO", "SPR_THREE"], in: &patch, wide: true)
        }
        #expect(error?.message.contains("还差 2 组") == true)
        #expect(old == patch)
    }

    @Test func bc5() throws {
        // 两块亮度、透明度按倒置行排列。第二级为中性色度。
        func block(_ first: UInt8, _ second: UInt8) -> Data {
            Data([first, 0, 0, 0, 0, 0, 0, 0, second, 0, 0, 0, 0, 0, 0, 0])
        }
        let plane = DeviceMip(width: 4, height: 8, format: 11, pixels: block(20, 33) + block(239, 255))
        let tint = DeviceMip(width: 2, height: 4, format: 11, pixels: block(128, 128))
        let tex = DeviceTexture(version: 4, levels: 2, faces: 1, flags: 0x101, mips: [plane, tint])
        let data = DeviceSprites(textures: ["T"], names: ["A"], images: DeviceTextures(tail: 0x1010101, items: [tex]),
                                 rows: [rectangle(0, 0, 0, 4, 8, 4, 8)], modes: [.words([0, 14])])
        let result = try Artwork(member: "a.bin", data: Data(data.parts.joined())).decode("A")
        let expected = Data.words(Array(repeating: 0xffefefef, count: 16) + Array(repeating: 0x21141414, count: 16))
        #expect(result.2 == expected)
        let short = spriteData([("T", texture(4, 8, 11, plane.pixels))], [("A", data.rows[0])])
        #expect(throws: ModKitError.self) { try Artwork(member: "b.bin", data: short) }
    }

    @Test func readFailure() throws {
        defer { try? FileManager.default.removeItem(at: root) }
        try writeCover()
        let indexed = try files()
        try FileManager.default.removeItem(at: file)
        #expect(throws: CocoaError.self) { try androidArt(indexed, pv: 7) }
    }
}
