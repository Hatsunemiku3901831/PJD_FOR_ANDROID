import Foundation

// B01。仅看已经通过选谱的指令，不扫描参数。CHANGE_FIELD 本身不算 3D。
let sceneCommands: Set<Int> = [7, 12, 13, 27, 31, 38, 42, 43, 47, 66, 74, 76, 77, 81]

// 预览和应用都走同一份场景计划。预览只计大小，不保存任何转换件。
struct SceneOutput {
    private var target: DeviceOutput?
    var upperBound = false
    private(set) var files = [(String, JSON)]()

    init(_ out: URL?, pack: DevicePackFiles) {
        target = out.map { DeviceOutput(root: $0, originals: pack.originals) }
    }

    var writing: Bool { target != nil }

    mutating func copy(_ path: String, from source: URL, record: JSON) throws {
        if let target {
            let file = target.root.appendingPathComponent("files/" + path)
            try FileManager.default.createDirectory(at: file.deletingLastPathComponent(), withIntermediateDirectories: true)
            try FileManager.default.copyItem(at: source, to: file)
        }
        files.append((path, record))
    }

    mutating func put(_ path: String, _ data: Data) throws {
        if target != nil {
            try target!.put(path, data)
            files.append(target!.files.last!)
        } else { files.append((path, ["bytes": .int(data.count)])) }
    }

    mutating func put(_ path: String, _ members: [(String, [Data])], compressed: Bool, stored: [Int: Int] = [:]) throws {
        if target != nil {
            try target!.put(path, members, compressed: compressed, stored: stored)
            files.append(target!.files.last!)
        } else {
            let size = try archiveSize(members, compressed: compressed, stored: stored, upperBound: upperBound)
            files.append((path, ["bytes": .int(size)]))
        }
    }

    // 已在分析时解过模型。改写内部名称和贴图号不改变原长，贴图沿用原来的压缩正文。
    mutating func measureModel(_ path: String, _ archive: DeviceArchive, names: [String], replacing model: String) throws {
        var bytes = archiveHeader(names, compressed: true)
        for i in names.indices {
            let member = archive.stored(i)
            if member.size == 0 { bytes += try archiveBound(member.packed.count) }
            else if archive.names[i] == model { bytes += try archiveBound(member.size) }
            else { bytes += member.packed.count }
        }
        files.append((path, ["bytes": .int(bytes)]))
    }

    mutating func measureAuth(_ path: String, _ archive: DeviceArchive, renamed: (String) -> String?) throws {
        var names = [String](), size = 0
        for (i, member) in archive.names.enumerated() {
            if let name = renamed(member) {
                let original = archive.stored(i)
                names.append(name)
                size += original.size == 0 ? original.packed.count : original.size
            } else {
                // 未登记的成员没有经过依赖检查，仍要解开，预览和应用才能识别同一份坏归档。
                names.append(member)
                size += try archive.data(i).count
            }
        }
        files.append((path, ["bytes": .int(archiveHeader(names, compressed: false) + size)]))
    }

    mutating func put(_ path: String, archive: DeviceArchive, names: [String],
                      replacing: (name: String, data: Data)? = nil) throws {
        var stored = [Int: Int]()
        let members = archive.names.indices.map { i -> (String, [Data]) in
            if let replacing, archive.names[i] == replacing.name { return (names[i], [replacing.data]) }
            let member = archive.stored(i)
            if member.size > 0 { stored[i] = member.size }
            return (names[i], [member.packed])
        }
        try put(path, members, compressed: true, stored: stored)
    }
}

extension AndroidPreview {
    func scenePreview() throws -> SceneLayerPlan {
        var candidates = Set<String>(), covers = Set<String>(), shared = Set<String>()
        for pack in active {
            let id = try pack["id"].text
            let songs = try pack["songs"].items.filter { try $0["status"].text == "ok" }
            if pack.get("scene")?.truth == true {
                shared.insert(id)
                if !songs.isEmpty { candidates.insert(id) }
            }
            // 开关供音包可能改变多根同号的胜者，翻唱也能改变歌级场景。
            for song in songs {
                if song.get("registration") != nil { candidates.insert(id) }
                if let cover = try song.get("rewrite")?.text {
                    candidates.insert(id)
                    covers.insert(cover)
                }
            }
        }
        let needed = candidates.union(covers)
        let sources = try AndroidSources(active.filter { try needed.contains($0["id"].text) }, library: library)
        var selected = [String: [SceneSong]]()
        for source in sources.packs where candidates.contains(source.input.id) {
            let songs = try source.input.scenePreview(source.doc["songs"].items, sources: sources)
            if songs.contains(where: \.isScene) { selected[source.input.id] = songs }
        }
        // 确有三维场景才查公共登记。带歌曲的包也能按总次序供给其他歌。
        guard !selected.isEmpty else {
            SceneStudy.latest = [:]
            return try scenePlan([])
        }
        var requests = [SceneRequest]()
        for pack in active {
            let id = try pack["id"].text
            guard selected[id] != nil || shared.contains(id) else { continue }
            let input = try sources[id]?.input ?? AndroidPack(pack, library: library).input
            requests.append(try SceneRequest(input, doc: pack, songs: selected[id] ?? [], out: nil))
        }
        let facts = try SceneFacts(library.base.files, library.catalog.facts()), reuse = try SceneReuse(self)
        func parts(upperBound: Bool) throws -> [(id: String, title: String, part: JSON)] {
            let result = try convertScenes(requests, facts: facts, reuse: reuse, upperBound: upperBound) { _, _, _, _ in }
            return requests.compactMap { request in
                result[request.files.id].map { (request.files.id, request.files.title, $0.part) }
            }
        }

        // 有跨包引用。任一首的上界超过上限，整批按实际压缩长度重算，提示只用精确值。
        let limits = library.sceneLimits
        let estimated = try parts(upperBound: true)
        let exceeded = try estimated.contains { pack in
            try pack.part["songs"].pairs.contains { _, song in
                try (song.get("usage")?["bytes"].integer ?? 0) > limits.bytes
            }
        }
        return try scenePlan(exceeded ? parts(upperBound: false) : estimated, limits: limits)
    }
}

private extension AndroidInput {
    func scenePreview(_ rows: [JSON], sources: AndroidSources) throws -> [SceneSong] {
        let selected = Dictionary(uniqueKeysWithValues: tracks.map { ($0.pid, $0) })
        var songs = [SceneSong]()
        for row in rows where try row["status"].text == "ok" {
            let id = try row["id"].text
            guard let track = selected[id] else { continue }
            let slot = try row["slot"].integer, movie = try row["pv"]["base"].text == "movie"
            let old = try pvName(track.pv), new = try pvName(slot)
            var fields = try sources.presentation(track, row: row).song.song
            let extra = sceneFields[track.pv, default: [:]]
            guard SceneSong.hasFields(fields) || SceneSong.hasFields(extra) else { continue }
            let picked = try PickedCharts(&fields, pv: track.pv, files: files, movie: movie, out: nil)
            let charts = picked.charts.map { ($0.source, $0.name.replacing(old, with: new, maxReplacements: 1)) }
            songs.append(SceneSong(id: id, original: track.pv, slot: slot, rows: fields, dropped: fields,
                                   field: picked.sceneSlots.select(extra), movie: movie,
                                   movieOnly: fields["movie_pv_type"] == "ONLY", charts: charts,
                                   lyricEdits: picked.lyricEdits, hasScene: picked.hasScene,
                                   missingMovie: try !movie && row["pv"]["movie"].truth))
        }
        return songs
    }
}
