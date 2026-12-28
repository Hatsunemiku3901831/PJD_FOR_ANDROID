import Foundation

// 同批第二个包可以引用第一个包尚未发布的原件。只在整批收完时移动实际被用到的目录。
struct AndroidStorage {
    let root: URL
    var staged = [String: URL]()

    init(_ library: DeviceLibrary) {
        root = library.root.appendingPathComponent("files")
    }

    func directory(_ hash: String) -> URL {
        (staged[hash] ?? root.appendingPathComponent(hash)).appendingPathComponent("data")
    }

    func load(_ hash: String) throws -> AndroidUpdate {
        let data = directory(hash)
        let index = try JSON.read(data.deletingLastPathComponent().appendingPathComponent("index.json").path)
        try require(fingerprint(index) == hash, "清单摘要不符")
        return try AndroidUpdate(folder: data, config: Self.config(data), index: index, owner: hash, depot: directory)
    }

    static func config(_ folder: URL) throws -> JSON {
        do { return try toml(Data(contentsOf: resolve([folder], "config.toml"))) }
        catch let e as ModKitError { throw ModKitError("config.toml 格式错误，\(e.message)") }
    }
}

struct AndroidSubmission {
    let id: String, config: JSON, original: AndroidOriginals, payload: URL
    let number: Int, nested: Bool
}

struct AndroidChoice {
    let view: AndroidUpdate, original: AndroidOriginals
    let rule: String?, old: Int?

    func messages(_ before: JSON, title: String, enabled: Bool, songs: [JSON], audio: AudioLibrary) throws -> [String] {
        let owner = try before["id"].text
        func numbers(_ rows: [JSON]) throws -> Set<Int> {
            try Set(rows.compactMap { row in
                guard try audio.resolve(row, owner: owner)["status"].text == "ok" else { return nil }
                return try row["original"].integer
            })
        }
        var notes = [String]()
        if rule != nil { notes.append("这是更新包，已合到《\(title)》上") }
        if !enabled { notes.append("已更新，仍为停用") }
        let missing = try numbers(before["songs"].items).subtracting(numbers(songs)).sorted()
        if missing.count == 1 {
            notes.append("更新后少了 \(missing[0])，旧成绩仍保留")
        } else if !missing.isEmpty {
            notes.append("更新后少了 \(missing.count) 首，" + missing.map(String.init).joined(separator: "、"))
        }
        return notes
    }
}

extension AndroidIntake {
    mutating func register(_ original: AndroidOriginals, payload: URL, name: String, nested: Bool) throws -> AndroidSubmission {
        let folder = payload.appendingPathComponent("data")
        let raw = try AndroidStorage.config(folder)
        let config = try raw.get("name")?.truth == true ? raw : raw.merging(["name": .string(name)])
        let id = packagePrefix(folder, config: config)
        hashes[id, default: []].append(original.hash)
        return AndroidSubmission(id: id, config: raw, original: original, payload: payload,
                                 number: hashes[id]!.count, nested: nested)
    }

    // 只比较原始摘要序列，不沿它们找文件。包不完整时仍让普通导入修复。
    func replays() throws -> [String: Int] {
        var selected = [String: Int]()
        for pack in packs {
            let id = try pack["id"].text
            guard let incoming = hashes[id], let old = pack.get("inputs"),
                  try old["hashes"].strings == incoming else { continue }
            do { _ = try AndroidPack(pack, library: library) }
            catch let error as ModKitError {
                try AndroidWork.propagate(error)
                continue
            }
            selected[id] = try old["accepted"].integer
        }
        return selected
    }

    func prepare(_ item: AndroidSubmission, replay: Int?) throws -> AndroidChoice {
        let original = item.original
        let old = try packs.firstIndex { try $0["id"].text == item.id }
        if replay == item.number, let old {
            let prior = try storage.load(packs[old]["input"].text)
            return try AndroidChoice(view: prior, original: original, rule: packs[old].get("updateRule")?.text, old: old)
        }
        let fresh = try AndroidUpdate(folder: item.payload.appendingPathComponent("data"), config: item.config,
                                      index: original.files, depot: storage.directory)
        // U02。同一份完整输入可以直接修复缺失的旧目录，不必先打开损坏的清单。
        if replay == nil, let old, let input = try packs[old].get("input")?.text, input != original.hash {
            let prior = try storage.load(input)
            let (view, rule) = try fresh.choose(prior)
            if let rule {
                let merged = try AndroidOriginals(merged: view, omitted: original.omitted)
                return AndroidChoice(view: view, original: merged, rule: rule, old: old)
            }
        }
        return AndroidChoice(view: fresh, original: original, rule: nil, old: old)
    }
}
