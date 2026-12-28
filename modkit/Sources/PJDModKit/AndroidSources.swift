import Foundation

// U01、R05。后续合表都从本次预览取得启用包。按包查询与跨包查询共用相同的有效目录。
struct AndroidSources {
    let packs: [AndroidPack]
    private let byID: [String: Int]

    init(_ docs: [JSON], library: DeviceLibrary) throws {
        var packs = try docs.map { try AndroidPack($0, library: library) }
        let roots = Dictionary(uniqueKeysWithValues: packs.map { ($0.input.id, (data: $0.data, files: $0.files)) })
        for i in packs.indices { packs[i].mediaRoots = roots }
        self.packs = packs
        byID = Dictionary(uniqueKeysWithValues: packs.indices.map { (packs[$0].input.id, $0) })
    }

    subscript(_ id: String) -> AndroidPack? {
        byID[id].map { packs[$0] }
    }

    // 预览与应用按同一个生效翻唱取歌表和媒体，谱和场景素材仍从原歌所在包读取。
    func presentation(_ item: DMLSong, row: JSON) throws -> (song: DMLSong, files: DevicePackFiles?) {
        let input = try row.get("rewrite").flatMap { try self[$0.text]?.input }
        let cover = input?.tracks.first { $0.pv == item.pv }
        return (cover.map { item.presented(by: $0) } ?? item, input?.files)
    }

    func file(_ path: String, preferring id: String? = nil) -> URL? {
        guard let match = media(path, preferring: id), let owner = match.owner else { return nil }
        return self[owner]?.file(match.path)
    }

    func media(_ path: String, preferring id: String?, official: [String: String] = [:]) -> MediaSource? {
        MediaSource.find([path], preferring: id, order: packs.map(\.input.id), official: official) {
            self[$0]?.file($1) != nil
        }
    }
}

extension AndroidPack {
    func file(_ path: String) -> URL? { input.files.files[path.lowercased()]?.url }

    func stored(_ record: JSON, or generated: URL) throws -> URL {
        guard let name = record.get("origin") else { return generated }
        let path = try name.text
        try require(files.get(path) != nil, "《\(input.files.title)》缺少 \(path)")
        return data.appendingPathComponent(path)
    }
}

extension DeviceLibrary {
    func inspectParts(_ input: AndroidInput, songs: [JSON], facts: DeviceFacts, step: DeviceStep) throws -> JSON {
        let files = input.files
        let assigned = try assignedFiles(input, songs: songs, facts: SceneFacts(base.files, facts))
        let paths = try files.songFiles(songs, assigned: assigned.paths)
        let parts = try previewParts(files, facts: facts, resources: true, assigned: paths,
                                     atlasBytes: sceneLimits.atlasBytes, step: step)
        let hasParts = try parts.get("labels") != nil || !parts["resources"].items.isEmpty || ["costumes", "items"].contains { key in
            try parts[key].items.contains { try $0["status"].text == "ok" }
        }
        let viable = try songs.contains { try ["ok", "unbacked"].contains($0["status"].text) }
        var doc = try parts.merging(["scene": .bool(assigned.scene)])
        let audio = try files.audio.other(files)
        if audio.truth { doc = try doc.merging(["audio": audio]) }
        if !files.movieRecords.isEmpty { doc = try doc.merging(["movies": .bool(true)]) }
        if input.core != nil { return try doc.merging(["kind": .string("素材库")]) }
        if !hasParts && !viable && !assigned.scene {
            let why = !songs.isEmpty ? "没有合格的歌曲" : files.costumes ? "没有合格的衣装" : "没有可以使用的文件"
            doc = try doc.merging(["reason": .string(why)])
        }
        return doc
    }

    // 带底清单的旧导入包可以重查原件。上游的展示记录只有背景信息，没有原件索引。
    func withSongMedia(_ doc: JSON) throws -> JSON {
        guard try doc["enabled"].boolean, doc.get("base") != nil,
              try doc["songs"].items.contains(where: { song in
                  guard song.get("voice") == nil || song.get("moviePaths") == nil else { return false }
                  return try ["ok", "unbacked"].contains(song["status"].text)
              }) else { return doc }
        let input = try AndroidPack(doc, library: self).input
        return try refreshParts(doc, input: input, facts: catalog.facts())
    }

    func refreshParts(_ doc: JSON, input: AndroidInput, facts: DeviceFacts) throws -> JSON {
        let songs = try input.songRows { _ in try AndroidWork.check() }
        let parts = try inspectParts(input, songs: songs, facts: facts, step: AndroidWork.step)
        let fixed = try JSON.object(doc.pairs.filter { !["reason", "audio", "movies"].contains($0.0) })
            .merging(["songs": .array(songs)])
        let notes = try Set(doc["notes"].strings + parts["notes"].strings).sorted()
        return try fixed.merging(parts).merging(["base": .string(catalog.manifest), "notes": .strings(notes)])
    }
}
