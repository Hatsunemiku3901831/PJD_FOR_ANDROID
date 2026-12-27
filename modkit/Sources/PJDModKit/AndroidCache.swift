import Foundation

// 上次应用前的有效记录决定重合的候选，已转换的行只能说明当时谁胜出。
struct AndroidCache {
    let packs: [JSON]
    let converted: [JSON]

    // 整包被盖住时可能确实没有转换行。用 null 区分这种情况和意外缺失的记录。
    static func save(_ store: DeviceLibrary, packs: [JSON]) throws -> [JSON] {
        let ids = try packs.map { try $0["id"].text }
        let docs = try Dictionary(uniqueKeysWithValues: store.packages().map { (try $0["id"].text, $0) })
        let hashes = try JSON.object(ids.map { id in
            (id, try docs[id].map { JSON.string(try sha256($0.stored)) } ?? .null)
        })
        let selection: JSON = ["packs": .array(packs), "converted": hashes]
        try selection.withRecordDigest().save(store.root.appendingPathComponent("selection.json").path)
        return ids.compactMap { docs[$0] }
    }

    init(_ store: URL, ids: [String]) throws {
        let path = try checkedFile(store.path, "selection.json")
        guard let selection = try? JSON.readRecord(path) else { throw ModKitError("selection.json 读不出来") }
        let packs = try selection["packs"].items
        self.packs = packs
        try require(packs.count == ids.count, "selection.json 的选择数量不符")
        let hashes = try Dictionary(uniqueKeysWithValues: selection["converted"].pairs.map { (Data($0.0.utf8), $0.1) })
        try require(hashes.count == ids.count, "selection.json 的包数不符")
        converted = try zip(ids, packs).compactMap { id, pack in
            try AndroidWork.check()
            try checkPackRecord(pack, id: id, file: "selection.json")
            try require(!id.contains("/") && safeRelative(id) == id, "selection.json 的 \(id) 记录不符")
            let name = "Packs/\(id)/pack.json"
            guard let hash = hashes[Data(id.utf8)] else { throw ModKitError("selection.json 缺少 \(id)") }
            let file = try checkedFile(store.path, name)
            if case .null = hash {
                try require(!FileManager.default.fileExists(atPath: file), "多余的转换记录 \(name)")
                return nil
            }
            guard let data = try? Data(contentsOf: URL(fileURLWithPath: file)), try sha256(data) == hash.text else {
                throw ModKitError("转换记录 \(name) 不完整")
            }
            return try JSON.parse(data, name: name)
        }
    }
}

// 自身摘要只在落盘时附加，读回先剥掉，再供列表、重合和重导共用。
extension JSON {
    private var recordBody: JSON {
        get throws { try .object(pairs.filter { $0.0 != "sha256" }) }
    }

    func withRecordDigest() throws -> JSON {
        let body = try recordBody
        return try body.merging(["sha256": .string(fingerprint(body))])
    }

    static func readRecord(_ path: String) throws -> JSON {
        let stored = try JSON.read(path)
        let body = try stored.recordBody
        try require(stored["sha256"].text == fingerprint(body), "记录摘要不符")
        return body
    }
}

func checkPackRecord(_ doc: JSON, id: String, file: String) throws {
    try require(doc["format"].text == "pjdfa-pack/1" && doc["id"].text == id, file)
}
