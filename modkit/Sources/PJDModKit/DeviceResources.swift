import Foundation

private let costumePreview = #/2d/spr_(?:sel_md\d+cmn|cmnitm_thmb\d+)\.farc/#
private let managed = [
    "pv_db.txt", "pv_field.txt", "gm_module_tbl.farc", "gm_customize_item_tbl.farc", "gm_pv_list_tbl.farc",
    "chritm_prop.farc", "str_array.bin", "obj_db.bin", "tex_db.bin", "spr_db.bin", "aet_db.bin", "mot_db.farc",
    "opd_db.txt", "fontmap.farc", "osage_setting.txt", "module_info.txt", "customize_item_info.txt",
    "auth_3d_db.bin", "stage_data.bin", "hand_item_data.txt", "sp_skp_db.txt", "fontmap.bin",
    "gm_plate_tbl.farc", "gm_collection_card_tbl.farc", "rob_sleeve_data.txt", "pv_weight_db.txt",
]
private let unsupported = ModKitError("暂时不支持替换这类文件")

private enum Replacement {
    case atlas, model, archive, music, parameter

    init?(_ key: String) {
        let path = key as NSString
        switch (path.deletingLastPathComponent, path.pathExtension) {
        case ("2d", "farc") where path.lastPathComponent.hasPrefix("spr_"): self = .atlas
        case ("objset", "farc"): self = .model
        case ("sound", "farc"), ("auth_3d", "farc"): self = .archive
        case ("sound/bgm", "ogg"): self = .music
        case ("light_param", "txt"), ("stage_param", "txt"), ("ibl", "ibl"), ("add_param", "adp"):
            self = .parameter
        case (_, "txt") where key.hasPrefix("pv_param/"): self = .parameter
        default: return nil
        }
    }
}

private enum Resource {
    case copy
    case archive([(String, [Data])], compressed: Bool)
    case model(DeviceModelGroup, old: [Int], cuts: [Int], note: String?)
}

package func convertResources(base: URL, folder: URL, out: URL, taken: JSON, costumes: Bool) throws -> JSON {
    let (config, roots) = try sources(folder)
    let pack = try DevicePackFiles(folder, config: config, roots: roots)
    let facts = try DeviceFacts(base.appendingPathComponent("files"))
    let (answer, part) = try convertResources(pack, facts: facts, out: out, taken: taken, costumes: costumes,
                                             step: AndroidWork.step)
    try part?.save(out.appendingPathComponent("part.json").path)
    return answer
}

func convertResources(_ pack: DevicePackFiles, facts: DeviceFacts, out: URL?, taken: JSON, costumes: Bool,
                      assigned: Set<String>? = nil, atlasBytes: Int = SceneLimits.defaultAtlasBytes,
                      step: DeviceStep = { _, _, _, _ in }) throws -> (answer: JSON, part: JSON?) {
    let groups = Dictionary(facts.groups.values.map { ($0.archive.lowercased(), $0) }, uniquingKeysWith: { _, b in b })
    var output = out.map { DeviceOutput(root: $0, originals: pack.originals) }, rows = [JSON](), skipped = [(reason: String, paths: [String])]()
    var models = [(key: String, group: DeviceModelGroup, cuts: [Int])](), old = [Int]()
    var done = 0, bytes = 0, chinese = false
    var provided = [String](), hasAtlas = false
    func progress(_ record: JSON?) throws {
        if let record { bytes += try record["bytes"].integer }
        done += 1
        try step("资源", done, pack.keys.count, bytes)
    }
    func skip(_ reason: String, _ path: String) {
        if let i = skipped.firstIndex(where: { $0.reason.utf8.elementsEqual(reason.utf8) }) {
            skipped[i].paths.append(path)
        } else {
            skipped.append((reason, [path]))
        }
    }

    for key in pack.keys {
        let queued = models.count, written = output?.files.count ?? 0
        try autoreleasepool {
            let claimed = assigned?.contains(key) == true
            // 歌曲封面和小图按曲号合成。衣装模型等即使已分派，也要供 A08 查找补丁对象。
            if claimed && key.hasPrefix("2d/spr_sel_pv") { return }
            let kind = Replacement(key)
            if assigned != nil && kind != nil && facts.paths[key] == nil { provided.append(key) }
            if claimed { return }
            if costumes && key.wholeMatch(of: costumePreview) != nil { return }
            let file = pack.files[key]!
            let table = managed.contains(where: key.hasSuffix) || key.hasPrefix("2d/spr_fnt_") || key.hasPrefix("2d/spr_sel_pvtmb")
            if assigned != nil || facts.paths[key] != nil {
                if table {
                    skip(assigned == nil ? "由歌曲和衣装合并生成，不能替换" : "由应用统一生成，不能替换", file.path)
                    return
                }
                if key.hasPrefix("script/") || key.hasPrefix("sound/song/") {
                    let message = key.hasPrefix("script/") ? "谱面改动不收" : "原曲音频不收"
                    skip(assigned == nil ? message : "不改原版歌曲", file.path)
                    return
                }
            }
            guard let path = facts.paths[key] else {
                // 独立转换入口不提供衣装清单，不能把模型素材都报成未知文件。
                if !costumes || assigned != nil {
                    let why = assigned != nil && kind != nil ? missingOfficial : "日版没有这些文件"
                    skip(pack.bareSceneFile(key) ? "缺登记表，暂时用不了" : why, file.path)
                }
                return
            }
            let resource: Resource
            do {
                guard let kind else { throw unsupported }
                if kind == .atlas { hasAtlas = true }
                resource = try check(kind, key: key, pack: pack, facts: facts, groups: groups,
                                     writing: out != nil, atlasBytes: atlasBytes)
            }
            catch {
                skip(importReason(error), file.path)
                return
            }
            var notes = [String]()
            switch resource {
            case .copy:
                try output?.copy(path, from: file.url)
            case let .archive(members, compressed):
                try output?.put(path, members, compressed: compressed)
            case let .model(group, textures, cuts, note):
                if out != nil {
                    models.append((key, group, cuts))
                    old += textures
                }
                if let note { notes.append(note) }
            }
            rows.append(["path": .string(path), "notes": .strings(notes)])
            if facts.chinese.contains(key) { chinese = true }
        }
        if models.count == queued {
            try progress((output?.files.count ?? 0) > written ? output?.files.last?.1 : nil)
        }
    }

    var answer: JSON = [
        "resources": .array(rows), "notes": .strings(chinese ? ["界面里的中文图片会换成包里的图片"] : []),
        "skipped": .array(skipped.map { ["reason": .string($0.reason), "paths": .strings($0.paths)] }),
    ]
    if !provided.isEmpty { answer = try answer.merging(["provided": .strings(provided)]) }
    if hasAtlas { answer = try answer.merging(["atlasBytes": .int(atlasBytes)]) }
    guard var output else { return (answer, nil) }
    var seen = Set<Int>()
    let unique = old.filter { seen.insert($0).inserted }
    let ranges = try taken.items.map { try $0.items.map { try $0.integer } }
    let first = firstFit(ranges, from: firstNumbers["textures"]!, count: unique.count)
    try require(first + unique.count <= sceneFirst["textures"]!, "替换模型的贴图号与场景号段相撞")
    let ids = Dictionary(zip(unique, first...), uniquingKeysWith: { a, _ in a })
    for (key, group, cuts) in models {
        try autoreleasepool {
            try output.writeModel(pack.read(key), to: facts.paths[key]!, group: group, ids: ids, cuts: cuts)
        }
        try progress(output.files.last?.1)
    }
    let part: JSON = ["format": .string("pjdios-device-resources/1"), "files": .object(output.files),
                      "numbers": ["textures": .array([.int(first), .int(first + ids.count)])]]
    return (answer, rows.isEmpty ? nil : part)
}

private func check(_ kind: Replacement, key: String, pack: DevicePackFiles, facts: DeviceFacts,
                   groups: [String: DeviceModelGroup], writing: Bool, atlasBytes: Int) throws -> Resource {
    let path = key as NSString
    let raw = try pack.read(key)
    switch kind {
    case .atlas:
        let member = String(path.lastPathComponent.dropLast(5)) + ".bin"
        guard let want = facts.sprites[member] else { throw unsupported }
        return try atlas(raw, member: member, want: want, writing: writing, limit: atlasBytes)
    case .model:
        guard let group = groups[path.lastPathComponent] else { throw unsupported }
        return try model(raw, group: group, textures: facts.textures)
    case .archive:
        let archive = try DeviceArchive(raw)
        let missing = missingNames(facts.archives[key]!, archive.names)
        let label = path.deletingLastPathComponent == "sound" ? "音效" : "成员"
        try require(missing.isEmpty, "缺少\(label)：\(listed(missing))")
        if archive.kind == "FArc" { return .copy }
        // 预览也要查出损坏的压缩成员。逐个验证，只在正式写出时保留解开的数据。
        var members = [(String, [Data])]()
        for (i, name) in archive.names.enumerated() {
            let data = try archive.data(i)
            if writing { members.append((name, [data])) }
        }
        return .archive(members, compressed: false)
    case .music:
        try require((try? audioDuration(raw)) != nil, "不是 Ogg Vorbis")
    case .parameter: break
    }
    return .copy
}

private func missingNames(_ want: [String], _ names: [String]) -> [String] {
    let have = Set(names.map { Data($0.utf8) })
    return want.filter { !have.contains(Data($0.utf8)) }
}

private func listed(_ names: [String]) -> String {
    names.prefix(4).joined(separator: "、")
}

private func atlas(_ raw: Data, member: String, want: [String], writing: Bool, limit: Int) throws -> Resource {
    let archive = try DeviceArchive(raw)
    let expanded = archive.names.indices.reduce(0) { sum, i in
        let entry = archive.stored(i)
        return sum + (entry.size > 0 ? entry.size : entry.packed.count)
    }
    try require(expanded <= limit, "图集太大，已保留原图")
    let body = try archive.member(member)
    let sprites = try DeviceSprites(body)
    let missing = missingNames(want, sprites.names)
    try require(missing.isEmpty, "缺 \(missing.count) 张图：\(listed(missing))")
    let same = sprites.names.elementsEqual(want) { $0.utf8.elementsEqual($1.utf8) }
        && archive.names.contains { $0.utf8.elementsEqual(member.utf8) }
    if same { return .copy }
    let parts = try sprites.arranged(want).parts
    try require(parts.reduce(0) { $0 + $1.count } <= limit, "图集太大，已保留原图")
    if !writing { return .copy }
    return .archive([(member, parts)], compressed: true)
}

private func model(_ raw: Data, group: DeviceModelGroup, textures: Set<Int>) throws -> Resource {
    let archive = try DeviceArchive(raw)
    let object = try archive.member(group.object), texture = try archive.member(group.texture)
    let model = try DeviceModel(object)
    let have = Dictionary(grouping: model.meshes, by: \.id).mapValues { rows in
        Set(rows.map { Data($0.name.uppercased().utf8) })
    }
    let missing = group.meshes.filter { have[$0.id]?.contains(Data($0.name.utf8)) != true }.map(\.name)
    try require(missing.isEmpty, "网格对不上：\(listed(missing))")
    let outlines = try DeviceTextures(texture).outlines
    let cuts = shrink([outlines], [Array(repeating: 0, count: outlines.count)])
    let old = model.textures.filter { !textures.contains($0) }
    return .model(group, old: old, cuts: cuts[0], note: shrinkNote([outlines], cuts))
}

private extension DeviceOutput {
    mutating func writeModel(_ raw: Data, to path: String, group: DeviceModelGroup, ids: [Int: Int],
                             cuts: [Int]) throws {
        let archive = try DeviceArchive(raw)
        let model = try DeviceModel(archive.member(group.object)).renumbered(ids)
        let textures = try DeviceTextures(archive.member(group.texture)).dropping(cuts)
        try put(path, [(group.object, [model]), (group.texture, textures.parts)])
    }
}
