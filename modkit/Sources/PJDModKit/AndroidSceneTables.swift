import Foundation

extension DevicePackFiles {
    // R06。各根单独解析，局部下标不能跨表使用。一份损坏不能盖住其余可读的表。
    func sceneTables<Table>(_ path: String, _ parse: (Data) throws -> Table) throws -> [Table] {
        var tables = [Table](), problem: Error?
        for url in registrations[path] ?? [] {
            let data = try Data(contentsOf: url, options: .alwaysMapped)
            do { tables.append(try parse(data)) }
            catch {
                try AndroidWork.propagate(error)
                if problem == nil { problem = error }
            }
        }
        if tables.isEmpty, let problem { throw problem }
        return tables
    }
}

// 组号或组名冲突时保留先到的组。两者都一致时允许后表为同一组补登记。
struct SceneKeys {
    private var ids = [Int: String]()
    private var names = Set<String>()

    mutating func take(_ id: Int, _ name: String, group: Bool = false) -> Bool {
        if let first = ids[id] { return group && first == name }
        guard !name.isEmpty, names.insert(name).inserted else { return false }
        ids[id] = name
        return true
    }
}

// 整组的行和按名能选到的动作不同。重号的行仍占着实物中的位置。
func sceneMotions(_ pack: DevicePackFiles, bones: [String]? = nil) throws
    -> (rows: [String: [MotionRow]], selected: [String: (group: String, index: Int)]) {
    let tables = try pack.sceneTables("rob/mod_mot_db.farc") {
        try MotionDB(DeviceArchive($0).member("mot_db.bin"))
    }
    var groups = SceneKeys(), motions = SceneKeys(), rows = [String: [MotionRow]]()
    var selected = [String: (group: String, index: Int)]()
    for db in tables where bones == nil || db.bones.isEmpty || db.bones == bones {
        for group in db.groups where pack.files["rob/mot_\(group.name.lowercased()).farc"] != nil {
            guard groups.take(group.id, group.name, group: true) else { continue }
            let count = rows[group.name]?.count ?? 0
            for (index, row) in group.motions.enumerated().dropFirst(count) {
                rows[group.name, default: []].append(row)
                if motions.take(row.id, row.name) { selected[row.name] = (group.name, index) }
            }
        }
    }
    return (rows, selected)
}

// 预览和应用按同一批有实物的图集、动画判断，不用后一张表的下标查前一张表。
struct SceneGraphics {
    var sheets = [Int: (group: SpriteGroup, images: [SpriteRow])](), back = [String: Int]()
    var aet = [String: (group: AetGroup, scenes: [AetScene])]()

    init(_ pack: DevicePackFiles) throws {
        var groups = SceneKeys(), images = SceneKeys(), effects = SceneKeys(), scenes = SceneKeys()
        for db in try pack.sceneTables("2d/mod_spr_db.bin", spriteTable) {
            let rows = Dictionary(grouping: db.rows) { $0.info >> 16 & 0xfff }
            for group in db.groups where pack.files[sceneSheet(group.file)] != nil {
                guard groups.take(group.id, group.name, group: true) else { continue }
                if sheets[group.id] == nil { sheets[group.id] = (group, []) }
                for row in rows[group.index, default: []] where images.take(row.id, row.name) {
                    sheets[group.id]!.images.append(row)
                }
                if group.name.hasPrefix("SPR_EDIT_") { back[group.name] = group.id }
            }
        }
        for db in try pack.sceneTables("2d/mod_aet_db.bin", AetDB.init) {
            let rows = Dictionary(grouping: db.scenes) { $0.info >> 16 }
            for group in db.groups where pack.files["2d/" + group.file.lowercased()] != nil && sheets[group.sprites] != nil {
                guard effects.take(group.id, group.name, group: true) else { continue }
                if aet[group.name] == nil { aet[group.name] = (group, []) }
                for row in rows[group.index, default: []] where scenes.take(row.id, row.name) {
                    aet[group.name]!.scenes.append(row)
                }
            }
        }
    }
}
