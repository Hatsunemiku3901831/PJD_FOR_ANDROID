import Foundation

// 一个内容目录由原件摘要定位。清单里留下实际使用的包名，不能用工作目录名计算身份。
struct AndroidInput {
    let folder: URL
    let config: JSON, id: String, roots: AndroidRoots, files: DevicePackFiles
    let tracks: [DMLSong]
    let core: AndroidCore?
    let unnamed: Bool
    let invalid: [JSON]
    let sceneFields: [Int: SongFields]
    let notes: [String]

    init(_ view: AndroidUpdate, name: String, originals: URL, official: [String: String] = [:],
         selected: [JSON] = []) throws {
        folder = view.folder
        unnamed = view.config.get("id")?.truth != true && view.config.get("name")?.truth != true
        config = try view.config.get("name")?.truth == true ? view.config : view.config.merging(["name": .string(name)])
        id = packagePrefix(folder, config: config)
        roots = view.roots
        var index = DevicePackFiles(folder, config: config, ordered: view.active.map { ($0.name, $0.file.url) })
        index.originals = originals
        index.official = official
        index.movieRecords = view.movieFiles.mapValues(\.row)
        files = index
        var bad = [JSON](), messages = [String]()
        if AndroidCore.matches(view.config) {
            core = try AndroidCore(index, notes: &messages)
            tracks = []
            invalid = []
            sceneFields = [:]
            notes = messages
            return
        }
        core = nil
        var scenes = [Int: SongFields]()
        for file in index.registrations["mod_pv_field.txt"] ?? [] {
            let parsed = try parsePV(Data(contentsOf: file), file.lastPathComponent, report: { messages.append($0) })
            for (pv, row) in parsed.songs {
                scenes[pv, default: [:]].merge(row) { first, _ in first }
            }
        }
        if files.files["mod_pv_db.txt"] != nil {
            var registrations = [Int: Int]()
            for row in selected {
                if let root = row.get("registration") { registrations[try row["original"].integer] = try root.integer }
            }
            tracks = try songRegistrations(config, prefix: id, included: roots.includes, index: index,
                                           selected: registrations, report: { messages.append($0) }) { value in
                bad.append(["original": Int(value).map(JSON.int) ?? .string(value),
                            "status": .string("rejected"), "reason": .string("曲号 \(value) 用不了")])
            }.sorted { $0.pv < $1.pv }
        } else {
            tracks = []
        }
        // P13。只取本包确有有效谱的行，mod_ 的所有根已先合完。
        if let tables = index.registrations["pv_field.txt"] {
            let own = Set(tracks.filter { track in
                track.song.contains { key, path in
                    key.hasSuffix(".script_file_name") && index.files[MediaSource.key(path)] != nil
                }
            }.map(\.pv))
            for file in tables where !own.isEmpty {
                let parsed = try parsePV(Data(contentsOf: file), file.lastPathComponent, report: { messages.append($0) })
                for (pv, row) in parsed.songs where own.contains(pv) {
                    scenes[pv, default: [:]].merge(row) { first, _ in first }
                }
            }
        }
        sceneFields = scenes
        invalid = bad
        notes = messages
    }

    func songRows(step: (Int) throws -> Void) throws -> [JSON] {
        var rows = invalid
        for (i, song) in tracks.enumerated() {
            try step(i)
            rows.append(try song.inspection ?? Self.songRow(song, files: files))
        }
        return rows
    }

    // R06。先找能独立生效的歌，其次留下无自带谱的有效行，全部无效才报告首份。
    static func firstValid(_ candidates: [DMLSong], files: DevicePackFiles, report: (String) -> Void) throws -> DMLSong {
        let rows = try candidates.map { item in
            try AndroidWork.check()
            return try songRow(item, files: files)
        }
        let selected = try songRegistration(rows)
        var song = candidates[selected]
        let skipped = try rows.prefix(selected).enumerated().compactMap { i, row -> String? in
            guard row.get("voice") == nil else { return nil }
            return try "原号 \(song.pv) 第 \(i + 1) 份登记：\(row["reason"].text)"
        }
        songNotes(skipped).forEach(report)
        song.inspection = try rows[selected].merging(["registrations": .array(rows)])
        return song
    }

    static func songRow(_ song: DMLSong, files: DevicePackFiles) throws -> JSON {
        let row: JSON = ["id": .string(song.pid), "original": .int(song.pv),
                         "title": .string(song.song["song_name"] ?? "")]
        do {
            return try row.merging(inspect(song, files: files))
        } catch let error as ModKitError {
            try AndroidWork.propagate(error)
            return try row.merging(["status": .string("rejected"), "reason": .string(error.message)])
        }
    }

    private static func inspect(_ item: DMLSong, files: DevicePackFiles) throws -> JSON {
        var fields = item.song
        for key in ["song_name", "song_name_reading", "bpm", "date", "song_file_name"] {
            guard let value = fields[key], key != "song_name" || !value.trimmingCharacters(in: .whitespaces).isEmpty else {
                throw ModKitError("缺少必需字段 \(key)，这首没有收下")
            }
        }
        guard let date = Int(fields["date"]!.trimmingCharacters(in: .whitespaces)), date < Int.max else {
            throw ModKitError("日期不是可写入的整数，这首没有收下")
        }
        let picked = try PickedCharts(&fields, pv: item.pv, files: files, movie: false, out: nil)
        let charts = JSON.object(picked.records)
        let unbacked = picked.records.isEmpty
        let detail = !unbacked || picked.notes.isEmpty ? "" : "，" + songNotes(picked.notes).joined(separator: "；")
        if unbacked && picked.supplied { throw ModKitError("没有可用谱面" + detail) }
        let needs = try costumeBindings(fields.sorted { $0.key < $1.key }, source: item.pid) { role, cos, _ in
            ["character": .string(role), "source": .int(cos)]
        }
        var notes = [String](), movie = false
        let paths = try movieCandidates(item)
        for key in paths {
            guard let record = files.movieRecords[key] else { continue }
            if record.get("movie") != nil { movie = true; notes.removeAll(); break }
            if let reason = record.get("movieError") {
                let message = try "影片放不了：" + reason.text
                if !notes.contains(message) { notes.append(message) }
            }
        }
        let pv: JSON = ["base": .string(movie ? "movie" : "cover"), "movie": .strings(notes)]
        // 登记有效后再认领音轨。被拒歌曲的文件仍可作为独立音轨供其他包使用。
        let voice = try AudioLibrary.declaration(item.song, files: files, notes: picked.notes)
        var row: JSON = ["voice": voice, "pv": pv, "moviePaths": .strings(paths)]
        let official = paths.filter { $0.hasPrefix("movie/") && ($0.hasSuffix(".mp4") || $0.hasSuffix(".usm")) }
        let stock = Dictionary(uniqueKeysWithValues: official.compactMap { key in files.official[key].map { (key, $0) } })
        if !stock.isEmpty { row = try row.merging(["movieStock": .fields(stock)]) }
        if unbacked {
            row = try row.merging(["status": .string("unbacked"), "reason": .string("没有自带谱" + detail)])
        } else {
            row = try row.merging(["charts": charts])
        }
        if needs.truth { row = try row.merging(["needs": needs]) }
        return try AudioLibrary().resolve(row, owner: files.id)
    }
}

func songRegistration(_ rows: [JSON]) throws -> Int {
    if let index = try rows.firstIndex(where: { try $0["status"].text == "ok" }) { return index }
    let covers = try rows.indices.filter { try rows[$0]["status"].text == "unbacked" }
    return covers.first(where: { rows[$0].get("audio") != nil }) ?? covers.first ?? 0
}
