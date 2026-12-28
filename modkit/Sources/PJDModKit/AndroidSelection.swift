import Foundation

// U08、A04。预览先确定引用的包。实际合表重新读到的该包衣装号只用于写进游戏。
struct AndroidSelection {
    let packs: [JSON]
    let resources: [Data: String]

    init(_ plan: AndroidSongPlan, library: DeviceLibrary) throws {
        let selected = try selectMovies(plan.packs, library: library)
        let active = try selected.filter { try $0["enabled"].boolean && $0.get("reason") == nil }
        var japanese: [String:Set<Int>]?
        var owners = [Data: String]()
        packs = try selected.map { pack in
            guard try pack["enabled"].boolean && pack.get("reason") == nil else { return pack }
            let id = try pack["id"].text
            let files = try (pack.get("resources")?.items ?? []).map { row -> JSON in
                let path = Data(try row["path"].text.utf8)
                let winner = owners[path] ?? id
                owners[path] = winner
                return try row.merging(["winner": .string(winner), "status": .string(winner == id ? "ok" : "covered")])
            }
            let songs = try pack["songs"].items.map { song -> JSON in
                guard try song["status"].text == "ok", let needs = song.get("needs") else { return song }
                if japanese == nil { japanese = try library.catalog.inputs.costumes(library.catalog.product.rom, assets: [:]) }
                let use = try needs.pairs.compactMap { key, wanted -> (String, JSON)? in
                    if wanted.get("module") != nil { return (key, wanted) }
                    let chosen = try Self.binding(wanted["character"].text, wanted["source"].integer,
                                                  japanese: japanese!, in: active)
                    return chosen.map { (key, $0) }
                }
                return try song.merging(["recommended": .object(use)])
            }
            return try pack.merging(["resources": .array(files), "songs": .array(songs)])
        }
        resources = owners
    }

    static func binding(_ role: String, _ number: Int, japanese: [String:Set<Int>], in packs: [JSON]) throws -> JSON? {
        if number <= 499 && japanese[role]?.contains(number) == true { return nil }
        let source: JSON = ["character": .string(role), "source": .int(number)]
        for pack in packs {
            for row in try pack.get("costumes")?.items ?? [] where try row["status"].text == "ok" {
                if try row["character"].text.utf8.prefix(3).elementsEqual(role.utf8) && row["sourceCos"].integer == number {
                    let owner = try source.merging(["package": pack["id"]])
                    guard let cos = row.get("cos") else { return owner }
                    return try owner.merging(["costume": cos, "module": row["id"]])
                }
            }
        }
        return try source.merging(["costume": .int(1)])
    }
}
