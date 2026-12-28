import Foundation

// U08、A04。预览算出本次实际使用的衣装包和编号，合表直接写入同一份结果。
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
            var notices = [String]()
            let files = try (pack.get("resources")?.items ?? []).map { row -> JSON in
                let path = Data(try row["path"].text.utf8)
                if let winner = owners[path] {
                    let owner = try active.first { try $0["id"].text == winner }!
                    return try row.merging(["winner": .string(winner), "status": .string("covered"),
                                            "reason": .string("被《\(displayName(owner))》盖住")])
                }
                owners[path] = id
                return try row.merging(["winner": .string(id), "status": .string("ok")])
            }
            let songs = try pack["songs"].items.map { song -> JSON in
                guard try song["status"].text == "ok", let needs = song.get("needs") else { return song }
                if japanese == nil { japanese = try library.catalog.inputs.costumes(library.catalog.product.rom, assets: [:]) }
                let use = try needs.pairs.compactMap { key, wanted -> (String, JSON)? in
                    let chosen = try Self.binding(wanted, field: key, owner: id, japanese: japanese!, in: active) { notice in
                        if !notices.contains(notice) { notices.append(notice) }
                    }
                    return chosen.map { (key, $0) }
                }
                return try song.merging(["recommended": .object(use)])
            }
            let result = try pack.merging(["resources": .array(files), "songs": .array(songs)])
            guard !notices.isEmpty else { return result }
            return try result.merging(["notes": .strings((pack.get("notes")?.strings ?? []) + notices)])
        }
        resources = owners
    }

    private static func binding(_ need: JSON, field: String, owner: String, japanese: [String:Set<Int>],
                                in packs: [JSON], note: (String) -> Void) throws -> JSON? {
        // 旧预制包的固定衣装号不代表当前已装。只按角色与源 COS 查本次方案。
        let role = try need["character"].text, number = try need["source"].integer
        let wanted: JSON = ["character": .string(role), "source": .int(number)]
        if number <= 499 && japanese[role]?.contains(number) == true {
            // 强制穿着需要把原值交给歌表校验。仅推荐的官方衣装无需绑定。
            guard field.hasSuffix(".costume") else { return nil }
            return try wanted.merging(["costume": .int(number)])
        }
        var matches = [(pack: JSON, row: JSON)]()
        for pack in packs {
            if let row = try (pack.get("costumes")?.items ?? []).first(where: { row in
                try row["status"].text == "ok" && row["character"].text.utf8.prefix(3).elementsEqual(role.utf8)
                    && row["sourceCos"].integer == number
            }) {
                if try pack["id"].text == owner {
                    matches = [(pack, row)]
                    break
                }
                matches.append((pack, row))
            }
        }
        guard let first = matches.first else {
            note("没找到指定衣装，已用默认衣装")
            return try wanted.merging(["costume": .int(1)])
        }
        if matches.count > 1 { try note("使用《\(displayName(first.pack))》的衣装") }
        return try wanted.merging(["package": first.pack["id"], "costume": first.row["cos"], "module": first.row["id"]])
    }
}
