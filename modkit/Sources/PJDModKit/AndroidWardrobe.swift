import Foundation

// F01–F04。包内先合各根的有效字串，再逐语言查找。跨包只保留两种写法各自的首个有效值。
struct CostumeNames {
    var grouped = SongFields(), legacy = SongFields()

    init(_ files: DevicePackFiles, notes: inout [String]) throws {
        var tables = [JSON]()
        for file in files.registrations["lang2/mod_str_array.toml"] ?? [] {
            let data = try Data(contentsOf: file)
            do { tables.append(try toml(data)) }
            catch {
                try AndroidWork.propagate(error)
                notes.append("文字表格式有误，其他内容照常使用")
            }
        }
        for language in ["cn", "", "en"] {
            let sources = tables.compactMap { language.isEmpty ? $0 : $0.get(language) }
            for (kind, group) in [(1, "module"), (2, "customize"), (2, "cstm_item")] {
                for table in sources {
                    guard let names = table.get(group), case .object(let pairs) = names else { continue }
                    for (key, value) in pairs {
                        guard let id = Int(key), let name = Self.name(value) else { continue }
                        let source = "\(kind)/\(id)"
                        if grouped[source] == nil { grouped[source] = name }
                    }
                }
            }
            for table in sources {
                guard case .object(let pairs) = table else { continue }
                for (key, value) in pairs {
                    guard let id = Int(key), let name = Self.name(value) else { continue }
                    for (kind, base) in [(1, 275), (2, 936)] where id >= base {
                        let source = "\(kind)/\(id - base)"
                        if legacy[source] == nil { legacy[source] = name }
                    }
                }
            }
        }
    }

    init(_ packs: [JSON]) throws {
        for pack in packs where try pack["enabled"].boolean {
            guard let names = pack.get("labels") else { continue }
            try grouped.merge(names["grouped"].fields) { first, _ in first }
            try legacy.merge(names["legacy"].fields) { first, _ in first }
        }
    }

    var doc: JSON { ["grouped": .fields(grouped), "legacy": .fields(legacy)] }
    var available: Bool { !grouped.isEmpty || !legacy.isEmpty }

    func title(_ kind: Int, _ number: Int) -> String? {
        let key = "\(kind)/\(number)"
        return grouped[key] ?? legacy[key]
    }

    static func name(_ value: JSON) -> String? {
        guard case .string(let title) = value else { return nil }
        let label = title.trimmingCharacters(in: .whitespacesAndNewlines)
        return label.isEmpty || label.contains(where: { $0 == "\t" || $0.isNewline }) ? nil : label
    }
}

// A02、A03。衣装和配饰与歌曲用同一份登记。角色部件号是当前方案内的引用，不是物品身份。
extension AndroidLedger {
    mutating func numberCostumes(_ packs: [JSON], library: DeviceLibrary, installed: Set<String>,
                                 recycle: Bool) throws -> [JSON] {
        let active = try packs.filter { try $0["enabled"].boolean && $0.get("reason") == nil }
        let fields = ["costumes", "items"]
        guard active.contains(where: { pack in fields.contains { pack.get($0)?.truth == true } }) else { return packs }
        let facts = try library.catalog.facts(), names = try CostumeNames(active)
        var numbers = [[String: Int]](), codes = [String: Int](), bindings = [String: Int]()
        var occupied = facts.cos
        for (index, field) in fields.enumerated() {
            let module = index == 0, pool: AndroidNumbers = module ? .module : .item
            var candidates = [AndroidNumber]()
            for pack in active {
                let owner = try pack["id"].text
                var byRole = [String: Int]()
                // 收包时已按表种与原号稳定排序，各根只保留首个合格同号件。
                for row in try pack.get(field)?.items ?? [] where try row["status"].text == "ok" {
                    let source = try row["source"].integer, id = "\(owner)/\(source)"
                    var kind: AndroidItemKind?
                    if module {
                        let role = try row["character"].text
                        let table = try costumeRole(role), key = try "\(role)/\(row["sourceCos"].integer)"
                        if byRole[key] == nil {
                            guard let code = (0..<499).first(where: { !occupied[table, default: []].contains($0) }) else {
                                continue
                            }
                            occupied[table, default: []].insert(code)
                            byRole[key] = code + 1
                        }
                        codes[id] = byRole[key]
                    } else {
                        kind = try row["parts"].text == "KAMI" ? .hair : .accessory
                        if let parent = row.get("sourceModule") {
                            guard let binding = try numbers[0]["\(owner)/\(parent.integer)"] else { continue }
                            bindings[id] = binding
                        }
                    }
                    candidates.append(AndroidNumber(id: id, pack: owner, original: source, kind: kind))
                }
            }
            let order = pool.order(occupied: module ? facts.modules : facts.customs)
            let result = try assign(pool, order: order, candidates: candidates, installed: installed, recycle: recycle)
            numbers.append(result.assigned)
        }
        return try packs.map { pack in
            guard try pack["enabled"].boolean, pack.get("reason") == nil else { return pack }
            let owner = try pack["id"].text
            var doc = pack
            for (index, field) in fields.enumerated() {
                guard let entries = pack.get(field) else { continue }
                let rows = try entries.items.map { row -> JSON in
                    guard try row["status"].text == "ok" else { return row }
                    let source = try row["source"].integer, id = "\(owner)/\(source)"
                    let title = try names.title(index + 1, source) ?? row["title"].text
                    var result = try row.merging(["title": .string(title)])
                    guard let number = numbers[index][id] else {
                        let pool: AndroidNumbers = index == 0 ? .module : .item
                        return try result.merging(["status": .string("deferred"), "reason": .string(pool.full)])
                    }
                    result = try result.merging(["id": .int(number)])
                    if index == 0 { return try result.merging(["cos": .int(codes[id]!)]) }
                    if let binding = bindings[id] { return try result.merging(["bind": .int(binding)]) }
                    return result
                }
                doc = try doc.merging([field: .array(rows)])
            }
            return doc
        }
    }
}
