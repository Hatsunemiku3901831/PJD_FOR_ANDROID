import Foundation
import Testing
@testable import PJDModKit

// 真包只测场景入口。歌表投影取原日期、实际槽、有效谱和已换封装的影片。
// 封面、文字、衣装的转换另有验收，不能用它们的成败代替这里的逐首判断。
struct AndroidSceneSamplesTests {
    @Test func convert() throws {
        guard let name = ProcessInfo.processInfo.environment["PJD_SCENE_SAMPLE"] else {
            #expect(try pvName(1101) == "pv_1101")
            return
        }
        let request = try JSON.read(name)
        let out = try URL(fileURLWithPath: request["target"].text)
        if let images = request.get("images") {
            let result = try buildAndroidBase(images: URL(fileURLWithPath: images.text),
                                              profile: URL(fileURLWithPath: request["profile"].text),
                                              selected: request["selected"].strings, kit: request["kit"].text, out: out)
            try result.save(name + ".answer")
            return
        }
        let library = try DeviceLibrary(mods: out.appendingPathComponent("library"),
                                        base: URL(fileURLWithPath: request["base"].text))
        let base = library.base
        let pack = try inspectedPack(URL(fileURLWithPath: request["source"].text))
        if pack.folder.lastPathComponent == "EdenF2ndPack" {
            // 本机实物带前缀。另在暂存中只改场景表名，其他原件仍从原目录读取。
            let view = out.appendingPathComponent("plain")
            let path = "rom/mod_pv_field.txt"
            try Data(contentsOf: pack.folder.appendingPathComponent(path)).writeFile(view.appendingPathComponent("rom/pv_field.txt"))
            let index = try JSON.object(inventory(pack.folder.path).map { file -> (String, JSON) in
                file == path ? ("rom/pv_field.txt", [:]) : (file, ["from": .string("pack")])
            })
            let source = try AndroidUpdate(folder: view, config: pack.config, index: index) { _ in pack.folder }
            let plain = try AndroidInput(source, name: "plain", originals: view)
            #expect(plain.sceneFields == pack.sceneFields && plain.sceneFields.count == 3)
        }
        let selection: JSON = [
            "id": .string(pack.id), "name": .string(pack.files.title), "enabled": .bool(true),
            "songs": .array(try pack.songRows { _ in }),
        ]
        let ledger = try AndroidLedger(songs: base.doc["ledger"].items)
        let plan = try AndroidSongPlan(library: library, previous: ledger, packs: [selection],
                                       storage: AndroidStorage(library))
        let allowed = try Set(request["numbers"].items.map { try $0.integer })
        let selected = try plan.packs[0]["songs"].items.filter { row in
            try row["status"].text == "ok" && allowed.contains(row["original"].integer)
        }
        try #require(selected.count == allowed.count)
        let facts = try SceneFacts(base.files, DeviceFacts(base.files))
        var materials = SampleSceneFiles(out: out)
        for row in selected { try materials.include(pack, row) }
        let core = try request.get("core").map { try inspectedPack(URL(fileURLWithPath: $0.text)) }
        if let core {
            try #require(core.core != nil && core.tracks.isEmpty && core.sceneFields.isEmpty)
        }
        try materials.write(pack, facts: facts, songs: selected, core: core)
    }
}

private struct SampleSceneFiles {
    let out: URL
    var fields = SongFields(), files = SongFields()
    var scenes = [SceneSong]()
    var slots = [String: (slot: Int, movie: Bool)]()

    mutating func include(_ input: AndroidInput, _ row: JSON) throws {
        let slot = try row["slot"].integer, id = try row["id"].text, original = try row["original"].integer
        let item = try #require(input.tracks.first { $0.pid == id })
        let old = try pvName(original), new = try pvName(slot), movieName = "rom/movie/\(new).mp4"
        var raw = item.song
        let (movie, _) = try deviceBackground(item, files: input.files, out: out.appendingPathComponent("films/" + id))
        let picked = try PickedCharts(&raw, pv: original, files: input.files, movie: movie != nil, out: nil)
        let charts = picked.charts.map { ($0.source, $0.name.replacing(old, with: new, maxReplacements: 1)) }
        let label = new + "."
        fields[label + "date"] = raw["date"]
        for (key, value) in raw where key.hasPrefix("lyric") { fields[label + key] = value }
        for (key, value) in raw where key.hasPrefix("difficulty.") {
            if key.hasSuffix(".edition") || key.hasSuffix(".length") { fields[label + key] = value }
            if key.hasSuffix(".script_file_name") {
                fields[label + key] = value.replacing(old, with: new, maxReplacements: 1)
            }
        }
        if let movie {
            fields[label + "movie_file_name"] = movieName
            fields[label + "movie_surface"] = raw["movie_surface"] ?? "FRONT"
            fields[label + "movie_pv_type"] = raw["movie_pv_type"] ?? "ONLY"
            files["rom_switch/" + movieName] = "films/\(id)/" + movie.file.lastPathComponent
        }
        for (source, target) in charts {
            let path = "rom_switch/" + target
            let adjusted = try remapLyrics(input.files.read(source), using: picked.lyricEdits[source] ?? [:])
            let chart = try backgroundChart(adjusted, movie: movie != nil, still: movie == nil)
            try chart.writeFile(out.appendingPathComponent(path))
            files[path] = path
        }
        slots[id] = (slot, movie != nil)
        scenes.append(SceneSong(id: id, original: original, slot: slot, rows: raw, dropped: raw,
                                field: picked.sceneSlots.select(input.sceneFields[original, default: [:]]),
                                movie: movie != nil,
                                movieOnly: raw["movie_pv_type"] == "ONLY", charts: charts,
                                lyricEdits: picked.lyricEdits, hasScene: picked.hasScene))
    }

    mutating func write(_ input: AndroidInput, facts: SceneFacts, songs: [JSON], core: AndroidInput?) throws {
        let database = out.appendingPathComponent(databasePath)
        try propertyData(fields).writeFile(database)
        files[databasePath] = databasePath
        let ready = out.appendingPathComponent("ready")
        let packs = [input] + (core.map { [$0] } ?? [])
        func project(_ writing: Bool) throws -> SceneLayerPlan {
            let requests = packs.map { pack in
                let dir = ready.appendingPathComponent("scenes/" + pack.id)
                return SceneRequest(pack.files, songs: pack.id == input.id ? scenes : [], out: writing ? dir : nil)
            }
            let result = try convertScenes(requests, facts: facts, step: { _, _, _, _ in })
            return try scenePlan(packs.map { ($0.id, $0.files.title, result[$0.id]!.part) })
        }
        let preview = try project(false)
        let plan = try project(true)
        if let core {
            try JSON.string(core.id).save(out.appendingPathComponent("provider.json").path)
        }
        let layer = out.appendingPathComponent("layer")
        if !plan.songs.isEmpty {
            var references = SongFields()
            let out = self.out
            _ = try sceneLayer(plan, ready: ready, songs: slots, database: database, bones: facts.bones,
                               out: layer, base: "sample") { _, game, source, _ in
                references[String(game.dropFirst())] = String(source.path.dropFirst(out.path.count + 1))
            }
            files.merge(references) { _, new in new }
            let root = layer.appendingPathComponent("romfs")
            for path in try inventory(root.path) { files[path] = "layer/romfs/" + path }
        }
        func modes(_ value: SceneLayerPlan) -> JSON {
            .object(slots.map { key, pair in
                let state = value.states[key]
                return (key, ["shown": .string(state?.shown == true ? "3d" : pair.movie ? "movie" : "cover"),
                              "notes": .strings(state?.notes ?? [])])
            })
        }
        try sceneEvidence(out, preview: modes(preview), after: modes(plan), songs: songs, files: files)
    }
}
