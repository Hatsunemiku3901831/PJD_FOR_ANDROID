import Foundation

// 清单只记录原号。运行号、转换成品和登记都留给应用阶段。
func previewParts(_ files: DevicePackFiles, facts: DeviceFacts, resources: Bool,
                  assigned: Set<String> = [], atlasBytes: Int = SceneLimits.defaultAtlasBytes,
                  step: DeviceStep = { _, _, _, _ in }) throws -> JSON {
    var units = [CostumeUnit](), notes = [String](), paths = assigned
    let names = try CostumeNames(files, notes: &notes)
    if files.files["lang2/mod_str_array.toml"] != nil { paths.insert("lang2/mod_str_array.toml") }
    if files.costumes {
        var job = CostumeConversion(pack: files, facts: facts, others: [:], labelsByID: names)
        units = try job.checked(step: step)
        notes += job.notes
        paths.formUnion(job.files(for: units))
    } else if files.registrations[SkinIndex.path] != nil {
        let skin = try SkinIndex(files, meshes: [], notes: &notes)
        paths.formUnion(skin.assigned)
    }
    let other: JSON
    if resources {
        other = try convertResources(files, facts: facts, out: nil, taken: .array([]),
                                     costumes: files.costumes, assigned: paths, atlasBytes: atlasBytes, step: step).answer
    } else {
        other = ["resources": .array([]), "skipped": .array([]), "notes": .array([])]
    }
    notes += try other["notes"].strings
    let result = try costumeRows(units, numbered: false).merging(other).merging(["notes": .strings(notes)])
    return try names.available ? result.merging(["labels": names.doc]) : result
}

private func costumeRows(_ units: [CostumeUnit], numbered: Bool) -> JSON {
    ["costumes": .array(units.filter { $0.kind == 1 }.map { $0.line(numbered) }),
     "items": .array(units.filter { $0.kind == 2 }.map { $0.line(numbered) })]
}

// 库使用本次方案的登记和名称，独立转换命令的 ledger 入参不会落在库里。
func selectedCostumes(_ pack: DevicePackFiles, facts: DeviceFacts, out: URL, source: JSON, taken: JSON,
                      others: JSON, onFiles: (Set<String>) -> Void, step: DeviceStep) throws -> (JSON?, [String]) {
    let owners = try Dictionary(others.pairs.map { (Data($0.utf8), try $1.text) }, uniquingKeysWith: { a, _ in a })
    var job = CostumeConversion(pack: pack, facts: facts, others: owners)
    if pack.registrations[SkinIndex.path] != nil {
        for row in try source["songs"].items where try row["status"].text == "ok" {
            job.slots[try row["original"].integer] = try row["slot"].integer
        }
    }
    let units = try job.checked(step: step)
    onFiles(job.files(for: units))
    let selected = try ["costumes", "items"].map { kind in
        try Dictionary(uniqueKeysWithValues: source[kind].items.compactMap { row -> (Int, JSON)? in
            guard try row["status"].text == "ok" else { return nil }
            return try (row["source"].integer, row)
        })
    }
    var active = [CostumeUnit]()
    for var unit in units where unit.reason == nil {
        guard let row = selected[unit.kind - 1][unit.source] else { continue }
        unit.id = try row["id"].integer
        unit.names = [try row["title"].text]
        if unit.kind == 1 { unit.cos = try row["cos"].integer }
        if let parent = row.get("bind") { unit.bind = try parent.integer }
        active.append(unit)
    }
    let part = try job.write(&active, out: out, glyphs: nil, taken: taken, step: step)
    let notices = active.flatMap { unit in unit.notes.map { "《\(unit.names[0])》\($0)" } }
    return (part, notices)
}

func convertCostumes(_ pack: DevicePackFiles, facts: DeviceFacts, glyphs: Glyphs, out: URL, ledger: JSON,
                     live: Set<String>, taken: JSON, others: JSON,
                     onFiles: (Set<String>) -> Void = { _ in }, step: DeviceStep = { _, _, _, _ in }) throws -> (answer: JSON, part: JSON?) {
    let owners = try Dictionary(others.pairs.map { (Data($0.utf8), try $1.text) }, uniquingKeysWith: { a, _ in a })
    let book = try CostumeLedger(ledger, live: live.union([pack.id]))
    var notes = [String]()
    let names = try CostumeNames(pack, notes: &notes)
    var job = CostumeConversion(pack: pack, facts: facts, others: owners, ledger: book, labelsByID: names)
    var units = try job.checked(step: step)
    onFiles(job.files(for: units))
    let part = try job.write(&units, out: out, glyphs: glyphs, taken: taken, step: step)
    return (try costumeRows(units, numbered: true).merging(["ledger": job.ledger!.doc]), part)
}

package func convertCostumes(base: URL, folder: URL, out: URL, ledger: JSON, live: [String],
                             taken: JSON, others: JSON) throws -> JSON {
    let (config, roots) = try sources(folder)
    let pack = try DevicePackFiles(folder, config: config, roots: roots)
    let facts = try DeviceFacts(base.appendingPathComponent("files"))
    let glyphs = try DeviceBase(base).inputs.chineseFont().tables[18]!
    let result = try convertCostumes(pack, facts: facts, glyphs: glyphs, out: out, ledger: ledger,
                                     live: Set(live), taken: taken, others: others, step: AndroidWork.step)
    try result.part?.save(out.appendingPathComponent("part.json").path)
    return result.answer
}

private struct CostumeLedger {
    var rows = [String: [String: Int]]()
    let live: Set<String>

    init(_ doc: JSON, live: Set<String>) throws {
        self.live = live
        for key in ["modules", "customs", "cos"] {
            let pairs = try doc.get(key)?.pairs ?? []
            rows[key] = try Dictionary(pairs.map { ($0, try $1.integer) }, uniquingKeysWith: { a, _ in a })
        }
    }

    mutating func take(_ part: String, _ key: String, _ free: [Int], _ reason: String) throws -> Int {
        if let id = rows[part]![key] { return id }
        let role = part == "cos" ? key.split(separator: "/")[1] : nil
        let taken = rows[part]!.filter { role == nil || $0.key.split(separator: "/")[1] == role }
        let used = Set(taken.values)
        let id: Int
        if let next = free.first(where: { !used.contains($0) }) {
            id = next
        } else {
            let gone = taken.filter { !live.contains(String($0.key.prefix { $0 != "/" })) }
            guard let old = gone.min(by: { $0.value < $1.value }) else { throw ModKitError(reason) }
            rows[part]!.removeValue(forKey: old.key)
            id = old.value
        }
        rows[part]![key] = id
        return id
    }

    var doc: JSON {
        .object([("format", .string("pjdios-device-costume-ledger/1"))] + rows.map { key, entries in
            (key, .object(entries.map { ($0.key, .int($0.value)) }))
        })
    }
}

private struct CostumeUnit {
    let kind: Int, source: Int, row: SongFields, table: Int
    var names = [String](), notes = [String]()
    var reason: String?
    var id = 0, cos = 0, sourceCos = 0, bind = -1, sourceModule: Int?
    var role = "", numbers = [Int]()
    var items = [String: [Int: Int]](), groups = Set<Data>()

    func line(_ numbered: Bool) -> JSON {
        var fields: [(String, JSON)] = [("source", .int(source)), ("title", .string(names[0])),
                                        ("character", .string(row["chara"] ?? ""))]
        if kind == 2 { fields.append(("parts", .string(row["parts"] ?? ""))) }
        if let reason { return .object(fields + [("status", .string("rejected")), ("reason", .string(reason))]) }
        if kind == 1 {
            if numbered { fields.append(("cos", .int(cos))) }
            fields.append(("sourceCos", .int(sourceCos)))
        }
        if let sourceModule { fields.append(("sourceModule", .int(sourceModule))) }
        fields.append(("status", .string("ok")))
        if numbered { fields.append(("id", .int(id))) }
        fields.append(("notes", .strings(notes)))
        return .object(fields)
    }
}

private func field(_ row: SongFields, _ key: String, default missing: String? = nil) throws -> String {
    guard let value = row[key] ?? missing else { throw ModKitError("缺少字段 \(key)") }
    return value
}

private func number(_ row: SongFields, _ key: String, default missing: String? = nil) throws -> Int {
    let value = try field(row, key, default: missing)
    let digits = key == "cos" && value.hasPrefix("COS_") ? value.dropFirst(4) : value[...]
    guard let n = Int(digits) else { throw ModKitError("\(key) 不是数字：\(value)") }
    return n
}

private func ordered(_ table: SongFields, _ group: String) -> [SongFields] {
    propertyGroup(table, group).sorted { $0.key < $1.key }.map(\.value)
}

func costumeRole(_ chara: String) throws -> String {
    guard let role = deviceRoles.first(where: { $0.chara.utf8.elementsEqual(chara.utf8) }) else {
        throw ModKitError("日版没有角色 \(chara)")
    }
    return role.table
}

private let defaultFace = #/^F_DIVA_[A-Z]{3}000_/#

// R06 的同键候选按根次序验证。只有第一份有效记录参与后续引用和写出。
private func firstValid<T>(_ candidates: [T], _ validate: (T) throws -> Void) throws -> T {
    var first: Error?
    for candidate in candidates {
        do {
            try validate(candidate)
            return candidate
        } catch {
            try AndroidWork.propagate(error)
            if first == nil { first = error }
        }
    }
    throw first!
}

private struct CostumeConversion {
    let pack: DevicePackFiles, facts: DeviceFacts, others: [Data: String]
    var ledger: CostumeLedger?, labelsByID: CostumeNames?
    var skin: SkinIndex?, slots = [Int: Int]()
    var notes = [String](), tables = Set<String>()
    var cos = [String: [Int: [SongFields]]](), items = [String: [Int: [SongFields]]]()
    var models = [Data: [(set: ObjectSet, meshes: [ObjectMesh])]]()
    var sets = [Data: ObjectSet](), order = [Data](), meshes = [Data: [ObjectMesh]](), labels = [TextureRow]()
    var categories = [Data: SongFields](), osage = [SongFields]()
    var heads = [Data: (ids: [Int], outlines: [TextureOutline])](), failures = [Data: String]()

    mutating func read() throws -> [CostumeUnit] {
        var tableIndex = 0
        func table(_ path: String, _ parse: (Data) throws -> Void) throws {
            var problem: Error?, parsed = false
            for (i, file) in (pack.registrations[path] ?? []).enumerated() {
                tableIndex = i
                let data = try Data(contentsOf: file, options: .alwaysMapped)
                do {
                    try autoreleasepool { try parse(data) }
                    tables.insert(path)
                    parsed = true
                } catch {
                    try AndroidWork.propagate(error)
                    notes.append("\(path) 第 \(i + 1) 份：\(importReason(error))")
                    if problem == nil { problem = error }
                }
            }
            if !parsed, ledger != nil, let problem { throw ModKitError("\(path)：\(importReason(problem))") }
        }
        func keyed(_ path: String, _ fields: SongFields, _ group: String, _ key: String) -> [Int: [SongFields]] {
            var records = [Int: [SongFields]]()
            for row in ordered(fields, group) where row[key] != nil {
                do { records[try number(row, key), default: []].append(row) }
                catch { notes.append("\(path) 第 \(tableIndex + 1) 份：\(importReason(error))") }
            }
            return records
        }

        var units = [CostumeUnit]()
        for (kind, file, group) in [(1, "module", "module"), (2, "customize_item", "cstm_item")] {
            let path = "mod_gm_\(file)_tbl.farc"
            try table(path) { data in
                let archive = try DeviceArchive(data)
                let member = "gm_\(file)_id.bin".utf8
                guard let index = archive.names.lastIndex(where: { $0.utf8.elementsEqual(member) }) else { return }
                let fields = try looseProperties(archive.data(index))
                for (id, rows) in keyed(path, fields, group, "id") {
                    units += rows.map { CostumeUnit(kind: kind, source: id, row: $0, table: tableIndex) }
                }
            }
        }
        let roles = "mod_chritm_prop.farc"
        try table(roles) { data in
            let archive = try DeviceArchive(data)
            for (i, name) in archive.names.enumerated() {
                let role = name.hasSuffix("_tbl.txt") ? String(name.dropLast(8)) : name
                let fields = try looseProperties(archive.data(i))
                cos[role, default: [:]].merge(keyed(roles, fields, "cos", "id"), uniquingKeysWith: +)
                items[role, default: [:]].merge(keyed(roles, fields, "item", "no"), uniquingKeysWith: +)
            }
        }
        try table("objset/mod_obj_db.bin") { data in
            let db = try ObjectDB(data)
            let byID = Dictionary(grouping: db.meshes, by: \.set)
            for set in db.sets {
                let key = Data(set.name.uppercased().utf8)
                if models[key] == nil { order.append(key) }
                models[key, default: []].append((set, byID[set.id] ?? []))
            }
        }
        var textureNames = Set<Data>(), physicsNames = Set<Data>()
        try table("objset/mod_tex_db.bin") { data in
            for row in try textureRows(data) where textureNames.insert(Data(row.name.uppercased().utf8)).inserted {
                labels.append(row)
            }
        }
        try table("skin_param/mod_osage_setting.txt") { data in
            let fields = try looseProperties(data)
            for row in ordered(fields, "cat") {
                let key = Data(try field(row, "name").utf8)
                if categories[key] == nil { categories[key] = row }
            }
            for row in ordered(fields, "obj") {
                let key = Data(try field(row, "name").lowercased().utf8)
                _ = try field(row, "cat")
                if physicsNames.insert(key).inserted { osage.append(row) }
            }
        }
        for i in units.indices {
            let unit = units[i]
            let name = labelsByID?.title(unit.kind, unit.source)
            let registered = unit.row["name"].flatMap { CostumeNames.name(.string($0)) }
            units[i].names = [name ?? registered ?? "\(pack.title) \(unit.source)"]
        }
        return units
    }

    // 只标记登记表和通过检查的衣装实际引用的文件，包中其他资源仍按各自规则判断。
    func files(for units: [CostumeUnit]) -> Set<String> {
        var result = tables
        let used = Set(units.filter { $0.reason == nil }.flatMap(\.groups))
        for key in used {
            let set = sets[key]!
            result.insert("objset/" + set.archive.lowercased())
            let prefix = "material_adjust_param/" + set.name.lowercased() + "/"
            result.formUnion(pack.keys.filter { $0.hasPrefix(prefix) })
            for mesh in meshes[key] ?? [] {
                result.insert("skin_param/ext_skp_\(mesh.name.lowercased()).txt")
            }
        }
        return result
    }

    mutating func checked(step: DeviceStep) throws -> [CostumeUnit] {
        // 先验衣装，配饰才知道所属衣装能否使用。稳定排序保留同号候选的根次序。
        let candidates = try read().sorted { ($0.kind, $0.source) < ($1.kind, $1.source) }
        var units = [CostumeUnit](), passed = [Int: (ok: Bool, id: Int)]()
        var winner: Int?
        for (i, var unit) in candidates.enumerated() {
            if let w = winner, units[w].kind != unit.kind || units[w].source != unit.source { winner = nil }
            if let w = winner, units[w].reason == nil {
                if units[w].table == unit.table {
                    unit.reason = "\(unit.kind == 1 ? "衣装" : "配饰")号 \(unit.source) 重复"
                    units.append(unit)
                }
            } else {
                do {
                    if unit.kind == 1 { try module(&unit) }
                    else { try custom(&unit, passed) }
                } catch { unit.reason = importReason(error) }
                if unit.kind == 1 { passed[unit.source] = (unit.reason == nil, unit.id) }
                if let w = winner {
                    if unit.reason == nil { units[w] = unit }
                } else {
                    winner = units.count
                    units.append(unit)
                }
            }
            try step("检查", i + 1, candidates.count, 0)
        }
        if pack.registrations[SkinIndex.path] != nil {
            let mine = Set(meshes.values.flatMap { $0.map { $0.name.uppercased() } })
            let index = try SkinIndex(pack, meshes: mine, notes: &notes)
            tables.formUnion(index.assigned)
            skin = index
        }
        return units
    }

    mutating func module(_ unit: inout CostumeUnit) throws {
        let chara = try field(unit.row, "chara"), role = try costumeRole(chara)
        unit.role = role
        unit.sourceCos = try number(unit.row, "cos")
        let code = unit.sourceCos - 1
        guard let rows = cos[role]?[code] else {
            throw ModKitError("缺少衣装数据 COS_\(unit.sourceCos)")
        }
        let selected = try firstValid(rows) { data in
            var trial = unit
            for k in stride(from: 0, to: try number(data, "item.length"), by: 1) {
                let n = try number(data, "item.\(k)")
                try item(&trial, role, n)
                trial.numbers.append(n)
            }
            unit = trial
        }
        if rows.count > 1 { cos[role]?[code] = [selected] }
        guard var trial = ledger else { return }
        let modules = (1...1023).filter { !facts.modules.contains($0) }
        let codes = (1...499).filter { !facts.cos[role]!.contains($0 - 1) }
        unit.id = try trial.take("modules", "\(pack.id)/\(unit.source)", modules, "衣装号已用完")
        unit.cos = try trial.take("cos", "\(pack.id)/\(chara)/\(unit.sourceCos)", codes,
                                  "\(chara) 的衣装数据号已用完")
        ledger = trial
    }

    mutating func custom(_ unit: inout CostumeUnit, _ passed: [Int: (ok: Bool, id: Int)]) throws {
        let parts = try field(unit.row, "parts")
        let allowed = ["KAMI", "ZUJO", "FACE", "NECK", "BACK"]
        try require(allowed.contains { $0.utf8.elementsEqual(parts.utf8) }, "部位 \(parts) 不认识")
        let chara = try field(unit.row, "chara"), role = try costumeRole(chara == "ALL" ? "HAKU" : chara)
        unit.role = role
        let bind = try number(unit.row, "bind_module", default: "-1")
        if let target = passed[bind] {
            try require(target.ok, "所属的衣装没有通过")
            unit.bind = target.id
            unit.sourceModule = bind
        } else if facts.modules.contains(bind) { unit.bind = bind }
        let n = try number(unit.row, "obj_id")
        unit.numbers = [n]
        if chara == "ALL" {
            let own = items.values.contains { $0[n] != nil }
            for (character, table) in deviceRoles {
                if own && items[table]?[n] == nil { throw ModKitError("缺少物品 \(n)（\(character)）") }
                try item(&unit, table, n)
            }
        } else { try item(&unit, role, n) }
        guard ledger != nil else { return }
        let free = (0...1535).filter { !facts.customs.contains($0) }
        unit.id = try ledger!.take("customs", "\(pack.id)/\(unit.source)", free, "配饰号已用完")
    }

    mutating func item(_ unit: inout CostumeUnit, _ role: String, _ n: Int) throws {
        guard let rows = items[role]?[n] else {
            try require(facts.items[role]!.contains(n), "缺少物品 \(n)")
            return
        }
        if unit.items[role]?[n] != nil { return }
        if rows.count == 1 { return try applyItem(rows[0], to: &unit, role, n) }
        let selected = try firstValid(rows) { row in
            var trial = unit
            try applyItem(row, to: &trial, role, n)
            unit = trial
        }
        items[role]?[n] = [selected]
    }

    mutating func applyItem(_ row: SongFields, to unit: inout CostumeUnit, _ role: String, _ n: Int) throws {
        for k in stride(from: 0, to: try number(row, "objset.length", default: "0"), by: 1) {
            let name = try field(row, "objset.\(k)"), upper = name.uppercased(), key = Data(upper.utf8)
            if models[key] != nil {
                try head(key)
                unit.groups.insert(key)
            } else if facts.groups[upper] == nil { throw ModKitError("缺少模型 \(name)") }
        }
        let origin = try number(row, "org_itm", default: "0")
        unit.items[role, default: [:]][n] = origin
        if origin != 0 { try item(&unit, role, origin) }
    }

    mutating func head(_ key: Data) throws {
        if heads[key] != nil { return }
        if let reason = failures[key] { throw ModKitError(reason) }
        do {
            let chosen = try firstValid(models[key]!) { try readModel(key, $0.set) }
            sets[key] = chosen.set
            meshes[key] = chosen.meshes
        } catch {
            failures[key] = importReason(error)
            throw error
        }
    }

    mutating func readModel(_ key: Data, _ set: ObjectSet) throws {
        let path = "objset/" + set.archive.lowercased()
        guard pack.files[path] != nil else {
            if facts.groups[set.name.uppercased()] != nil || facts.paths[path] != nil {
                throw ModKitError("模型 \(set.name) 与日版同名")
            }
            if let owner = others[key] ?? others[Data(path.utf8)] {
                throw ModKitError("模型 \(set.name) 与《\(owner)》重名")
            }
            throw ModKitError("缺少文件 objset/\(set.archive)")
        }
        do {
            heads[key] = try autoreleasepool {
                let (obj, tex) = try members(set)
                let ids = try DeviceModel(obj).textures
                return try (ids, DeviceTextures(tex).outlines)
            }
        } catch { throw ModKitError("模型 \(set.name)：\(importReason(error))") }
    }

    func members(_ set: ObjectSet) throws -> (Data, Data) {
        let archive = try DeviceArchive(pack.read("objset/" + set.archive.lowercased()))
        return try (archive.member(set.object), archive.member(set.texture))
    }

    mutating func write(_ units: inout [CostumeUnit], out: URL, glyphs: Glyphs?, taken: JSON, step: DeviceStep) throws -> JSON? {
        var output = DeviceOutput(root: out, originals: pack.originals, files: [])
        let good = units.indices.filter { units[$0].reason == nil }
        if good.isEmpty { return nil }
        var used = [String: [Int: Int]](), groups = Set<Data>()
        for i in good {
            for (role, ids) in units[i].items { used[role, default: [:]].merge(ids) { a, _ in a } }
            groups.formUnion(units[i].groups)
        }
        let numbers = Set(used.values.flatMap(\.keys)).sorted(), keys = order.filter(groups.contains)
        let own = Set(labels.map(\.id))
        var seen = Set<Int>()
        let old = keys.flatMap { heads[$0]!.ids }.filter {
            (own.contains($0) || !facts.textures.contains($0)) && seen.insert($0).inserted
        }
        func range(_ key: String, _ count: Int) throws -> Range<Int> {
            let ranges = try taken[key].items.map { try $0.items.map { try $0.integer } }
            let first = firstFit(ranges, from: firstNumbers[key]!, count: count)
            return first..<(first + count)
        }
        let itemIDs = try range("items", numbers.count), setIDs = try range("sets", keys.count)
        let textureIDs = try range("textures", old.count)
        try require(setIDs.upperBound <= sceneFirst["sets"]!, "《\(pack.title)》的衣装模型组号与场景号段相撞")
        try require(textureIDs.upperBound <= sceneFirst["textures"]!, "《\(pack.title)》的衣装贴图号与场景号段相撞")
        let moved = Dictionary(zip(numbers, itemIDs), uniquingKeysWith: { a, _ in a })
        let ids = Dictionary(zip(old, textureIDs), uniquingKeysWith: { a, _ in a })
        var renamed = [Data: String]()
        for label in labels.reversed() {
            if let id = ids[label.id] { renamed[Data(label.name.uppercased().utf8)] = "PJD_\(id)" }
        }

        var previews = [JSON](), cuts = [Data: [Int]]()
        for i in good {
            if let entry = try autoreleasepool(invoking: { try preview(&units[i], output: &output) }) { previews.append(entry) }
        }
        for key in keys { cuts[key] = heads[key]!.outlines.map { _ in 0 } }
        func pick(_ unit: CostumeUnit) -> ([Data], [[TextureOutline]], [[Int]]) {
            let selected = keys.filter(unit.groups.contains)
            return (selected, selected.map { heads[$0]!.outlines }, selected.map { cuts[$0]! })
        }
        for i in good {
            let (selected, outlines, current) = pick(units[i])
            for (key, cut) in zip(selected, shrink(outlines, current)) { cuts[key] = cut }
        }
        for i in good {
            let (_, outlines, current) = pick(units[i])
            if let note = shrinkNote(outlines, current) { units[i].notes.append(note) }
        }

        var bytes = try output.files.reduce(0) { try $0 + $1.1["bytes"].integer }
        if keys.isEmpty { try step("衣装", units.count, units.count, bytes) }
        var setRows = [JSON](), meshRows = [JSON](), mine = Set<Data>()
        var archives = Set<Data>(), setNames = [String: String](), meshNames = [String: String]()
        let japanese = Set(facts.groups.values.flatMap { $0.meshes.map { $0.name.uppercased() } })
        for (i, key) in keys.enumerated() {
            let set = sets[key]!, id = setIDs.lowerBound + i
            // Each group needs its own output because its texture cuts can differ.
            let first = archives.insert(Data(set.archive.lowercased().utf8)).inserted
            let file = "objset/" + set.archive.lowercased(), name = set.name.uppercased()
            let collision = facts.groups[name] != nil || facts.paths[file] != nil ||
                others[key] != nil || others[Data(file.utf8)] != nil
            if collision { setNames[name] = "PJD_C\(id)" }
            let archive = collision ? "pjd_c\(id).farc" : first ? set.archive : "\(id)_\(set.archive)"
            for (index, mesh) in (meshes[key] ?? []).enumerated() {
                let oldName = mesh.name.uppercased()
                if japanese.contains(oldName) || others[Data(("mesh/" + oldName).utf8)] != nil {
                    if meshNames[oldName] == nil { meshNames[oldName] = "PJD_C\(id)_\(index)" }
                }
            }
            try autoreleasepool {
                let (obj, tex) = try members(set)
                let model = try DeviceModel(obj).renumbered(ids, names: meshNames)
                let textures = try DeviceTextures(tex).dropping(cuts[key]!)
                try output.put("objset/" + archive, [(set.object, [model]), (set.texture, textures.parts)])
            }
            bytes += try output.files.last!.1["bytes"].integer
            try step("衣装", (i + 1) * units.count / keys.count, units.count, bytes)
            setRows.append(.array([.int(id), .string(setNames[name] ?? set.name), .string(set.object),
                                   .string(set.texture), .string(archive)]))
            for mesh in meshes[key] ?? [] {
                let label = meshNames[mesh.name.uppercased()] ?? mesh.name
                meshRows.append(.array([.int(mesh.id), .int(id), .string(label)]))
                mine.insert(Data(mesh.name.lowercased().utf8))
            }
        }
        let (physics, extra) = try physics(mine, setIDs.lowerBound, names: meshNames, output: &output)
        let parameters = try skin?.write(pack, meshes: mine, names: meshNames, slots: slots,
                                         start: setIDs.lowerBound, output: &output) ?? .array([])
        for key in keys {
            let name = sets[key]!.name
            let prefix = "material_adjust_param/" + name.lowercased() + "/"
            let destination = "material_adjust_param/" + (setNames[name.uppercased()] ?? name).lowercased() + "/"
            for path in pack.keys where path.utf8.starts(with: prefix.utf8) {
                let file = pack.files[path]!
                try output.copy(destination + file.path.dropFirst(prefix.count), from: file.url)
            }
        }

        func movedItem(_ role: String, _ n: Int) -> String {
            String(items[role]?[n] == nil ? n : moved[n]!)
        }
        var modules = [JSON](), customs = [JSON](), names = [JSON](), codes = [String: [Int: JSON]]()
        for i in good {
            let unit = units[i], role = unit.role
            var row = unit.row
            row["id"] = String(unit.id)
            let title = glyphs.map { shownName(unit.names, glyphs: $0, fallback: "\(pack.title) \(unit.source)") }
                ?? unit.names[0]
            row["name"] = title
            if unit.kind == 1 {
                row["cos"] = String(format: "COS_%03d", unit.cos)
                modules.append(.fields(row))
                var data = cos[role]![unit.sourceCos - 1]![0]
                data["id"] = String(unit.cos - 1)
                for (k, n) in unit.numbers.enumerated() { data["item.\(k)"] = movedItem(role, n) }
                codes[role, default: [:]][unit.cos] = .fields(data)
            } else {
                row["bind_module"] = String(unit.bind)
                row["obj_id"] = movedItem(role, unit.numbers[0])
                customs.append(.fields(row))
            }
            names.append(.array([.int(unit.kind), .int(unit.id), .string(title)]))
        }
        let itemRows = used.map { role, values in
            let rows = values.sorted { $0.key < $1.key }.map { n, origin -> JSON in
                var row = items[role]![n]![0]
                row["no"] = movedItem(role, n)
                if origin != 0 { row["org_itm"] = movedItem(role, origin) }
                for (k, value) in row {
                    if k.hasPrefix("objset."), let name = setNames[value.uppercased()] { row[k] = name }
                    if k.hasPrefix("data.obj."), let name = meshNames[value.uppercased()] { row[k] = name }
                    guard k.hasPrefix("data.tex.") else { continue }
                    let upper = value.uppercased()
                    if k.hasSuffix(".chg") || k.hasSuffix(".org") && upper.prefixMatch(of: defaultFace) == nil {
                        row[k] = renamed[Data(upper.utf8)] ?? value
                    }
                }
                return .fields(row)
            }
            return (role, JSON.array(rows))
        }
        func span(_ range: Range<Int>) -> JSON { .array([.int(range.lowerBound), .int(range.upperBound)]) }
        return [
            "format": .string("pjdios-device-costumes/1"),
            "numbers": ["items": span(itemIDs), "sets": span(setIDs), "textures": span(textureIDs)],
            "files": .object(output.files), "modules": .array(modules), "customs": .array(customs),
            "cos": .object(codes.map { ($0, .array($1.sorted { $0.key < $1.key }.map(\.value))) }),
            "items": .object(itemRows), "sets": .array(setRows), "meshes": .array(meshRows),
            "textures": .array(textureIDs.map { .array([.int($0), .string("PJD_\($0)")]) }),
            "skin": parameters, "osage": .array(physics), "categories": .array(extra),
            "previews": .array(previews), "names": .array(names),
        ]
    }

    func physics(_ mine: Set<Data>, _ start: Int, names: SongFields, output: inout DeviceOutput) throws -> ([JSON], [JSON]) {
        for name in mine.sorted(by: { $0.lexicographicallyPrecedes($1) }) {
            let original = String(decoding: name, as: UTF8.self)
            let label = names[original.uppercased()]?.lowercased() ?? original
            if let file = pack.files["skin_param/ext_skp_\(original).txt"] {
                try output.copy("skin_param/ext_skp_\(label).txt", from: file.url)
            }
        }
        var rows = [JSON](), extra = [JSON](), seen = Set<Data>()
        for var row in osage where mine.contains(Data(row["name"]!.lowercased().utf8)) {
            let category = row["cat"]!, key = Data(category.utf8)
            if let label = names[row["name"]!.uppercased()] { row["name"] = label }
            if !facts.categories.contains(category) {
                guard var definition = categories[key] else { continue }
                row["cat"] = "\(category)_\(start)"
                if seen.insert(key).inserted {
                    definition["name"] = row["cat"]
                    extra.append(.fields(definition))
                }
            }
            rows.append(.fields(row))
        }
        return (rows, extra)
    }

    func preview(_ unit: inout CostumeUnit, output: inout DeviceOutput) throws -> JSON? {
        let pattern = unit.kind == 1 ? "spr_sel_md%03dcmn" : "spr_cmnitm_thmb%03d"
        let path = "2d/" + String(format: pattern, unit.source) + ".farc"
        guard pack.files[path] != nil else {
            unit.notes.append("没有预览图")
            return nil
        }
        let sprites: DeviceSprites
        do {
            let archive = try DeviceArchive(pack.read(path))
            try require(!archive.names.isEmpty, "归档不完整")
            sprites = try DeviceSprites(archive.data(0)).keepingTwoLevels()
        } catch {
            unit.notes.append("预览图不能用：\(importReason(error))")
            return nil
        }
        let name = String(format: pattern, unit.id)
        try output.put("2d/\(name).farc", [("\(name).bin", sprites.parts)])
        return ["file": .string(name), "sprites": .strings(sprites.names), "textures": .strings(sprites.textures)]
    }
}
