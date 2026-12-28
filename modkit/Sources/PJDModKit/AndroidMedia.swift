import Foundation

// S15。有效目录的键统一从 rom/ 下算。官方只提供原路径，不产生新的映射。
struct MediaSource {
    let owner: String?, path: String

    static func key(_ path: String) -> String {
        String(path.replacing("\\", with: "/").lowercased().trimmingPrefix("rom/"))
    }

    static func find(_ paths: [String], preferring id: String?, order: [String], official: [String: String],
                     contains: (String, String) throws -> Bool) rethrows -> MediaSource? {
        let keys = paths.map(key)
        if let id, let path = try keys.first(where: { try contains(id, $0) }) {
            return MediaSource(owner: id, path: path)
        }
        for owner in order where owner != id {
            if let path = try keys.first(where: { try contains(owner, $0) }) {
                return MediaSource(owner: owner, path: path)
            }
        }
        return keys.lazy.compactMap { official[$0] }.first.map { MediaSource(owner: nil, path: "rom/" + $0) }
    }
}

// 收包时只验一次，随声明保留结果。没有被本包声明引用的其他音轨也能供给别的歌。
final class AudioIndex {
    private var known = [String: Bool]()

    static func accepts(_ key: String) -> Bool {
        key.hasPrefix("sound/song/") && key.hasSuffix(".ogg")
    }

    func read(_ paths: [String], in files: DevicePackFiles) throws -> JSON {
        var result = [(String, JSON)]()
        for path in Set(paths).sorted() where files.files[path] != nil {
            if known[path] == nil {
                try AndroidWork.check()
                let data = try files.read(path)
                known[path] = (try? audioDuration(data)) != nil
            }
            result.append((path, .bool(known[path]!)))
        }
        return .object(result)
    }

    func other(_ files: DevicePackFiles) throws -> JSON {
        try read(files.keys.filter { Self.accepts($0) && known[$0] == nil }, in: files)
    }
}

struct AudioLibrary {
    private var order = [String]()
    private var tracks = [String: [String: Bool]]()

    init(_ packs: [JSON] = []) throws {
        for doc in packs where try doc["enabled"].boolean {
            var entries = [String: Bool]()
            for (path, value) in try doc.get("audio")?.pairs ?? [] { entries[path] = try value.boolean }
            for row in try doc["songs"].items {
                for song in try row.get("registrations")?.items ?? [row] {
                    for (path, value) in try song.get("voice")?.get("own")?.pairs ?? [] {
                        entries[path] = try value.boolean
                    }
                }
            }
            if !entries.isEmpty {
                let id = try doc["id"].text
                order.append(id)
                tracks[id] = entries
            }
        }
    }

    // 只留下登记过的路径及其在当前底里对应的文件。改包次序不再读整张官方资产表。
    static func declaration(_ song: SongFields, files: DevicePackFiles, notes: [String]) throws -> JSON {
        var paths = [song["song_file_name"]!]
        if let n = Int(song["another_song.length"] ?? ""), (2...99).contains(n) {
            paths += (1..<n).map { song["another_song.\($0).song_file_name"] ?? "" }
        }
        let keys = paths.map(MediaSource.key).filter(AudioIndex.accepts)
        var stock = [String: String]()
        for path in keys {
            if let value = files.official[path] { stock[path] = value }
        }
        return try ["paths": .strings(paths), "stock": .fields(stock), "own": files.audio.read(keys, in: files),
                    "notes": .strings(Array(notes.prefix(songNoteLimit))), "count": .int(notes.count)]
    }

    // 下标 0 始终为主音轨。每项带原始另唱下标，缺项后按幸存次序重排全部相关字段。
    func select(_ declaration: JSON, owner: String) throws -> (rows: [JSON], notes: [String]) {
        let paths = try declaration["paths"].strings, official = try declaration["stock"].fields
        let own = try declaration["own"]
        var rows = [JSON](), notes = [String]()
        for (i, raw) in paths.enumerated() {
            let match = MediaSource.find([raw], preferring: owner, order: order, official: official) {
                $0 == owner ? own.get($1) != nil : tracks[$0]?[$1] != nil
            }
            let broken = match.map { hit in
                hit.owner == owner ? own.get(hit.path)?.isFalse == true : hit.owner.flatMap { tracks[$0]?[hit.path] } == false
            } ?? false
            guard let match, !broken else {
                if i == 0 { throw ModKitError((broken ? "主音轨损坏，" : "没有找到主音轨 ") + raw) }
                notes.append("少了第 \(i) 条另唱，原唱能用")
                continue
            }
            var row: JSON = ["index": .int(i), "path": .string(match.path)]
            if let source = match.owner {
                row = try row.merging(["owner": .string(source)])
            } else if i == 0 {
                notes.append("使用原版主音轨")
            }
            rows.append(row)
        }
        return (rows, notes)
    }

    // R06。只有冲突的原号保留各根候选。按本次可借的音轨复算，再取首条有效登记。
    func resolve(_ song: JSON, owner: String) throws -> JSON {
        if let records = song.get("registrations") {
            let rows = try records.items.map { try resolve($0, owner: owner) }
            let chosen = try songRegistration(rows)
            return try rows[chosen].merging(["registration": .int(chosen)])
        }
        guard let declaration = song.get("voice") else { return song }
        let original = song.get("charts") != nil
        let selected: (rows: [JSON], notes: [String])
        var row = try JSON.object(song.pairs.filter {
            !["audio", "officialAudio", "audioError", "revision", "voiceNotes"].contains($0.0) && !(original && $0.0 == "reason")
        })
        do {
            selected = try select(declaration, owner: owner)
        } catch let error as ModKitError {
            if !original { return try row.merging(["audioError": .string(error.message)]) }
            return try row.merging(["status": .string("rejected"), "reason": .string(error.message)])
        }
        let main = selected.rows[0]
        if main.get("owner") == nil { row = try row.merging(["officialAudio": main["path"]]) }
        row = try row.merging(["audio": .array(selected.rows), "voiceNotes": .strings(selected.notes)])
        guard original else { return row }
        let pv = try Self.background(row, presentation: row)
        return try row.merging(["status": .string("ok"), "pv": pv,
                                "revision": .string(SongIdentity.revision(of: row["charts"]))])
    }

    static func background(_ original: JSON, presentation: JSON, first: [String] = [],
                           rewritten: [String]? = nil) throws -> JSON {
        let source = try original["voice"], background = try presentation["pv"]
        let charts = try rewritten ?? source["notes"].strings
        let count = try rewritten?.count ?? source["count"].integer
        let audio = try presentation["voiceNotes"].strings
        let total = first.count + count + audio.count
        var pv: JSON = try ["base": background["base"], "movie": background["movie"],
                            "charts": .strings(songNotes(first + charts + audio, total: total))]
        if total > songNoteLimit { pv = try pv.merging(["chartNoteCount": .int(total)]) }
        return pv
    }
}
