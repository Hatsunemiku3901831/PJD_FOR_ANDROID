import Foundation

let songNoteLimit = 5

func songNotes(_ notes: [String], total: Int? = nil) -> [String] {
    let remaining = (total ?? notes.count) - songNoteLimit
    return remaining > 0 ? Array(notes.prefix(songNoteLimit)) + ["还有 \(remaining) 条"] : notes
}

// 场景提示排在谱面之前。谱面已截短时，原来的末行计数不参与合计。
func songBackground(_ pv: JSON, scene: (shown: Bool, notes: [String])? = nil) throws -> JSON {
    let shown = scene?.shown == true, first = scene?.notes ?? []
    let charts = try pv["charts"].strings
    let count = try pv.get("chartNoteCount")?.integer ?? charts.count
    let movie = try shown ? [] : pv["movie"].strings
    let notes = songNotes(first + charts + movie, total: first.count + count + movie.count)
    return try ["shown": shown ? .string("3d") : pv["base"], "notes": .strings(notes)]
}

// T01–T03。只遍历已列出的槽，不按外部提供的 length 分配数组或补齐空槽。
private struct ChartLevel {
    let name: String, label: String
    let length: Int?
    let rows: [(Int, SongFields)]

    init(_ name: String, _ label: String, in fields: inout SongFields) throws {
        self.name = name
        self.label = label
        let prefix = "difficulty.\(name)."
        let count = fields.removeValue(forKey: prefix + "length")
        length = count.flatMap { Int($0.trimmingCharacters(in: .whitespaces)) }
        var slots = [Int: SongFields]()
        for key in fields.keys where key.hasPrefix(prefix) {
            let value = fields.removeValue(forKey: key)!
            let rest = key.dropFirst(prefix.count)
            guard let dot = rest.firstIndex(of: "."), let i = Int(rest[..<dot]), i >= 0 else { continue }
            let field = String(rest[rest.index(after: dot)...])
            slots[i, default: [:]][field] = value
        }
        rows = slots.sorted { $0.key < $1.key }
        for (i, row) in rows where i < (length ?? 0) {
            guard let raw = row["script_format"]?.trimmingCharacters(in: .whitespaces).lowercased() else { continue }
            let version = raw.hasPrefix("0x") ? Int(raw.dropFirst(2), radix: 16) : Int(raw)
            if let version, version > 0x16030121 {
                throw ModKitError("\(label)第 \(i + 1) 槽谱面声明版本过高，这首没有收下")
            }
        }
    }
}

// 两个阶段使用相同的选谱次序和结果。原路径留在记录里，写出时每个难度槽独占规范的文件名。
struct PickedCharts {
    var records = [(String, JSON)]()
    var charts = [(source: String, name: String)](), sources = [String: String]()
    private(set) var notes = [String]()
    private(set) var hasScene = false
    private(set) var supplied = false
    private(set) var lyricEdits = [String: [Int: Int]]()
    let lyrics: SongLyrics

    private(set) var sceneSlots = SceneSlots()

    init(_ fields: inout SongFields, pv: Int, files: DevicePackFiles, movie: Bool, out: URL?) throws {
        let levels = [("easy", "简单"), ("normal", "普通"), ("hard", "困难"), ("extreme", "极限")]
        let declared = try levels.map { try ChartLevel($0.0, $0.1, in: &fields) }
        let name = try pvName(pv)
        var accepted = [SourceChart]()
        for level in declared {
            let stem = "difficulty.\(level.name)."
            var editions = Set<Int>()
            if !level.rows.isEmpty && (level.length ?? -1) < 0 {
                notes.append("\(level.label)：难度长度缺少或无效")
            }
            if let length = level.length, length > 0, level.rows.contains(where: { $0.0 >= length }) {
                notes.append("\(level.label)：有超出难度长度的谱面槽，没有收下")
            }
            for (index, var row) in level.rows where index < (level.length ?? 0) {
                let label = "\(level.label)第 \(index + 1) 槽："
                guard let path = row["script_file_name"], let key = try? safeRelative(path).lowercased() else {
                    notes.append(label + "缺少谱面路径")
                    continue
                }
                let source = String(key.trimmingPrefix("rom/"))
                if source.hasPrefix("script_nc/") {
                    notes.append(label + "这些 New Classics 谱现在用不了")
                    continue
                }
                guard files.files[source] != nil else {
                    notes.append(label + "缺少本包谱面 \(path)")
                    continue
                }
                supplied = true
                guard var edition = Int((row["edition"] ?? "").trimmingCharacters(in: .whitespaces)),
                      (0...1).contains(edition) else {
                    notes.append(label + "版次缺少或无效")
                    continue
                }
                if editions.contains(edition), row["attribute.extra"] == "1" { edition = 1 }
                if editions.contains(edition) {
                    notes.append(label + "版次 \(edition) 重复")
                    continue
                }
                let chart: SourceChart
                do {
                    chart = try SourceChart(files.read(source), path: path)
                } catch let error as ModKitError {
                    try AndroidWork.propagate(error)
                    notes.append(label + error.message)
                    continue
                }
                hasScene = hasScene || chart.hasScene
                notes += chart.notices.map { label + $0 }
                let slot = editions.count
                sceneSlots.add(level.name, source: index, output: slot)
                let target = "rom/script/\(name)_\(level.name)" + (slot == 0 ? "" : "_\(slot)") + ".dsc"
                accepted.append(chart)
                if out == nil {
                    records.append((target, ["difficulty": .string(level.name), "edition": .int(edition),
                                             "path": .string(source), "revision": .string(chart.revision)]))
                }
                charts.append((source, target))
                editions.insert(edition)
                row["script_file_name"] = target
                row["script_format"] = String(format: "0x%08x", chart.header)
                row["edition"] = String(edition)
                if row["version"] == nil { row["version"] = "1" }
                for (key, value) in row { fields["\(stem)\(slot).\(key)"] = value }
            }
            fields[stem + "length"] = String(editions.count)
        }
        lyrics = SongLyrics(&fields, tracks: accepted.map(\.events))
        notes += lyrics.notes
        for (entry, chart) in zip(charts, accepted) {
            let changes = lyrics.changes(chart.events)
            if !changes.isEmpty { lyricEdits[entry.source] = changes }
        }
        guard let out else { return }
        for (entry, chart) in zip(charts, accepted) {
            let view = remapLyrics(chart.view, using: lyricEdits[entry.source] ?? [:])
            let background = try backgroundChart(view, movie: movie)
            try background.writeFile(out.appendingPathComponent(entry.name))
            if sha256(background) != chart.revision { sources[entry.name] = chart.revision }
        }
    }
}

private struct SourceChart {
    let view: Data, revision: String, header: Int
    let hasScene: Bool
    let notices: [String]
    let events: [LyricEvent]

    init(_ data: Data, path: String) throws {
        let raw = sha256(data)
        view = try chartView(data, digest: raw)
        revision = sourceRevision(raw)
        let result = try inspectDSC(view, source: path)
        guard result.targets > 0 else { throw ModKitError("谱面里没有音符") }
        if let offset = result.unsupportedTarget {
            throw ModKitError("\(offset)：有不支持的音符，没收下这张谱")
        }
        header = result.header
        hasScene = !sceneCommands.isDisjoint(with: result.counts.keys)
        notices = result.notices
        events = result.lyricEvents
    }
}
