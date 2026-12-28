import Foundation

extension DevicePackFiles {
    func songFiles(_ songs: [JSON], assigned: Set<String>) throws -> Set<String> {
        let originals = try Set(songs.compactMap { row in
            try row.get("charts") == nil ? nil : row["original"].integer
        })
        guard !originals.isEmpty else { return assigned }
        return assigned.union(keys.filter { isOwnSceneName($0, originals: originals) })
    }
}

let missingOfficial = "游戏里没有这个文件，可能要先装对应的 DLC"

// A07、A08。底里没有的候选仍保留在原包。只有别的启用包也带同一路径时才说明补丁对象。
func resourceNotices(_ packs: [JSON]) throws -> [JSON] {
    var owners = [String: [(id: String, name: String)]]()
    for pack in packs where try pack["enabled"].boolean {
        guard let paths = pack.get("provided") else { continue }
        let owner = try (pack["id"].text, displayName(pack))
        for path in try paths.strings { owners[path, default: []].append(owner) }
    }
    guard owners.values.contains(where: { $0.count > 1 }) else { return packs }
    return try packs.map { pack in
        guard try pack["enabled"].boolean, let groups = pack.get("skipped") else { return pack }
        let id = try pack["id"].text
        var skipped = [JSON]()
        for row in try groups.items {
            guard try row["reason"].text == missingOfficial else {
                skipped.append(row)
                continue
            }
            var byReason = [String: [String]]()
            for path in try row["paths"].strings {
                let other = owners[path.lowercased()]?.first { $0.id != id }
                let why = other.map { "这是给《\($0.name)》打的补丁，现在用不了" } ?? missingOfficial
                byReason[why, default: []].append(path)
            }
            for reason in byReason.keys.sorted() {
                skipped.append(["reason": .string(reason), "paths": .strings(byReason[reason]!)])
            }
        }
        return try pack.merging(["skipped": .array(skipped)])
    }
}
