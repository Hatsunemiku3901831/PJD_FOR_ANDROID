import Foundation
import Testing
@testable import PJDModKit

struct AndroidStillTests {
    private func song(_ fixture: DeviceFixture, _ folder: URL) throws -> JSON {
        let report = try fixture.library.importSource(folder, available: .max,
                                                       media: fixture.media, imported: "2026-12-24T00:00:00Z")
        let row = try #require(report["packs"].items.first?["songs"].items.first)
        try #require(row["status"].text == "ok", "\(row.pythonString)")
        return row
    }

    @Test func stillAndMovieHaveSameIdentity() throws {
        let f = try DeviceFixture()
        let input = try f.pack("song", charts: [1])
        let original = try digest(input.appendingPathComponent("rom/script/pv_101_easy.dsc").path)
        let row = try song(f, input), id = try row["id"].text
        let folder = f.mods.appendingPathComponent("ready/songs/" + id)
        let pack = try JSON.read(folder.appendingPathComponent("pack.json").path)
        #expect(try pack["requires"].strings == capabilities + ["relaxed-dsc", "still-background"])
        #expect(!FileManager.default.fileExists(atPath: folder.appendingPathComponent("movie/cover.mp4").path))
        let db = try Data(contentsOf: folder.appendingPathComponent("database/song.txt"))
        let fields = try #require(parsePV(db, "song.txt").songs[101])
        #expect(fields["field.length"] == "1")
        let group = try #require(fields["field.01.spr_set_back"])
        #expect(!fields.keys.contains { $0.hasPrefix("movie_") })
        let expected = Data.words([0x14050921,1,0,14,1,4,0,0,25,58,1200,6,1,120001,86000,0,220000,500,0,1,100000,32,0])
        #expect(try Data(contentsOf: folder.appendingPathComponent("charts/chart_1.dsc")) == expected)
        let chart = try row["charts"]["rom/script/pv_101_easy.dsc"]
        #expect(try chart["source"].text == original)
        #expect(try chart["revision"].text == sha256(expected))
        #expect(try chart["movie_ticks"].items.isEmpty)
        let choice: JSON = try ["id": .string(id), "slot": row["slot"], "lock": row["lock"]]
        let loaded = try loadPack(f.mods, choice: choice)
        #expect(try SongIdentity(loaded.catalog).revision == row["revision"].text)

        try f.library.apply(mounted: [])
        let layer = try JSON.read(f.mods.appendingPathComponent("current").path)["layer"].text
        let rom = f.mods.appendingPathComponent("Layers/\(layer)/romfs")
        let merged = try parsePV(Data(contentsOf: rom.appendingPathComponent(databasePath)), "pv_db").songs
        let slot = try row["slot"].integer
        #expect(merged[slot]?["field.01.spr_set_back"] == group)
        #expect(merged[slot]?["movie_file_name"] == nil)
        let sprites = try SpriteDB(Data(contentsOf: rom.appendingPathComponent(spritePath)), wide: true)
        let set = try #require(sprites.groups.first { $0.name == group })
        #expect(sprites.rows.contains { $0.name == group + "_IMAGE" && $0.info == set.index << 15 })
        let image = rom.appendingPathComponent("rom_switch/rom/2d/" + group.lowercased() + ".farc")
        let art = try Artwork(Data(contentsOf: image))
        #expect(art.member == set.file)
        let (width, height, pixels) = try art.decode("IMAGE")
        #expect(width == 1280 && height == 720)
        for (x, y) in [(0,0), (637,358), (642,361), (638,357), (641,362), (1279,719)] {
            #expect(try pixels.word(4 * (y * 1280 + x)) == 0xff000000)
        }
        for (x, y) in [(638,358), (641,361)] {
            #expect(try pixels.word(4 * (y * 1280 + x)) == 0xff0000ff)
        }
        let movie = DeviceMovieTests().mp4()
        try movie.writeFile(input.appendingPathComponent("rom/movie/pv_101.mp4"))
        let update = try song(f, input)
        #expect(try update["revision"].text == row["revision"].text)
        let changed = try JSON.read(folder.appendingPathComponent("pack.json").path)
        #expect(try changed["requires"].strings == capabilities + ["relaxed-dsc", "source-movie"])
        #expect(try Data(contentsOf: folder.appendingPathComponent("movie/cover.mp4")) == movie)
        #expect(!FileManager.default.fileExists(atPath: folder.appendingPathComponent("art/background.farc").path))
    }

    @Test func rejectsInvalidRequirements() throws {
        let f = try DeviceFixture()
        let source = try f.pack("song", charts: [1], fields: ["song_name=甲"])
        let item = try #require(discoverSongs(source).first)
        let job = try SongConversion(item, slot: .int(983), root: f.root, bindings: [:])
        let ready = f.root.appendingPathComponent("ready/songs/" + item.pid)
        let choice = try job.convert(media: f.media, movies: f.root.appendingPathComponent("movies"), out: ready)
        let direct = try JSON.read(ready.appendingPathComponent("pack.json").path)
        #expect(try direct["requires"].strings == capabilities + ["still-background"])
        #expect(try loadPack(f.root, choice: choice).catalog["title"].text == "甲")

        let row = try song(f, source), id = try row["id"].text
        let folder = f.mods.appendingPathComponent("ready/songs/" + id)
        let pack = try JSON.read(folder.appendingPathComponent("pack.json").path)
        for suffix in [["still-background","relaxed-dsc"], ["relaxed-dsc","source-movie","still-background"], ["relaxed-dsc"]] {
            let changed = try pack.merging(["requires": .strings(capabilities + suffix)])
            try changed.save(folder.appendingPathComponent("pack.json").path)
            let docs: JSON = try ["pack.json": changed, "songs.json": JSON.read(folder.appendingPathComponent("songs.json").path),
                                  "files.json": JSON.read(folder.appendingPathComponent("files.json").path)]
            let choice: JSON = try ["id": .string(id), "slot": row["slot"], "lock": .string(fingerprint(docs))]
            #expect(throws: ModKitError.self) { try loadPack(f.mods, choice: choice) }
        }
    }

    @Test func scalesDownWithBlackBorders() throws {
        // 纹理从下向上存。上半红色，下半半透明蓝色。
        let data = Data.words(Array(repeating: 0x80ff0000, count: 8 * 720) +
                              Array(repeating: 0xff0000ff, count: 8 * 720))
        let sheet = spriteData([("TEST", texture(8,1440,2,data))], [("SONG_JK101", rectangle(0,0,0,8,1440,8,1440))])
        let jacket = try Jacket(farcPack("fixture.bin", sheet))
        let (_, _, pixels) = try Artwork(jacket.stillArchive("test.bin")).decode("IMAGE")
        for (x, y, color) in [(637,0,0xff000000), (638,0,0xff0000ff), (641,359,0xff0000ff),
                              (638,360,0xff800000), (641,719,0xff800000), (642,719,0xff000000)] {
            #expect(try pixels.word(4 * (y * 1280 + x)) == color)
        }
    }
}
