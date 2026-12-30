import Foundation

package struct SongConversion {
    let item: DMLSong
    private let originals: URL?
    let slot: Int
    let part: Data, song: SongFields, files: [String:URL]
    let changes: [JSON], revisions: [JSON], charts: JSON, alternates: JSON
    let wide: Bool, relaxed: [String: String]?
    package let end: Int

    package var cover: URL { files["cover"]! }
    package var audio: URL {
        get throws {
            guard let file = files[song["song_file_name"]!] else { throw ModKitError("官方主音轨不生成副本") }
            return file
        }
    }

    func audioReport() throws -> JSON {
        if let path = item.audio?.official[song["song_file_name"]!] { return ["officialAudio": .string(path)] }
        let duration = try audioDuration(Data(contentsOf: audio, options: .alwaysMapped))
        return ["ogg_duration": .string(duration.description)]
    }

    package init(_ item: DMLSong, slot: JSON, root: URL, bindings: [String:Int],
                 relaxed: [String: String]? = nil, originals: URL? = nil) throws {
        guard case .int(let number) = slot, (1...maxSourcePV).contains(number) else {
            throw ModKitError("invalid slot \(slot.pythonString)")
        }
        self.item = item
        self.originals = originals
        self.slot = number
        self.relaxed = relaxed
        let (part, entries, sources, changes) = try item.imported(bindings)
        self.part = part
        self.changes = changes
        song = Dictionary(uniqueKeysWithValues: entries)
        try require(song["pre_play_script"] == nil, "\(item.pid): unreviewed pre-play dependency")
        var files = sources
        let folder = root.appendingPathComponent("converted/\(item.pid)")
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        revisions = try reviseCharts(&files, folder: folder)
        if item.audio == nil && item.sourceHash == doatz { files["cover"] = try doatzRectangles(files["cover"]!, folder) }
        self.files = files
        wide = needsLongLyrics(song)
        let analysed = try analyzeCharts(entries, files: files, name: item.pid, longLyrics: wide,
                                         relaxed: relaxed != nil, review: .dml)
        if let relaxed {
            charts = try .object(analysed.pairs.map { name, chart in
                guard let source = relaxed[name] else { return (name, chart) }
                return (name, try chart.merging(["source": .string(source)]))
            })
        } else {
            charts = analysed
        }
        alternates = try audioInfo(song, files: files, official: item.audio?.official ?? [:])
        end = try chartEnd(charts)
    }

    package func convert(movie: URL, report: JSON, out: URL, source: Bool = false) throws -> JSON {
        try write(media: movie, report: report, out: out, source: source, still: nil)
    }

    func write(media: URL?, report: JSON, out: URL, source: Bool, still: StillBackground?) throws -> JSON {
        let actual = try source ? report : JSON.object(report.pairs.filter {
            !["cover_sha256","sprite","preview_sha256","purpose"].contains($0.0)
        })
        guard let movieName = still?.group ?? song["movie_file_name"] else { throw ModKitError("\(item.pid) 缺少影片声明") }
        let audioName = song["song_file_name"]!
        let charts = still?.charts ?? self.charts, part = still?.part ?? self.part
        var files = still?.files ?? self.files
        var resources = [("db","database/song.txt"), ("cover","art/cover.farc"), ("thumbs","art/thumbs.farc")]
        let official = item.audio?.official ?? [:]
        if official[movieName] == nil {
            guard let media else { throw ModKitError("\(item.pid) 缺少影片实物") }
            files[movieName] = media
            resources.append((movieName, still == nil ? "movie/cover.mp4" : "art/background.farc"))
        }
        if official[audioName] == nil { resources.append((audioName, "audio/song.ogg")) }
        for (i, chart) in try charts.pairs.enumerated() {
            resources.append((chart.0, "charts/chart_\(i+1).dsc"))
        }
        for (i, alt) in try alternates.pairs.enumerated() where official[alt.0] == nil {
            resources.append((alt.0, "audio/alternate_\(i+1).ogg"))
        }
        var required = capabilities
        if alternates.truth { required.append("another-song") }
        if wide { required.append(longLyric) }
        if relaxed != nil { required.append(relaxedDSC) }
        if source { required.append(sourceMovie) }
        if still != nil { required.append(stillBackground) }
        let version = item.config.get("version") ?? .null
        var pack: [(String,JSON)] = [
            ("format",.string("a1-song-pack/1")), ("id",.string(item.pid)), ("version", version.truth ? version : .string("1")),
            ("target",packTarget), ("purpose",.string("static-cover-test")), ("requires",.strings(required)),
            ("dependencies",.array([])), ("maker",.string(PackReview.maker)), ("sourceSha256",.string(item.sourceHash)),
        ]
        if !changes.isEmpty { pack.append(("fieldChanges",.array(changes))) }
        if !revisions.isEmpty { pack.append(("chartChanges",.array(revisions))) }
        var row: [(String,JSON)] = [
            ("title",.string(song["song_name"]!)), ("original",.int(item.pv)), ("charts",charts), ("media",actual),
            ("resources",.object(resources.map { ($0.0,.string($0.1)) })),
        ]
        if alternates.truth { row.append(("alternates",alternates)) }
        if !official.isEmpty { row.append(("official", .fields(official))) }
        var declarations = [(String,JSON)]()
        for (key, relative) in resources {
            let role = try safeFile(.string(relative))
            try AndroidWork.check()
            let file: URL
            var fields: [(String, JSON)] = [("role", .string(role))]
            if let originals, role == "audio" || role == "movie" {
                file = files[key]!
                let provider = item.audio?.providers[file]
                let prefix = (provider?.root ?? originals).path + "/"
                if let provider { fields.append(("provider", .string(provider.id))) }
                try require(file.path.utf8.starts(with: prefix.utf8), "\(item.pid) 的媒体不在包内，\(relative)")
                fields.append(("origin", .string(String(file.path.dropFirst(prefix.count)))))
            } else {
                file = out.appendingPathComponent(relative)
                try FileManager.default.createDirectory(at: file.deletingLastPathComponent(), withIntermediateDirectories: true)
                if key == "db" { try part.write(to: file) }
                else { try FileManager.default.copyItem(at: files[key]!, to: file) }
            }
            declarations.append((relative, try .object(fields + record(file.path).pairs)))
        }
        let docs: JSON = ["files.json": .object(declarations), "pack.json": .object(pack), "songs.json": .array([.object(row)])]
        for (name, doc) in try docs.pairs { try doc.save(out.appendingPathComponent(name).path) }
        return try ["id": .string(item.pid), "slot": .int(slot), "lock": .string(fingerprint(docs))]
    }
}
