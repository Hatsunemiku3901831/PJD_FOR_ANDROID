import Foundation

// U01、R05。后续合表都从本次预览取得启用包。按包查询与跨包查询共用相同的有效目录。
struct AndroidSources {
    let packs: [AndroidPack]
    private let byID: [String: Int]

    init(_ docs: [JSON], library: DeviceLibrary) throws {
        let packs = try docs.map { try AndroidPack($0, library: library) }
        self.packs = packs
        byID = Dictionary(uniqueKeysWithValues: packs.indices.map { (packs[$0].input.id, $0) })
    }

    subscript(_ id: String) -> AndroidPack? {
        byID[id].map { packs[$0] }
    }

    func file(_ path: String, preferring id: String? = nil) -> URL? {
        if let id, let item = self[id]?.file(path) { return item }
        return packs.lazy.compactMap { $0.file(path) }.first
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
        let parts = try previewParts(files, facts: facts, resources: true, assigned: assigned.paths, step: step)
        let hasParts = try !parts["resources"].items.isEmpty || ["costumes", "items"].contains { key in
            try parts[key].items.contains { try $0["status"].text == "ok" }
        }
        let viable = try songs.contains { try $0["status"].text == "ok" }
        var doc = try parts.merging(["scene": .bool(assigned.scene)])
        if !hasParts && !viable && !assigned.scene {
            let why = !songs.isEmpty ? "没有合格的歌曲" : files.costumes ? "没有合格的衣装" : "没有可以使用的文件"
            doc = try doc.merging(["reason": .string(why)])
        }
        return doc
    }

    func refreshParts(_ doc: JSON, input: AndroidInput, facts: DeviceFacts) throws -> JSON {
        let parts = try inspectParts(input, songs: doc["songs"].items, facts: facts, step: AndroidWork.step)
        let fixed = try JSON.object(doc.pairs.filter { $0.0 != "reason" })
        let notes = try Set(doc["notes"].strings + parts["notes"].strings).sorted()
        return try fixed.merging(parts).merging(["base": .string(catalog.manifest), "notes": .strings(notes)])
    }
}
