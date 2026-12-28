import Foundation

struct DeviceSong {
    let item: DMLSong
    let dropped: SongFields
    let movieOnly: Bool
    let charts: [(source: String, name: String)]
    let sources: [String: String]
    let notes: [String]

    init(_ item: DMLSong, files: DevicePackFiles, movie: Bool, out: URL) throws {
        let name = try pvName(item.pv)
        var original = item.song
        let picked = try PickedCharts(&original, pv: item.pv, files: files, movie: movie, out: out)
        try require(!picked.charts.isEmpty, "没有可用谱面")
        var kept = SongFields(), dropped = SongFields()
        for (key, var value) in original where !key.hasPrefix("difficulty.encore.") && !key.hasPrefix("movie_") {
            if key.hasPrefix("lyric") {
                while value.last == " " || value.last == "\t" { value.removeLast() }
            }
            // resource() also returns nil for accepted fields that need no rewriting.
            let accepted = key != "pre_play_script" && !key.hasPrefix("field.") && (try? resource(key, value, name, name, "") ?? "") != nil
            if accepted { kept[key] = value } else { dropped[key] = value }
        }
        kept["movie_file_name"] = "rom/movie/\(name).mp4"
        kept["movie_surface"] = "FRONT"
        kept["movie_pv_type"] = "ONLY"
        let art = try deviceArt(files, pv: item.pv)
        try art.cover.writeFile(out.appendingPathComponent("rom/2d/spr_sel_\(name.replacing("_", with: "")).farc"))
        try art.thumbs.writeFile(out.appendingPathComponent("rom/2d/spr_sel_pvtmb.farc"))
        let keys = kept.keys.sorted { $0.utf8.lexicographicallyPrecedes($1.utf8) }
        let fragment = Data(keys.map { "\(name).\($0)=\(kept[$0]!)\r\n" }.joined().utf8)
        self.item = DMLSong(pid: item.pid, pv: item.pv, song: kept, config: item.config, roots: [out],
                            sourceHash: item.sourceHash, fragment: fragment, keys: keys,
                            audioSources: audioSources(kept, files: files))
        self.dropped = dropped
        movieOnly = item.song["movie_pv_type"] == "ONLY"
        charts = picked.charts
        sources = picked.sources
        notes = songNotes(picked.notes)
    }
}

// 谱面和封面在暂存区改写。音频直接交给歌曲转换器，不在暂存区复制。
private func audioSources(_ song: SongFields, files: DevicePackFiles) -> [String: URL] {
    var sources = [String: URL]()
    for (key, path) in song where key == "song_file_name" ||
        (key.hasPrefix("another_song.") && key.hasSuffix(".song_file_name")) {
        sources[path] = files.files[path.dropFirst(4).lowercased()]?.url
    }
    return sources
}

// B08。判定增量和实际播放使用同一组原路径、同名 USM 和 MP4。
func declaredMovies(_ value: String) -> [String] {
    let given = value.replacing("\\", with: "/").lowercased().trimmingPrefix("rom/")
    guard !given.isEmpty else { return [] }
    let stem = given[..<(given.lastIndex(of: ".") ?? given.endIndex)]
    return [String(given), stem + ".usm", stem + ".mp4"]
}

func movieCandidates(_ item: DMLSong) throws -> [String] {
    var candidates = declaredMovies(item.song["movie_file_name"] ?? "")
    let name = try "movie/" + pvName(item.pv)
    candidates += [name + ".usm", name + ".mp4"]
    return candidates
}

func deviceBackground(_ item: DMLSong, files: DevicePackFiles, out: URL) throws
    -> (movie: (file: URL, info: JSON)?, notes: [String]) {
    let candidates = try movieCandidates(item)
    var seen = Set<String>(), notes = [String]()
    for key in candidates where seen.insert(key).inserted {
        guard let source = files.files[key]?.url else { continue }
        if let record = files.movieRecords[key] {
            if let info = record.get("movie") { return ((source, info), []) }
            if let reason = record.get("movieError") { notes.append(try "影片放不了：" + reason.text) }
            continue
        }
        let movie = out.appendingPathComponent("movie.mp4")
        try FileManager.default.createDirectory(at: out, withIntermediateDirectories: true)
        do {
            return ((movie, try deviceMovie(source, to: movie)), [])
        } catch {
            try AndroidWork.propagate(error)
            notes.append("影片放不了：\(importReason(error))")
        }
    }
    return (nil, notes)
}

func movieNotes(_ charts: JSON, _ info: JSON) throws -> [String] {
    let start = try charts.pairs[0].1["movie_ticks"].items[0].integer
    let short = try Double(chartEnd(charts) - start) / 100000 - Double(info["milliseconds"].integer) / 1000
    let shape = try Double(info["width"].integer) / Double(info["height"].integer)
    var notes = [String]()
    if short > 0.5 { notes.append(String(format: "影片比歌短 %.1f 秒，放完以后背景是黑的", short)) }
    if abs(shape - 16 / 9) > 0.02 { notes.append("影片不是 16:9，会被拉宽") }
    return notes
}
