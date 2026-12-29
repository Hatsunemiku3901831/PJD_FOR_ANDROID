import Foundation
import Testing
@testable import PJDModKit

struct AndroidStillTests {
    private func song(_ fixture: DeviceFixture, _ folder: URL) throws -> (row: JSON, cache: URL, converted: JSON, originals: AndroidPack) {
        let report = try fixture.library.importSource(folder, available: .max,
                                                       media: fixture.media, imported: "2026-12-24T00:00:00Z")
        let row = try #require(report["packs"].items.first?["songs"].items.first)
        try #require(row["status"].text == "ok", "\(row.pythonString)")
        // R08。导入只存原谱和清单。运行锁及写给游戏的谱面留到应用后核对。
        let pack = try report["packs"].items[0]
        #expect(try pack["skipped"].items.isEmpty)
        let original = try fixture.mods.appendingPathComponent("files/\(pack["input"].text)/data")
        let chart = "rom/script/pv_101_easy.dsc"
        #expect(try Data(contentsOf: original.appendingPathComponent(chart)) == Data(contentsOf: folder.appendingPathComponent(chart)))
        #expect(try row["charts"][chart]["revision"].text == digest(folder.appendingPathComponent(chart).path))
        #expect(row.get("lock") == nil)
        let preview = try AndroidPreview(fixture.library)
        let cache = fixture.mods.appendingPathComponent("cache/" + preview.key)
        #expect(!exists(cache))
        try fixture.library.apply(mounted: [])
        let doc = try JSON.read(cache.appendingPathComponent("Packs/\(pack["id"].text)/pack.json").path)
        let converted = try #require(doc["songs"].items.first)
        #expect(try converted["id"].text == row["id"].text)
        #expect(try converted["revision"].text == row["revision"].text)
        return (row, cache, converted, try AndroidPack(pack, library: fixture.library))
    }

    @Test func stillAndMovieHaveSameIdentity() throws {
        let f = try DeviceFixture()
        let input = try f.pack("song", charts: [1])
        let original = try digest(input.appendingPathComponent("rom/script/pv_101_easy.dsc").path)
        let (row, cache, converted, originals) = try song(f, input), id = try row["id"].text
        let folder = cache.appendingPathComponent("ready/songs/" + id)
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
        let chart = try converted["charts"]["rom/script/pv_101_easy.dsc"]
        #expect(try chart["source"].text == original)
        #expect(try chart["revision"].text == sha256(expected))
        #expect(try chart["movie_ticks"].items.isEmpty)
        let choice: JSON = try ["id": .string(id), "slot": row["slot"], "lock": converted["lock"]]
        let loaded = try loadPack(cache, choice: choice, originals: originals)
        #expect(try SongIdentity(loaded.catalog).revision == row["revision"].text)

        // U11。合表与缓存中的静态图都应能通过同一张路径表打开。
        let merged = try parsePV(Data(contentsOf: appliedFile(f.mods, databasePath)), "pv_db").songs
        let slot = try row["slot"].integer
        #expect(merged[slot]?["field.01.spr_set_back"] == group)
        #expect(merged[slot]?["movie_file_name"] == nil)
        let sprites = try SpriteDB(Data(contentsOf: appliedFile(f.mods, spritePath)), wide: true)
        let set = try #require(sprites.groups.first { $0.name == group })
        #expect(sprites.rows.contains { $0.name == group + "_IMAGE" && $0.info == set.index << 15 })
        let image = try appliedFile(f.mods, "rom_switch/rom/2d/" + group.lowercased() + ".farc")
        let art = try Artwork(Data(contentsOf: image))
        #expect(art.member == set.file)
        // 纹理尺寸正确时，误写 1080p 仍会让 720p 背景只占左上角。
        let modes = try art.data.word(28)
        #expect(try art.data.words(modes, 2) == [0, 13])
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
        // R08。换片源后重新应用，不能在旧缓存上直接覆盖。
        let (update, next, _, replacement) = try song(f, input)
        #expect(next != cache)
        let updated = next.appendingPathComponent("ready/songs/" + id)
        #expect(try update["revision"].text == row["revision"].text)
        let changed = try JSON.read(updated.appendingPathComponent("pack.json").path)
        #expect(try changed["requires"].strings == capabilities + ["relaxed-dsc", "source-movie"])
        #expect(!exists(updated.appendingPathComponent("movie/cover.mp4")))
        let mapped = try appliedFile(f.mods, "rom_switch/rom/movie/\(pvName(slot)).mp4")
        #expect(mapped.path == replacement.data.appendingPathComponent("rom/movie/pv_101.mp4").path)
        #expect(try Data(contentsOf: mapped) == movie)
        #expect(!FileManager.default.fileExists(atPath: updated.appendingPathComponent("art/background.farc").path))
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

        let (row, cache, _, originals) = try song(f, source), id = try row["id"].text
        let folder = cache.appendingPathComponent("ready/songs/" + id)
        let pack = try JSON.read(folder.appendingPathComponent("pack.json").path)
        for suffix in [["still-background","relaxed-dsc"], ["relaxed-dsc","source-movie","still-background"], ["relaxed-dsc"]] {
            let changed = try pack.merging(["requires": .strings(capabilities + suffix)])
            try changed.save(folder.appendingPathComponent("pack.json").path)
            let docs: JSON = try ["pack.json": changed, "songs.json": JSON.read(folder.appendingPathComponent("songs.json").path),
                                  "files.json": JSON.read(folder.appendingPathComponent("files.json").path)]
            let choice: JSON = try ["id": .string(id), "slot": row["slot"], "lock": .string(fingerprint(docs))]
            #expect(throws: ModKitError.self) { try loadPack(cache, choice: choice, originals: originals) }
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
