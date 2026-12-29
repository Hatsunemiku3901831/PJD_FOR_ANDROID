import Foundation

struct DeviceSong {
    let item: DMLSong
    let dropped: SongFields
    let hasScene: Bool
    let sceneSlots: SceneSlots
    let movieOnly: Bool
    let charts: [(source: String, name: String)]
    let sources: [String: String]
    let lyricEdits: [String: [Int: Int]]
    let notes: [String]
    let coverNote: String?

    init(_ item: DMLSong, files: DevicePackFiles, movie: Bool, out: URL, selection: [JSON]? = nil,
         sources library: AndroidSources? = nil, presentation: DevicePackFiles? = nil, selectedMovie: JSON? = nil) throws {
        let (result, picked, dropped) = try Self.prepare(item, files: files, movie: movie, out: out,
                                                        selection: selection, sources: library, selectedMovie: selectedMovie)
        let name = try pvName(item.pv)
        let cover = String(format: "2d/spr_sel_pv%03d.farc", item.pv)
        let owner = library?.media(cover, preferring: presentation?.id ?? files.id)?.owner
        let artFiles = owner.flatMap { library?[$0]?.input.files } ?? files
        let checked = item.sourceHash == doatz && artFiles.id == (presentation ?? files).id
        let first = presentation ?? files
        let tiles = [first] + (library?.packs.map(\.input.files).filter { $0.id != first.id } ?? [])
        let art = try androidArt(artFiles, pv: item.pv, doatzAt: checked ? out : nil, tileSources: tiles)
        coverNote = art.note
        try art.cover.writeFile(out.appendingPathComponent("rom/2d/spr_sel_\(name.replacing("_", with: "")).farc"))
        try art.thumbs.writeFile(out.appendingPathComponent("rom/2d/spr_sel_pvtmb.farc"))
        self.item = result
        self.dropped = dropped
        hasScene = picked.hasScene
        sceneSlots = picked.sceneSlots
        movieOnly = item.song["movie_pv_type"] == "ONLY"
        charts = picked.charts
        sources = picked.sources
        lyricEdits = picked.lyricEdits
        notes = songNotes(picked.notes)
    }

    // 歌表和谱面先独立转换，封面与小图由同一份结果接着组装。
    static func prepare(_ item: DMLSong, files: DevicePackFiles, movie: Bool, out: URL, selection: [JSON]? = nil,
                        sources library: AndroidSources? = nil, selectedMovie: JSON? = nil)
        throws -> (DMLSong, PickedCharts, SongFields) {
        let name = try pvName(item.pv)
        var original = item.song
        let picked = try PickedCharts(&original, pv: item.pv, files: files, movie: movie, out: out)
        try require(!picked.charts.isEmpty, "没有可用谱面")
        let audio = try SongAudio(&original, pv: name, files: files, selection: selection,
                                  sources: library, movie: selectedMovie)
        var kept = SongFields(), dropped = SongFields()
        for (key, value) in original where !key.hasPrefix("difficulty.encore.") && !key.hasPrefix("movie_") {
            // resource() also returns nil for accepted fields that need no rewriting.
            let accepted = key != "pre_play_script" && !key.hasPrefix("field.") && (try? resource(key, value, name, name, "") ?? "") != nil
            if accepted { kept[key] = value } else { dropped[key] = value }
        }
        kept["movie_file_name"] = "rom/movie/\(name).mp4"
        kept["movie_surface"] = "FRONT"
        kept["movie_pv_type"] = "ONLY"
        let keys = kept.keys.sorted { $0.utf8.lexicographicallyPrecedes($1.utf8) }
        let fragment = Data(keys.map { "\(name).\($0)=\(kept[$0]!)\r\n" }.joined().utf8)
        let result = DMLSong(pid: item.pid, pv: item.pv, song: kept, config: item.config, roots: [out],
                             sourceHash: item.sourceHash, fragment: fragment, keys: keys, audio: audio)
        return (result, picked, dropped)
    }
}

// B08。判定增量和实际播放使用同一组原路径、同名 USM 和 MP4。
func declaredMovies(_ value: String) -> [String] {
    let given = MediaSource.key(value)
    guard !given.isEmpty else { return [] }
    let stem = given[..<(given.lastIndex(of: ".") ?? given.endIndex)]
    return [given] + [stem + ".usm", stem + ".mp4"].filter { $0 != given }
}

func movieCandidates(_ item: DMLSong) throws -> [String] {
    let candidates = declaredMovies(item.song["movie_file_name"] ?? "")
    if !candidates.isEmpty { return candidates }
    let name = try "movie/" + pvName(item.pv)
    return [name + ".usm", name + ".mp4"]
}

func deviceBackground(_ item: DMLSong, files: DevicePackFiles, out: URL) throws
    -> (movie: (file: URL, info: JSON)?, notes: [String]) {
    let candidates = try movieCandidates(item)
    var notes = [String]()
    for key in candidates {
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
    let span = try chartEnd(charts) - start, ms = try info["milliseconds"].integer
    let shape = try Double(info["width"].integer) / Double(info["height"].integer)
    var notes = [String]()
    // 长于歌曲的影片不会有黑尾，不必把整部影片的毫秒数乘百。
    if ms >= 0, ms <= span / 100 {
        let short = span - ms * 100
        if short > 50000 { notes.append(String(format: "影片比歌短 %.1f 秒，放完以后背景是黑的", Double(short) / 100000)) }
    }
    if abs(shape - 16 / 9) > 0.02 { notes.append("影片不是 16:9，会被拉宽") }
    return notes
}
