import Foundation

// 有效包按方案次序打开。读取前按原件清单核对，缓存命中也不能掩盖丢失或截短的输入。
struct AndroidPack {
    let doc: JSON, data: URL, files: JSON, input: AndroidInput
    var mediaRoots = [String: (data: URL, files: JSON)]()

    init(_ doc: JSON, library: DeviceLibrary) throws {
        self.doc = doc
        let name = try displayName(doc)
        let hash = try doc["input"].text
        let storage = AndroidStorage(library)
        let view: AndroidUpdate
        var checking = "index.json"
        do {
            view = try storage.load(hash)
            let originals = view.originals
            data = originals.contains(where: { $0.from != hash }) ? storage.root : view.folder
            let prefix = data.path.count + 1
            var paths = [(String, JSON)]()
            for file in originals {
                checking = file.path
                try require(!checkPlain(file.url.path) && deviceSize(file.url, directory: false) == file.row["bytes"].integer, "大小不符")
                paths.append((String(file.url.path.dropFirst(prefix)), file.row))
            }
            files = .object(paths)
        } catch {
            try AndroidWork.propagate(error)
            throw ModKitError("《\(name)》的 \(checking) 不完整，请重新导入")
        }
        input = try AndroidInput(view, name: doc["name"].text, originals: data,
                                 official: library.catalog.facts().paths, selected: doc["songs"].items)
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
        try AndroidSelection.binding(role, number, japanese: japanese, in: packs)
    }
}
