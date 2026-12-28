import Foundation

package typealias SongFields = [String: String]

package let databasePath = try! tables["DATABASE"].text
package let fieldPath = try! tables["FIELD"].text
package let listPath = try! tables["LIST"].text

package func pvName(_ id: Int) throws -> String {
    guard 0 < id, id <= 0x7fffffff else { throw ModKitError("invalid PV id \(id)") }
    return String(format: "pv_%03d", id)
}

package struct PVRow {
    package let number: Int
    package let key: String
    package let value: String
    package let eol: Data
    package let line: Int
}

extension Data {
    var withoutBOM: Data { starts(with: [239, 187, 191]) ? dropFirst(3) : self }

    func lines(keepingEnds: Bool = false) -> [Data] {
        var start = startIndex, i = start
        var result = [Data]()
        while i < endIndex {
            let c = self[i]
            i += 1
            if c == 10 || c == 13 {
                let stop = i - 1
                if c == 13, i < endIndex, self[i] == 10 { i += 1 }
                result.append(self[start..<(keepingEnds ? i : stop)])
                start = i
            }
        }
        if start != endIndex { result.append(self[start...]) }
        return result
    }

    var isCommentOrBlank: Bool {
        first == 35 || allSatisfy { $0 == 32 || (9...13).contains($0) }
    }

    var newLine: Data { range(of: Data([13,10])) != nil ? Data([13,10]) : Data([10]) }
}

// S01、S02。导入表逐行报告，正式表和写出后的回读保持严格。
package func parsePV(_ data: Data, _ source: String, only: Int? = nil, invalidID: ((String) -> Void)? = nil,
                     report: ((String) -> Void)? = nil) throws -> (songs: [Int: SongFields], rows: [PVRow]) {
    var songs = [Int: SongFields](), rows = [PVRow]()
    var invalid = Set<String>(), last = [Int: [String: Int]](), repeated = [Int: [String]]()
    for (i, row) in data.withoutBOM.lines(keepingEnds: true).enumerated() {
        let location = "\(source):\(i + 1)"
        let parsed: PVRow
        do {
            if row.isCommentOrBlank {
                if report != nil && String(data: row, encoding: .utf8) == nil { throw ModKitError("UTF-8") }
                continue
            }
            guard let item = try pvRecord(row, line: i + 1, location: location, only: only,
                                          importing: report != nil, invalidID: invalidID, invalid: &invalid) else { continue }
            parsed = item
        } catch {
            guard let report else { throw error }
            report("\(source)：已跳过第 \(i + 1) 行，其余内容照常读取")
            continue
        }
        let number = parsed.number, key = parsed.key
        if let old = songs[number]?[key] {
            if report != nil {
                repeated[number, default: []].append("\(source) 第 \(parsed.line) 行，原号 \(number) 的 \(key) 重复，采用最后一行")
            } else if !old.utf8.elementsEqual(parsed.value.utf8) {
                throw ModKitError("\(location): conflicting \(try pvName(number)).\(key)")
            }
        }
        songs[number, default: [:]][key] = parsed.value
        if report != nil { last[number, default: [:]][key] = parsed.line }
        rows.append(parsed)
    }
    if let report {
        rows.removeAll { last[$0.number]?[$0.key] != $0.line }
        for pv in repeated.keys.sorted() { songNotes(repeated[pv]!).forEach(report) }
    }
    guard report != nil || !songs.isEmpty || !invalid.isEmpty else {
        throw ModKitError("\(source): empty PV fragment or missing PV \(only.map(String.init) ?? "None")")
    }
    return (songs, rows)
}

private func pvRecord(_ row: Data, line: Int, location: String, only: Int?, importing: Bool,
                      invalidID: ((String) -> Void)?, invalid: inout Set<String>) throws -> PVRow? {
    let malformed = ModKitError("\(location): malformed PV record")
    guard row.starts(with: "pv_".utf8), let dot = row.firstIndex(of: 46) else { throw malformed }
    let digits = row[(row.startIndex + 3)..<dot]
    let parsed = digits.decimal
    if let invalidID, !(1...maxSourcePV).contains(parsed ?? 0) {
        let magnitude = digits.first == 45 ? digits.dropFirst() : digits
        guard !magnitude.isEmpty, magnitude.allSatisfy({ (48...57).contains($0) }) else { throw malformed }
        let value = String(decoding: digits, as: UTF8.self)
        let id = Int(value).map(String.init) ?? value
        if invalid.insert(id).inserted { invalidID(id) }
        return nil
    }
    guard let number = parsed else { throw malformed }
    if let only, number != only { return nil }
    let stop = row.endIndex - (row.last == 10 ? (row.dropLast().last == 13 ? 2 : 1) : 0)
    let field = row[(dot + 1)..<stop]
    guard let equal = field.firstIndex(of: 61), equal > field.startIndex,
          field[..<equal].allSatisfy({ (65...90).contains($0) || (97...122).contains($0)
              || (48...57).contains($0) || $0 == 46 || $0 == 95 }),
          !field.contains(13) else { throw malformed }
    let pv = try pvName(number)
    guard importing || row[..<dot].elementsEqual(pv.utf8) else {
        throw ModKitError("\(location): noncanonical PV id \(number)")
    }
    let key = String(decoding: field[..<equal], as: UTF8.self)
    let raw = field[(equal+1)...]
    let value: String
    if !raw.contains(0), let text = String(data: raw, encoding: .utf8) {
        value = text
    } else if importing && key.wholeMatch(of: #/lyric(?:_en|_cn|_ro)?\.[0-9]+/#) != nil {
        // L02。坏值与空串、缺键分开。保留占位，让 S02 的重复键仍按末行判定。
        value = "\0"
    } else {
        throw ModKitError("\(location): invalid UTF-8")
    }
    return PVRow(number: number, key: key, value: value, eol: row[stop...], line: line)
}

extension Data {
    var decimal: Int? {
        guard allSatisfy({ (48...57).contains($0) }) else { return nil }
        return Int(String(decoding: self, as: UTF8.self))
    }
}

private let script = #/difficulty\.(easy|normal|hard|extreme)\.(0|[1-9][0-9]*)\.script_file_name/#
private let safeKeys = #/
    bpm|date|hidden_timing|high_speed_rate|sudden_timing|movie_surface|movie_pv_type
    |chainslide_(?:failure|first|sub|success)_name|(?:slide|slidertouch|se)_name
    |song_name(?:_(?:en2?|cn|ro|reading|reading_en|reading_ro|uwu))?|lyric(?:_(?:ro|en|cn))?\.[0-9]+
    |another_song\.(?:length|[0-9]+\.(?:name(?:_en2?|_ro|_cn)?|vocal_disp_name(?:_en2?|_ro)?|vocal_chara_num))
    |songinfo(?:_en)?\.(?:[a-z_]+|ex_info\.[0-9]+\.(?:key|val))
    |sabi\.(?:play_time|start_time)|performer\.(?:num|[0-9]+\.(?:chara|pv_costume|type))
    |difficulty\.attribute\.(?:original|slide)
    |difficulty\.(?:easy|normal|hard|extreme)\.(?:length|(?:0|[1-9][0-9]*)\.(?:edition|level|level_sort_index|script_format|version|attribute\.(?:extra|original|slide)))
/#

func resource(_ key: String, _ path: String, _ old: String, _ new: String, _ location: String) throws -> String? {
    let folder: String, suffix: Regex<Substring>
    if key == "field.length" && path == "1" { return nil }
    if key == stillKey && path.wholeMatch(of: #/SPR_EDIT_JK_[0-9A-F]{16}/#) != nil { return nil }
    if key == "song_file_name" {
        folder = "sound/song"
        suffix = #/\.ogg/#
    } else if key.wholeMatch(of: #/another_song\.[1-9][0-9]*\.song_file_name/#) != nil {
        folder = "sound/song"
        suffix = #/_[a-z0-9_]+\.ogg/#
    } else if key == "movie_file_name" {
        folder = "movie"
        suffix = #/(?:_[0-9]+)?\.(?:usm|mp4)/#
    } else if let m = key.wholeMatch(of: script) {
        folder = "script"
        suffix = #/_(?:easy|normal|hard|extreme)(?:_[a-z0-9]+)?\.dsc/#
        guard path.hasPrefix("rom/script/\(old)_\(m.1)") else { throw ModKitError("\(location): unresolved \(key)=\(path)") }
    } else {
        if key == "pvbranch_success_se_name" && path == "pvchange04" { return nil }
        if key.wholeMatch(of: #/performer\.[0-2]\.size/#) != nil && path == "PLAY_CHARA" { return nil }
        if key.wholeMatch(of: #/motion(?:[2-6]P)?\.[0-9]+/#) != nil {
            guard path == "CMN_POSE_DEFAULT_T" || path == "CMN_MRA00_13_01" else {
                throw ModKitError("\(location): unresolved motion \(path)")
            }
        } else if key == "difficulty.encore.length" && path == "0" { return nil }
        else if key.wholeMatch(of: #/performer\.[0-5]\.costume/#) != nil { return nil }
        else if key == "mdata.flag" && (path == "0" || path == "1") { return nil }
        else if key == "pre_play_script" && path == "1" &&
            ((old == "pv_827" && ["pv_827", "pv_849"].contains(new)) || (old == "pv_849" && new == old)) { return nil }
        else if key.wholeMatch(of: safeKeys) == nil ||
                    (!key.hasPrefix("lyric") && (path.lowercased().contains("rom/") || path.contains("\\"))) {
            throw ModKitError("\(location): unsupported field or dependency \(key)=\(path)")
        }
        return nil
    }
    let prefix = "rom/\(folder)/\(old)"
    let tail = path.dropFirst(prefix.count)
    guard path.hasPrefix(prefix), tail.wholeMatch(of: suffix) != nil else {
        throw ModKitError("\(location): unresolved \(key)=\(path)")
    }
    return "rom/\(folder)/\(new)" + (tail.hasSuffix(".usm") ? String(tail.dropLast(4)) + ".mp4" : String(tail))
}

package func disabledScript(_ song: SongFields, _ key: String) -> Bool {
    guard let m = key.wholeMatch(of: script) else { return false }
    return song["difficulty.\(m.1).length"] == "0"
}

package func alternateFiles(_ song: SongFields) throws -> [String] {
    guard let count = Int(song["another_song.length"] ?? "0") else { throw ModKitError("invalid alternate count") }
    return try (1..<max(1, count)).map { i in
        let key = "another_song.\(i).song_file_name"
        guard let path = song[key] else { throw ModKitError("missing \(key)") }
        return path
    }
}

package func extractSong(_ data: Data, _ original: Int, _ runtime: Int, source: String = "<pv_db>",
                         bindings: [String: Int] = [:], official: [String: String] = [:]) throws -> (Data, [String: String]) {
    let old = try pvName(original), new = try pvName(runtime)
    let parsed = try parsePV(data, source, only: original)
    var song = parsed.songs[original]!, result = Data(), refs = [String: String]()
    for row in parsed.rows {
        var value = row.value
        if let costume = bindings[row.key] {
            value = String(costume)
            song[row.key] = value
        }
        if let dest = try resource(row.key, value, old, new, "\(source):\(row.line) \(old).\(row.key)") {
            if let supplied = official[value] {
                value = supplied
            } else {
                if !disabledScript(song, row.key) { refs[value] = dest }
                value = dest
            }
        }
        result.append(contentsOf: "\(new).\(row.key)=\(value)".utf8)
        result.append(row.eol)
    }
    try validateSong(song, "\(source):\(old)", bindings: bindings)
    return (result, refs)
}

private let costumes = Dictionary(uniqueKeysWithValues: try! tables["MAPPING"].pairs.map {
    ($0.0, try String($0.1.items[1].integer))
})

package func validateSong(_ song: SongFields, _ location: String, bindings: [String: Int] = [:]) throws {
    for (key, value) in song where key.wholeMatch(of: #/performer\.[0-5]\.costume/#) != nil {
        let prefix = String(key.dropLast("costume".count))
        guard let chara = song[prefix + "chara"], costumes[chara] == value || bindings[key].map(String.init) == value,
              song[prefix + "pv_costume"] == value
        else { throw ModKitError("\(location): unbound costume") }
    }
    for key in try ["song_name", "song_file_name"] + mediaFields(song, location) {
        if (song[key] ?? "").trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            throw ModKitError("\(location): missing \(key)")
        }
    }
    guard song["movie_pv_type", default: "ONLY"] == "ONLY", song["movie_surface", default: "FRONT"] == "FRONT"
    else { throw ModKitError("\(location): unsupported movie type or surface") }
    if song.keys.contains(where: { $0.hasPrefix("another_song.") }) {
        try validateAlternates(song, location)
    }
    var scripts = Set<[UInt8]>()
    for difficulty in ["easy", "normal", "hard", "extreme"] {
        let prefix = "difficulty.\(difficulty)."
        let size = song[prefix + "length"] ?? "0"
        guard let count = Data(size.utf8).decimal, count <= song.count else {
            throw ModKitError("\(location): invalid \(prefix)length")
        }
        var indices = Set<Int>()
        for key in song.keys where key.hasPrefix(prefix) && !key.hasSuffix(".length") {
            guard let index = Int(key.components(separatedBy: ".")[2]) else {
                throw ModKitError("\(location): invalid index \(key)")
            }
            indices.insert(index)
        }
        if !indices.isEmpty {
            let version = song[prefix + "0.script_format"] ?? ""
            guard version.wholeMatch(of: #/0x[0-9a-fA-F]{8}/#) != nil,
                  Int(version.dropFirst(2), radix: 16)! <= 0x16030121 else {
                throw ModKitError("\(location): invalid \(prefix)0.script_format")
            }
        }
        if size == "0", indices == [0], song[prefix + "length"] != nil { continue }
        guard indices == Set(0..<count) else {
            throw ModKitError("\(location): \(prefix)length differs from chart indices")
        }
        var editions = Set<Int>()
        for index in indices.sorted() {
            let stem = "\(prefix)\(index)."
            for (field, pattern) in chartPatterns {
                guard (song[stem + field] ?? "").wholeMatch(of: pattern) != nil else {
                    throw ModKitError("\(location): invalid or missing \(stem)\(field)")
                }
            }
            guard let edition = Int(song[stem + "edition"]!), editions.insert(edition).inserted,
                  scripts.insert(Array(song[stem + "script_file_name"]!.utf8)).inserted else {
                throw ModKitError("\(location): duplicate edition or chart \(stem)")
            }
        }
    }
    if scripts.isEmpty { throw ModKitError("\(location): missing normal-mode charts") }
}

private let chartPatterns: [(String, Regex<Substring>)] = [
    ("edition", #/[0-9]+/#), ("version", #/[0-9]+/#),  // T01。星级不影响收谱。
    ("script_format", #/0x[0-9a-fA-F]{8}/#), ("script_file_name", #/.+/#),
]

private func validateAlternates(_ song: SongFields, _ location: String) throws {
    guard let length = song["another_song.length"], length.wholeMatch(of: #/[1-9][0-9]?/#) != nil else {
        throw ModKitError("\(location): invalid alternate count")
    }
    let count = Int(length)!
    let active = song.keys.filter { $0.hasPrefix("another_song.") && $0 != "another_song.length" }
        .map { $0.components(separatedBy: ".")[1] }
    guard Set(active) == Set((0..<count).map(String.init)) else { throw ModKitError("\(location): alternate index gap") }
    for i in 0..<count {
        let prefix = "another_song.\(i)."
        if (song[prefix + "name"] ?? "").isEmpty || (i > 0 && (song[prefix + "song_file_name"] ?? "").isEmpty) {
            throw ModKitError("\(location): missing title or audio for alternate \(i)")
        }
    }
    if try Set(alternateFiles(song).map { Array($0.utf8) }).count != count - 1 {
        throw ModKitError("\(location): duplicate alternate audio")
    }
}
