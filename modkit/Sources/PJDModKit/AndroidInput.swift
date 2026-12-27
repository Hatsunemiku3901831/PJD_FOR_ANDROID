import Foundation

// 一个内容目录由原件摘要定位。清单里留下实际使用的包名，不能用工作目录名计算身份。
struct AndroidInput {
    let folder: URL
    let config: JSON, id: String, roots: AndroidRoots, files: DevicePackFiles
    let tracks: [DMLSong]
    let unnamed: Bool
    let invalid: [JSON]

    init(_ view: AndroidUpdate, name: String, originals: URL) throws {
        folder = view.folder
        unnamed = view.config.get("id")?.truth != true && view.config.get("name")?.truth != true
        config = try view.config.get("name")?.truth == true ? view.config : view.config.merging(["name": .string(name)])
        id = packagePrefix(folder, config: config)
        roots = view.roots
        var index = DevicePackFiles(folder, config: config, ordered: view.active.map { ($0.name, $0.file.url) })
        index.originals = originals
        for item in view.active where item.file.row.get("originalSha256") != nil && index.movieRecords[item.key] == nil {
            index.movieRecords[item.key] = item.file.row
        }
        files = index
        var bad = [JSON]()
        if files.files["mod_pv_db.txt"] != nil {
            tracks = try songRegistrations(config, prefix: id, included: roots.includes, index: index) { value in
                bad.append(["original": Int(value).map(JSON.int) ?? .string(value),
                            "status": .string("rejected"), "reason": .string("曲号 \(value) 用不了")])
            }.sorted { $0.pv < $1.pv }
        } else {
            tracks = []
        }
        invalid = bad
    }

    func songRows(step: (Int) throws -> Void) throws -> [JSON] {
        var rows = invalid
        for (i, song) in tracks.enumerated() {
            try step(i)
            rows.append(try song.inspection ?? Self.songRow(song, files: files))
        }
        return rows
    }

    // R06。都不合格时只保留首条及其原因。入库复用选中行的检查结果。
    static func firstValid(_ candidates: [DMLSong], files: DevicePackFiles) throws -> DMLSong {
        var first = candidates[0]
        for (i, var song) in candidates.enumerated() {
            try AndroidWork.check()
            let row = try songRow(song, files: files)
            song.inspection = row
            if try row["status"].text == "ok" { return song }
            if i == 0 { first = song }
        }
        return first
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
        let picked = try PickedCharts(&fields, files: files, movie: false, out: nil)
        let charts = JSON.object(picked.records)
        guard let name = fields["song_file_name"], let audio = files.files[name.dropFirst(4).lowercased()] else {
            throw ModKitError("没有找到主音轨")
        }
        _ = try audioDuration(Data(contentsOf: audio.url, options: .alwaysMapped))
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
        let pv: JSON = ["base": .string(movie ? "movie" : "cover"),
                        "charts": .strings(picked.notes), "movie": .strings(notes)]
        var row: JSON = try ["status": .string("ok"), "charts": charts, "pv": pv,
                             "revision": .string(SongIdentity.revision(of: charts))]
        if needs.truth { row = try row.merging(["needs": needs]) }
        return row
    }
}
