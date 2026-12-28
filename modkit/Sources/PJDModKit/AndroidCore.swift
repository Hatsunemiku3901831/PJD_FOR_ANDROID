import Foundation

// E03、E07。只认配置字段，不以文件夹名、展示名或作者代替。歌表只供计数和核对另唱。
struct AndroidCore {
    let rows: [Int: SongFields]

    static func matches(_ config: JSON) -> Bool {
        if case .string("Eden Project - Core") = config.get("name") { return true }
        return false
    }

    init(_ files: DevicePackFiles, notes: inout [String]) throws {
        var songs = [Int: SongFields](), messages = [String]()
        for url in files.registrations["mod_pv_db.txt"] ?? [] {
            let table = try parsePV(Data(contentsOf: url), url.lastPathComponent, report: { messages.append($0) })
            songs.merge(table.songs) { first, _ in first }
        }
        let count = songs.values.filter { song in
            song.contains { key, path in
                key.hasSuffix(".script_file_name") && files.files[MediaSource.key(path)] != nil
            }
        }.count
        if count > 0 { notes.append("Core 里有 \(count) 首自带谱面的歌，没有列出") }
        notes += songNotes(messages)
        rows = songs.filter { $0.value["another_song.length"] != nil }
    }
}

extension DeviceLibrary {
    // E06。无论是否命中整库缓存都从启用的素材库按表序核对原件，音频直接挂库内路径。
    func applyCore(_ sources: AndroidSources, preview: AndroidPreview, scenes: SceneLayerPlan,
                   music: URL, result: inout AndroidResult, notes: inout [String: [String]]) throws {
        let providers = sources.packs.filter { $0.input.core != nil }
        if providers.isEmpty {
            for pack in preview.selection.packs where pack.get("kind")?.pythonString == "素材库" {
                let id = try pack["id"].text
                if preview.prior?.get("messages")?.get(id) != nil {
                    notes[id, default: []].append("已恢复原版另唱列表")
                }
            }
            return
        }
        var accepted = [String: [Int]]()
        for provider in providers where scenes.keys.contains(where: { $0.pack == provider.input.id }) {
            notes[provider.input.id, default: []].append("已使用 Core 的场景素材")
        }
        var additions = [Int: [CoreVoice]](), indices = [Int: Int]()
        for pin in catalog.coreVoices {
            let fields = try pin.items
            let pv = try fields[0].integer, name = try fields[1].text
            indices[pv, default: 0] += 1
            let index = indices[pv]!
            for source in providers {
                try AndroidWork.check()
                let input = source.input
                do {
                    let track = try CoreVoice(input, pv: pv, index: index, name: name, sha: fields[2].text)
                    additions[pv, default: []].append(track)
                    accepted[input.id, default: []].append(pv)
                    break
                } catch let error as ModKitError {
                    try AndroidWork.propagate(error)
                    notes[input.id, default: []].append("原号 \(pv) 的另唱 \(name) 没有加入：\(error.message)")
                }
            }
        }
        if additions.isEmpty { return }
        for (id, songs) in accepted {
            notes[id, default: []].append("为 \(Set(songs).count) 首原版歌增加了 \(songs.count) 条另唱")
        }
        let database = music.appendingPathComponent("romfs/" + databasePath)
        let file = exists(database) ? database : base.files.appendingPathComponent("rom/" + databasePath)
        let original = try Data(contentsOf: file)
        let updated = try coreDatabase(original, additions)
        try updated.writeFile(database)
        for pv in additions.keys.sorted() {
            for track in additions[pv]! {
                try result.add("/" + switchRoot + track.path, from: track.file, owner: track.owner)
            }
        }
    }
}

private struct CoreVoice {
    let path: String, file: URL, owner: String
    let original: SongFields, alternate: SongFields

    init(_ input: AndroidInput, pv: Int, index: Int, name: String, sha: String) throws {
        guard let row = input.core?.rows[pv] else { throw ModKitError("没有这个原号的另唱登记") }
        path = "sound/song/" + name
        let prefix = "another_song.\(index)."
        guard let length = Int(row["another_song.length"]!), index < length,
              row[prefix + "song_file_name"] == "rom/" + path else { throw ModKitError("登记的文件名不符") }
        guard let source = input.files.files[path], source.path == path else { throw ModKitError("缺音频文件") }
        guard try digest(source.url.path) == sha else { throw ModKitError("文件 SHA-256 不符") }
        owner = input.files.title
        file = source.url
        let allowed = try presetTables["allowed"].strings
        func labels(_ stem: String) -> SongFields {
            var labels = SongFields()
            for key in allowed { labels[key] = row[stem + key] }
            return labels
        }
        original = labels("another_song.0.")
        var values = labels(prefix)
        guard values["name"]?.isEmpty == false else { throw ModKitError("没有另唱名称") }
        values["song_file_name"] = "rom/" + path
        alternate = values
    }
}

// 不重排日版原行。只替换日期和已有的长度，新增的字段用原合表器按键插入。
private func coreDatabase(_ data: Data, _ groups: [Int: [CoreVoice]]) throws -> Data {
    var original = Data(), extra = [Data]()
    var rows = [Int: SongFields]()
    for line in data.lines(keepingEnds: true) {
        let key = line.prefix { $0 != 61 }
        if key.starts(with: "pv_".utf8), let dot = key.firstIndex(of: 46),
           let pv = key.dropFirst(3).prefix(while: { $0 != 46 }).decimal, groups[pv] != nil {
            let field = String(decoding: key[(dot+1)...], as: UTF8.self)
            if ["date", "another_song.length", "song_name"].contains(field) {
                let value = String(decoding: line.dropFirst(key.count + 1).prefix { $0 != 10 && $0 != 13 }, as: UTF8.self)
                rows[pv, default: [:]][field] = value
                if field == "date" || field == "another_song.length" { continue }
            }
        }
        original.append(line)
    }
    for (pv, voices) in groups {
        guard let row = rows[pv], let raw = row["date"], let date = Int(raw), date < Int.max else {
            throw ModKitError("日版歌表缺原号 \(pv) 的日期")
        }
        let name = try pvName(pv)
        func emit(_ key: String, _ value: String) {
            extra.append(Data("\(name).\(key)=\(value)\n".utf8))
        }
        var length = Int(row["another_song.length"] ?? "0") ?? 0
        if length == 0 {
            var main = voices[0].original
            if main["name"] == nil { main["name"] = row["song_name"] }
            for (key, value) in main { emit("another_song.0." + key, value) }
            length = 1
        }
        for voice in voices {
            for (key, value) in voice.alternate { emit("another_song.\(length)." + key, value) }
            length += 1
        }
        emit("another_song.length", String(length))
        emit("date", String(date + 1))
    }
    return try extendPV(original, extra)
}
