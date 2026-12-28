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
        try FileManager.default.removeItem(at: files().thumbnails[0])
        let single = try androidArt(files(), pv: 7)
        #expect(single.cover == both.cover && single.thumbs != both.thumbs)
        #expect(try deviceArt([root], pv: 7).thumbs == single.thumbs)
    }

    @Test func readFailure() throws {
        defer { try? FileManager.default.removeItem(at: root) }
        try writeCover()
        let indexed = try files()
        try FileManager.default.removeItem(at: file)
        #expect(throws: CocoaError.self) { try androidArt(indexed, pv: 7) }
    }
}
