import Foundation

// 有效包按方案次序打开。读取前按原件清单核对，缓存命中也不能掩盖丢失或截短的输入。
struct AndroidPack {
    let doc: JSON, data: URL, files: JSON

    init(_ doc: JSON, library: DeviceLibrary) throws {
        self.doc = doc
        let name = try displayName(doc)
        let hash = try doc["input"].text
        let directory = library.root.appendingPathComponent("files/" + hash)
        data = directory.appendingPathComponent("data")
        var checking = "index.json"
        do {
            files = try JSON.read(directory.appendingPathComponent(checking).path)
            try require(fingerprint(files) == hash, "清单摘要不符")
            for (path, row) in try files.pairs {
                checking = path
                let url = data.appendingPathComponent(path)
                try require(!checkPlain(url.path) && deviceSize(url, directory: false) == row["bytes"].integer, "大小不符")
            }
        } catch {
            try AndroidWork.propagate(error)
            throw ModKitError("《\(name)》的 \(checking) 不完整，请重新导入")
        }
    }

    func read() throws -> AndroidInput {
        try AndroidInput(folder: data, name: doc["name"].text, records: files)
    }
}

// 先给所有衣装和资源分号，再按同一次序转换歌。后装的衣装也能被前面的歌引用。
struct AndroidBatch {
    let work: URL
    var packs = [JSON]()
    var costumes: JSON?

    func part(_ key: String, id: String) -> URL {
        work.appendingPathComponent("\(id)/\(key)/part.json")
    }

    func binding(_ role: String, _ number: Int, japanese: [String:Set<Int>]) throws -> JSON? {
        if number <= 499 && japanese[role]?.contains(number) == true { return nil }
        let source: JSON = ["character": .string(role), "source": .int(number)]
        for pack in packs {
            for row in try pack.get("costumes")?.items ?? [] where try row["status"].text == "ok" {
                if try row["character"].text.utf8.prefix(3).elementsEqual(role.utf8) && row["sourceCos"].integer == number {
                    return try source.merging(["costume": row["cos"], "module": row["id"], "package": pack["id"]])
                }
            }
        }
        return try source.merging(["costume": .int(1)])
    }
}
