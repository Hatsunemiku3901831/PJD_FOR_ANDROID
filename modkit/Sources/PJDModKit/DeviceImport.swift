import Foundation

package typealias DeviceProgress = (String, Int, Int, Int) -> Void

extension DeviceLibrary {
    // 按预览已经选定的歌和号生成一次缓存，不重新排包或试发号。
    func convert(_ sources: AndroidSources, ledger: AndroidLedger, reuse: SceneReuse) throws {
        let packs = sources.packs
        guard !packs.isEmpty else { return }
        let work = try temporary()
        defer { try? FileManager.default.removeItem(at: work) }
        let facts = try catalog.facts()
        var batch = AndroidBatch(work: work), written = 0
        var entries = [DevicePackage]()
        for source in packs {
            try AndroidWork.check()
            let input = source.input
            let rows = try source.doc["songs"].items
            let assigned = try assignedFiles(input, songs: rows, facts: SceneFacts(base.files, facts))
            let out = work.appendingPathComponent(input.id)
            try FileManager.default.createDirectory(at: out, withIntermediateDirectories: false)
            var pack = DevicePackage(input: input, work: out, source: source.doc, sharedScene: assigned.shared)
            let (parts, clothes) = try convertParts(input.files, assigned: assigned.paths, pack: &pack,
                                                    facts: facts, batch: batch, work: out, written: &written)
            pack.parts = parts
            if let clothes { batch.costumes = clothes }
            batch.packs.append(try pack.report)
            entries.append(pack)
        }
        let japanese = try catalog.inputs.costumes(catalog.product.rom, assets: [:])
        try edit { update in
            try ledger.save(to: &update)
            var selected = [String: [SceneSong]]()
            for index in entries.indices {
                try entries[index].convertSongs(batch, sources: sources, japanese: japanese, written: &written)
                let pack = entries[index], songs = try pack.sceneSongs()
                if songs.contains(where: \.isScene) { selected[pack.input.id] = songs }
            }
            var requests = [SceneRequest]()
            for pack in entries {
                let songs = selected[pack.input.id]
                guard songs != nil || pack.sharedScene ||
                    (!selected.isEmpty && pack.source.get("scene")?.truth == true) else { continue }
                requests.append(try SceneRequest(pack.input, doc: pack.source, songs: songs ?? [],
                                                 out: pack.work.appendingPathComponent("scenes")))
            }
            let scenes = try convertScenes(requests, facts: SceneFacts(base.files, facts), reuse: reuse) {
                try AndroidWork.step($0, $1, $2, written + $3)
            }
            for var pack in entries {
                if let result = scenes[pack.input.id] { try pack.saveScenes(result, written: &written) }
                if pack.rows.isEmpty && pack.parts.isEmpty { continue }
                try store(pack.report, replacing: nil, costumes: nil, work: pack.work, update: &update)
            }
            if let costumes = batch.costumes { try update.save(costumes, as: "costumes.json") }
        }
    }

    private func convertParts(_ files: DevicePackFiles, assigned paths: Set<String>, pack: inout DevicePackage,
                              facts: DeviceFacts, batch: AndroidBatch, work: URL, written: inout Int) throws -> ([(String, JSON)], JSON?) {
        var assigned = paths
        let others = batch.packs
        var items = [JSON](), sets = [JSON](), textures = [JSON](), owners = [(String, JSON)]()
        for other in others {
            let id = try other["id"].text
            for key in ["costumes", "resources"] where other.get("parts")?.get(key) != nil {
                let part = try JSON.read(batch.part(key, id: id).path)
                let numbers = try part["numbers"]
                textures.append(try numbers["textures"])
                if key == "costumes" {
                    items.append(try numbers["items"])
                    sets.append(try numbers["sets"])
                    let name = try JSON.string(displayName(other))
                    for row in try part["sets"].items {
                        let group = try row.items
                        owners.append((try group[1].text.uppercased(), name))
                        owners.append((try "objset/" + group[4].text.lowercased(), name))
                    }
                }
            }
        }
        var parts = [(String, JSON)](), costumes: JSON?
        func step(_ stage: String, _ done: Int, _ total: Int, _ bytes: Int) throws {
            try AndroidWork.step(stage, done, total, written + bytes)
        }
        func save(_ part: JSON, to out: URL) throws {
            let path = out.appendingPathComponent("part.json").path
            try part.save(path)
            parts.append((out.lastPathComponent, .string(try digest(path))))
            written += try deviceSize(out, directory: true)
        }
        if files.costumes {
            let path = root.appendingPathComponent("costumes.json")
            let ledger = try batch.costumes ?? (exists(path) ? JSON.read(path.path) : .null)
            let live = try Set(others.map { try $0["id"].text })
            let taken: JSON = ["items": .array(items), "sets": .array(sets), "textures": .array(textures)]
            let out = work.appendingPathComponent("costumes")
            let (answer, part) = try convertCostumes(files, facts: facts, glyphs: catalog.font.tables[18]!,
                                                     out: out, ledger: ledger, live: live, taken: taken,
                                                     others: .object(owners), onFiles: { assigned.formUnion($0) }, step: step)
            pack.costumes = try answer["costumes"].items
            pack.items = try answer["items"].items
            if let part {
                try save(part, to: out)
                costumes = try answer["ledger"]
                textures.append(try part["numbers"]["textures"])
            }
        }
        do {
            let out = work.appendingPathComponent("resources")
            let (answer, part) = try convertResources(files, facts: facts, out: out, taken: .array(textures),
                                                      costumes: files.costumes, assigned: assigned, step: step)
            pack.resources = try answer["resources"].items
            pack.skipped = try answer["skipped"].items
            pack.notes += try answer["notes"].items
            if let part { try save(part, to: out) }
        }
        return (parts, costumes)
    }

    func store(_ doc: JSON, replacing old: JSON?, costumes: JSON?, work: URL,
               update: inout DeviceUpdate) throws {
        let id = try doc["id"].text
        if let costumes { try update.save(costumes, as: "costumes.json") }
        if let old { try update.removePack(old) }
        let directory = work.appendingPathComponent("pack")
        try doc.save(directory.appendingPathComponent("pack.json").path)
        try update.move(directory, to: "Packs/" + id)
        for song in try doc["songs"].items where try song["status"].text == "ok" {
            let path = try "ready/songs/" + song["id"].text
            try update.move(work.appendingPathComponent(path), to: path)
        }
        for key in ["costumes", "resources", "scenes"] where doc.get("parts")?.get(key) != nil {
            try update.move(work.appendingPathComponent(key), to: "ready/\(key)/\(id)")
        }

    }

}

func importReason(_ error: Error) -> String {
    (error as? ModKitError)?.message ?? error.localizedDescription
}

func deviceSize(_ url: URL, directory: Bool) throws -> Int {
    let files = directory ? try inventory(url.path).map { url.appendingPathComponent($0) } : [url]
    return try files.reduce(0) { try $0 + $1.resourceValues(forKeys: [.fileSizeKey]).fileSize! }
}

private struct DevicePackage {
    let input: AndroidInput, work: URL, source: JSON, sharedScene: Bool
    var parts = [(String, JSON)]()
    var rows = [JSON](), costumes = [JSON](), items = [JSON]()
    var resources = [JSON](), skipped = [JSON](), notes = [JSON]()
    var scenes = [(SceneKind, Int)]()
    var prepared = [String: (song: DeviceSong, movie: Bool)]()

    var report: JSON {
        get throws {
            var info: JSON = try [
                "id": .string(input.id), "name": source["name"], "author": source["author"],
                "version": source["version"], "songs": .array(rows), "enabled": .bool(true),
                "costumes": .array(costumes), "items": .array(items), "resources": .array(resources),
                "skipped": .array(skipped), "notes": .array(notes), "parts": .object(parts),
            ]
            if !scenes.isEmpty {
                info = try info.merging(["scenes": .object(scenes.map { ($0.0.rawValue, .int($0.1)) })])
            }
            return info
        }
    }

    mutating func convertSongs(_ batch: AndroidBatch, sources: AndroidSources,
                               japanese: [String:Set<Int>], written: inout Int) throws {
        let selected = try source["songs"].items.filter { try $0["status"].text == "ok" }
        let songs = Dictionary(uniqueKeysWithValues: input.tracks.map { ($0.pid, $0) })
        for (index, row) in selected.enumerated() {
            try AndroidWork.step("转制", index, selected.count, written)
            let id = try row["id"].text
            guard let item = songs[id] else { throw ModKitError("《\(input.files.title)》缺少 \(id)") }
            let presentation = try sources.presentation(item, row: row)
            let song = DeviceTrack(item: presentation.song)
            do {
                let (entry, scene) = try autoreleasepool {
                    try song.convert(row, folder: input.folder, files: input.files, work: work,
                                     sources: sources, presentation: presentation.files,
                                     media: batch.work.appendingPathComponent("media")) { role, cos, _ in
                        try batch.binding(role, cos, japanese: japanese)
                    }
                }
                if let fixed = AndroidNumbers.eden[song.original], fixed.id == id, try entry["lock"].text != fixed.lock {
                    notes.append(.string("\(id) 内容与固定表的 lock 不同，沿用固定曲号和成绩身份"))
                }
                for (_, ref) in try entry["bindings"].pairs where ref.get("package") == nil && ref.get("module") == nil {
                    let note = try "《\(row["title"].text)》没找到 \(ref["character"].text) COS \(ref["source"].integer)，已用默认衣装"
                    if !notes.contains(where: { $0.pythonString == note }) { notes.append(.string(note)) }
                }
                if let notice = scene?.song.coverNote { notes.append(.string("原号 \(song.original) 的" + notice)) }
                rows.append(entry)
                prepared[id] = scene
                if AndroidWork.active { written += try deviceSize(work.appendingPathComponent("ready/songs/" + id), directory: true) }
            } catch {
                try AndroidWork.propagate(error)
                throw ModKitError("《\(input.files.title)》原号 \(song.original) 转换失败，\(importReason(error))")
            }
        }
    }

    mutating func saveScenes(_ result: SceneResult, written: inout Int) throws {
        let out = work.appendingPathComponent("scenes")
        if let skipped = result.part.get("notes") { notes += try skipped.items }
        if try !result.part["songs"].truth {
            guard try result.part["assets"].truth else { return }
            scenes = result.counts.filter { $0.1 > 0 }
        }
        parts.append(("scenes", .string(try digest(out.appendingPathComponent("part.json").path))))
        written += try deviceSize(out, directory: true)
    }

    func sceneSongs() throws -> [SceneSong] {
        let fields = input.sceneFields
        var songs = [SceneSong]()
        for entry in rows where try entry["status"].text == "ok" {
            let id = try entry["id"].text
            guard let (song, movie) = prepared[id] else { continue }
            let original = song.item.pv, slot = try entry["slot"].integer
            let old = try pvName(original), new = try pvName(slot)
            let charts = song.charts.map { ($0.source, $0.name.replacing(old, with: new, maxReplacements: 1)) }
            songs.append(SceneSong(id: id, original: original, slot: slot, rows: song.item.song, dropped: song.dropped,
                                   field: song.sceneSlots.select(fields[original, default: [:]]),
                                   movie: movie, movieOnly: song.movieOnly,
                                   charts: charts, lyricEdits: song.lyricEdits, hasScene: song.hasScene,
                                   missingMovie: try !movie && entry["pv"]["movie"].truth))
        }
        return songs
    }
}

private struct DeviceTrack {
    let item: DMLSong
    var id: String { item.pid }
    var original: Int { item.pv }
    var fields: SongFields { item.song }

    func convert(_ row: JSON, folder: URL, files: DevicePackFiles, work: URL,
                 sources: AndroidSources, presentation: DevicePackFiles?, media: URL,
                 imported: (String, Int, String) throws -> JSON?) throws -> (JSON, (song: DeviceSong, movie: Bool)?) {
        let slot = try row["slot"]
        let entries = fields.sorted { $0.key.utf8.lexicographicallyPrecedes($1.key.utf8) }
        let refs = try costumeBindings(entries, source: "\(folder.lastPathComponent) PV\(original)", imported: imported)
        let choice: JSON, charts: JSON
        var background = [(String, JSON)](), scene: (song: DeviceSong, movie: Bool)?
        do {
            let movies = work.appendingPathComponent("movies")
            let out = work.appendingPathComponent("ready/songs/" + id)
            let movie = row.get("selectedMovie")
            var notes = try row["pv"]["movie"].strings
            let song = try DeviceSong(item, files: files, movie: movie != nil,
                                      out: work.appendingPathComponent("converted/\(id)/pack"),
                                      selection: row["audio"].items, sources: sources, presentation: presentation,
                                      selectedMovie: movie)
            let job = try SongConversion(song.item, slot: slot, root: work, bindings: refs.costumes,
                                         relaxed: song.sources, originals: files.originals)
            if let movie {
                charts = job.charts
                let file = song.item.audio?.files[job.song["movie_file_name"]!]
                let report = try (movie.get("info") ?? [:]).merging(job.audioReport())
                choice = try job.write(media: file, report: report, out: out, source: true, still: nil)
                if let info = movie.get("info") { notes = try movieNotes(charts, info) }
            } else {
                choice = try job.convert(media: media, movies: movies, out: out)
                charts = try JSON.read(out.appendingPathComponent("songs.json").path).items[0]["charts"]
            }
            let pv = try row["pv"].merging(["base": .string(movie == nil ? "cover" : "movie"), "movie": .strings(notes)])
            background = [("pv", pv)]
            scene = (song, movie != nil)
        }
        let identity = try SongIdentity(["slot": slot, "key": .string("\(id)/pv-\(original)"), "charts": charts])
        try require(identity.revision == row["revision"].text, "应用时谱面修订与导入记录不同")
        let entry = try row.merging(["status": .string("ok"), "lock": choice["lock"],
                                     "revision": .string(identity.revision), "charts": charts, "bindings": refs])
        return try (entry.merging(.object(background)), scene)
    }
}
