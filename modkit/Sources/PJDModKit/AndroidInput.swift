import Foundation

// 一个内容目录由原件摘要定位。清单里留下实际使用的包名，不能用工作目录名计算身份。
struct AndroidInput {
    let folder: URL
    let config: JSON, id: String, roots: AndroidRoots, files: DevicePackFiles
    let tracks: [DMLSong]
    let unnamed: Bool
    let invalid: [JSON]
    let sceneFields: [Int: SongFields]
    let notes: [String]

    init(_ view: AndroidUpdate, name: String, originals: URL, official: [String: String] = [:]) throws {
        folder = view.folder
        unnamed = view.config.get("id")?.truth != true && view.config.get("name")?.truth != true
        config = try view.config.get("name")?.truth == true ? view.config : view.config.merging(["name": .string(name)])
        id = packagePrefix(folder, config: config)
        roots = view.roots
        var index = DevicePackFiles(folder, config: config, ordered: view.active.map { ($0.name, $0.file.url) })
        index.originals = originals
        index.official = official
        for item in view.active where item.file.row.get("originalSha256") != nil && index.movieRecords[item.key] == nil {
            index.movieRecords[item.key] = item.file.row
        }
        files = index
        var bad = [JSON](), messages = [String]()
        var scenes = [Int: SongFields]()
        for file in index.registrations["mod_pv_field.txt"] ?? [] {
            let parsed = try parsePV(Data(contentsOf: file), file.lastPathComponent, report: { messages.append($0) })
            for (pv, row) in parsed.songs {
                scenes[pv, default: [:]].merge(row) { first, _ in first }
            }
        }
        sceneFields = scenes
        if files.files["mod_pv_db.txt"] != nil {
            tracks = try songRegistrations(config, prefix: id, included: roots.includes, index: index,
                                           report: { messages.append($0) }) { value in
                bad.append(["original": Int(value).map(JSON.int) ?? .string(value),
                            "status": .string("rejected"), "reason": .string("曲号 \(value) 用不了")])
            }.sorted { $0.pv < $1.pv }
        } else {
            tracks = []
        }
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
        var first = candidates[0], unbacked: DMLSong?, skipped = [String]()
        for (i, var song) in candidates.enumerated() {
            try AndroidWork.check()
            let row = try songRow(song, files: files)
            song.inspection = row
            let status = try row["status"].text
            if status == "ok" {
                songNotes(skipped).forEach(report)
                return song
            }
            skipped.append(try "原号 \(song.pv) 第 \(i + 1) 份登记：\(row["reason"].text)")
            if status == "unbacked" && unbacked == nil { unbacked = song }
            if i == 0 { first = song }
        }
        return unbacked ?? first
    }

    private static func songRow(_ song: DMLSong, files: DevicePackFiles) throws -> JSON {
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
        if picked.records.isEmpty {
            let detail = picked.notes.isEmpty ? "" : "，" + songNotes(picked.notes).joined(separator: "；")
            if picked.supplied { throw ModKitError("没有可用谱面" + detail) }
            return ["status": .string("unbacked"), "reason": .string("没有自带谱" + detail)]
        }
        var chartNotes = picked.notes
        let name = fields["song_file_name"]!, key = String(name.lowercased().trimmingPrefix("rom/"))
        var official: String?
        if let audio = files.files[key] {
            do {
                _ = try audioDuration(Data(contentsOf: audio.url, options: .alwaysMapped))
            } catch let error as ModKitError {
                try AndroidWork.propagate(error)
                throw ModKitError("主音轨损坏，\(name)")
            }
        } else if let path = files.official[key], path.lowercased().hasSuffix(".ogg") {
            official = "rom/" + path
            chartNotes.append("使用原版主音轨")
        } else {
            throw ModKitError("没有找到主音轨 \(name)")
        }
        let needs = try costumeBindings(fields.sorted { $0.key < $1.key }, source: item.pid) { role, cos, _ in
            ["character": .string(role), "source": .int(cos)]
        }
        var notes = [String](), movie = false
        for key in try movieCandidates(item) {
            guard let record = files.movieRecords[key] else { continue }
            if record.get("movie") != nil { movie = true; notes.removeAll(); break }
            if let reason = record.get("movieError") {
                let message = try "影片放不了：" + reason.text
                if !notes.contains(message) { notes.append(message) }
            }
        }
        var pv: JSON = ["base": .string(movie ? "movie" : "cover"),
                        "charts": .strings(songNotes(chartNotes)), "movie": .strings(notes)]
        if chartNotes.count > songNoteLimit {
            pv = try pv.merging(["chartNoteCount": .int(chartNotes.count)])
        }
        var row: JSON = try ["status": .string("ok"), "charts": charts, "pv": pv,
                             "revision": .string(SongIdentity.revision(of: charts))]
        if let official { row = try row.merging(["officialAudio": .string(official)]) }
        if needs.truth { row = try row.merging(["needs": needs]) }
        return row
    }
}
