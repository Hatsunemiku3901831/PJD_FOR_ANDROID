import Foundation

// 一个内容目录由原件摘要定位。清单里留下实际使用的包名，不能用工作目录名计算身份。
struct AndroidInput {
    let folder: URL
    let config: JSON, id: String, roots: AndroidRoots, files: DevicePackFiles
    let tracks: [DMLSong]
    let unnamed: Bool
    let invalid: [JSON]

    init(folder: URL, name: String, records: JSON) throws {
        self.folder = folder
        let raw: JSON
        do { raw = try toml(Data(contentsOf: folder.appendingPathComponent("config.toml"))) }
        catch let e as ModKitError { throw ModKitError("config.toml 格式错误，\(e.message)") }
        unnamed = raw.get("id")?.truth != true && raw.get("name")?.truth != true
        config = try raw.get("name")?.truth == true ? raw : raw.merging(["name": .string(name)])
        id = packagePrefix(folder, config: config)
        roots = try AndroidRoots(folder, config: config)
        var index = try DevicePackFiles(folder, config: config, roots: roots.includes)
        index.originals = folder
        let prefix = folder.path.count + 1
        for (key, file) in index.files where ["usm", "mp4"].contains(file.url.pathExtension.lowercased()) {
            index.movieRecords[key] = records.get(String(file.url.path.dropFirst(prefix)))
        }
        files = index
        var bad = [JSON]()
        if files.files["mod_pv_db.txt"] != nil {
            tracks = try discoverSongs(folder, metadata: (config, id), device: true, included: roots.includes) { value in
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
            let row: JSON = ["id": .string(song.pid), "original": .int(song.pv),
                             "title": .string(song.song["song_name"] ?? "")]
            do {
                rows.append(try row.merging(inspect(song)))
            } catch let error as ModKitError {
                try AndroidWork.propagate(error)
                rows.append(try row.merging(["status": .string("rejected"), "reason": .string(error.message)]))
            }
        }
        return rows
    }

    private func inspect(_ item: DMLSong) throws -> JSON {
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
