import Foundation
import Testing
@testable import PJDModKit

struct AndroidVideoTests {
    private let movie = "rom/movie/pv_101.usm", sound = "rom/sound/song/pv_101.ogg"
    private let vp9 = "5d705683eefc032a9b8ffc77f5e24469075e8ca122e02c63aeabf1989f69e929"
    private let avc = "bb25d3ba6a51444c92f131694e4e8a6fae8e996061cd632e820b86c3e78135fb"

    private func receive(_ f: DeviceFixture, _ name: String, _ bytes: Data, shared: Bool = false) throws -> JSON {
        let fields = ["another_song.length=2", "another_song.0.name=甲", "another_song.1.name=乙",
                      "another_song.1.song_file_name=rom/sound/song/pv_101_alt.ogg"]
        let folder = try f.pack(name, charts: [1], fields: fields)
        let audio = try Data(contentsOf: folder.appendingPathComponent(sound))
        try audio.writeFile(folder.appendingPathComponent("rom/sound/song/pv_101_ALT.ogg"))
        if shared {
            // 两份输入逐字节相同，独立的包身份只来自文件夹名。
            try Data("include = [\".\"]\n".utf8).write(to: folder.appendingPathComponent("config.toml"))
        }
        try bytes.writeFile(folder.appendingPathComponent(movie))
        let reply = try f.library.importSource(folder, available: .max, media: f.media, imported: "2026-12-28")
        let pack = try #require(reply["packs"].items.first)
        let index = try JSON.read(f.mods.appendingPathComponent("files/\(pack["input"].text)/index.json").path)
        #expect(try index[movie]["originalSha256"].text == sha256(bytes))
        return pack
    }

    @discardableResult
    private func apply(_ f: DeviceFixture, _ pack: JSON, _ expected: String) throws -> URL {
        try f.library.apply(mounted: [])
        let active = try f.library.list()["packs"].items.filter { try $0["enabled"].boolean }
        let rows = try active.flatMap { try $0["songs"].items }
        let selected = try rows.filter { try $0["status"].text == "ok" }
        try #require(selected.count == 1)
        let song = selected[0], id = try song["id"].text
        #expect(try id == pack["songs"].items[0]["id"].text)
        let path = try "files/\(pack["input"].text)/data/"
        let slot = try pvName(song["slot"].integer)
        let film = try appliedFile(f.mods, "rom_switch/rom/movie/\(slot).mp4")
        let audio = try appliedFile(f.mods, "rom_switch/rom/sound/song/\(slot).ogg")
        #expect(film.path == f.mods.appendingPathComponent(path + movie).path)
        #expect(audio.path == f.mods.appendingPathComponent(path + sound).path)
        let alternate = try appliedFile(f.mods, "rom_switch/rom/sound/song/\(slot)_alt.ogg")
        #expect(alternate.path == f.mods.appendingPathComponent(path + "rom/sound/song/pv_101_ALT.ogg").path)
        #expect(try digest(film.path) == expected)
        let key = try AndroidPreview(f.library).key
        let cache = f.mods.appendingPathComponent("cache/" + key)
        let declaration = try JSON.read(cache.appendingPathComponent("ready/songs/\(id)/files.json").path)
        #expect(try declaration["movie/cover.mp4"]["origin"].text == movie)
        #expect(try declaration["movie/cover.mp4"]["sha256"].text == expected)
        #expect(try declaration["audio/song.ogg"]["origin"].text == sound)
        let hashes = try Set([expected, digest(audio.path)])
        for folder in [cache, try appliedFolder(f.mods)] {
            for name in try inventory(folder.path) {
                #expect(try !hashes.contains(digest(folder.appendingPathComponent(name).path)), "多余副本 \(name)")
            }
        }
        return film
    }

    @Test func coversMovies() throws {
        // U11-VIDEO。三份不同内容都使用同一条原路径。
        let f = try DeviceFixture(), media = DeviceMovieTests()
        let a = try receive(f, "first", media.vp9())
        let b = try receive(f, "second", media.h264())
        let old = try apply(f, a, vp9)
        try f.library.setEnabled(a["id"].text, enabled: false)
        try apply(f, b, avc)
        let changed = media.vp9(second: 15000)
        let next = try receive(f, "first", changed)
        #expect(try !next["enabled"].boolean)
        let source = try f.mods.appendingPathComponent("files/\(next["input"].text)/data/" + movie)
        let ready = try digest(source.path)
        #expect(ready != vp9 && ready != avc && ready != sha256(changed))
        try apply(f, b, avc)
        try f.library.setEnabled(a["id"].text, enabled: true)
        try apply(f, next, ready)
        #expect(try digest(old.path) == vp9)
    }

    @Test func sharedMovie() throws {
        // U11-SHARED。删包后再应用前旧表与旧片仍可读。
        let f = try DeviceFixture(), bytes = DeviceMovieTests().h264()
        let a = try receive(f, "first", bytes, shared: true)
        let b = try receive(f, "second", bytes, shared: true)
        #expect(try a["input"].text == b["input"].text)
        #expect(try a["id"].text != b["id"].text)
        let old = try apply(f, a, avc)
        let map = try appliedFolder(f.mods).appendingPathComponent("files.map")
        let hash = try digest(map.path)
        try f.library.delete(a["id"].text)
        #expect(try digest(map.path) == hash)
        #expect(try digest(old.path) == avc)
        let kept = try apply(f, b, avc)
        #expect(kept == old)
        let index = try JSON.read(f.mods.appendingPathComponent("files/\(b["input"].text)/index.json").path)
        #expect(try index[movie]["originalSha256"].text == sha256(bytes))
        #expect(try index[movie]["sha256"].text == avc)
    }

    @Test func checkedOriginals() throws {
        let f = try DeviceFixture(), pack = try receive(f, "first", DeviceMovieTests().vp9())
        let original = try apply(f, pack, vp9)
        let source = try AndroidPack(pack, library: f.library)
        let cache = try f.mods.appendingPathComponent("cache/" + AndroidPreview(f.library).key)
        let id = try pack["songs"].items[0]["id"].text
        let folder = cache.appendingPathComponent("ready/songs/" + id)
        let path = folder.appendingPathComponent("files.json").path
        let files = try JSON.read(path), detail = try files["movie/cover.mp4"]
        let spec = try JSON.read(folder.appendingPathComponent("pack.json").path)
        let rows = try JSON.read(folder.appendingPathComponent("songs.json").path)
        func load(_ name: String, data: AndroidPack?) throws {
            let file = try detail.merging(["origin": .string(name)])
            let declarations = try files.merging(["movie/cover.mp4": file])
            try declarations.save(path)
            let docs: JSON = ["files.json": declarations, "pack.json": spec, "songs.json": rows]
            let choice: JSON = try ["id": .string(id), "slot": .int(983), "lock": .string(fingerprint(docs))]
            _ = try loadPack(cache, choice: choice, originals: data)
        }
        try load(movie, data: source)
        #expect(throws: ModKitError.self) { try load(movie, data: nil) }
        let bytes = try Data(contentsOf: original)
        try bytes.writeFile(source.data.appendingPathComponent("unlisted.usm"))
        for name in ["unlisted.usm", original.path, "../data/" + movie, "rom/./movie/pv_101.usm"] {
            #expect(throws: ModKitError.self) { try load(name, data: source) }
        }
        var bad = bytes
        bad[bad.count - 1] ^= 1
        try bad.write(to: original)
        #expect(throws: ModKitError.self) { try load(movie, data: source) }
    }

    @Test func standalone() throws {
        let f = try DeviceFixture(), folder = try f.pack("direct", charts: [1])
        let song = try #require(discoverSongs(folder).first)
        let job = try SongConversion(song, slot: .int(983), root: f.root, bindings: [:])
        let mp4 = DeviceMovieTests().mp4(), film = f.root.appendingPathComponent("film.mp4")
        try mp4.write(to: film)
        let ready = f.root.appendingPathComponent("ready/songs/" + song.pid)
        let choice = try job.convert(movie: film, report: [:], out: ready, source: true)
        let files = try JSON.read(ready.appendingPathComponent("files.json").path)
        #expect(try files.pairs.allSatisfy { $0.1.get("origin") == nil })
        _ = try loadPack(f.root, choice: choice)
        let layer = f.root.appendingPathComponent("layer")
        _ = try f.library.catalog.compose(f.root, out: layer, choices: [choice], bindings: [:], labels: [:])
        #expect(try Data(contentsOf: layer.appendingPathComponent("romfs/rom_switch/rom/movie/pv_983.mp4")) == mp4)
        let audio = layer.appendingPathComponent("romfs/rom_switch/rom/sound/song/pv_983.ogg")
        #expect(try digest(audio.path) == digest(folder.appendingPathComponent(sound).path))
    }
}
