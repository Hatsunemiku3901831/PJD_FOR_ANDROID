import Foundation

// P07、R06。分清已经交给歌曲和场景的文件与独立资源。只读原件，不生成成品。
func assignedFiles(_ input: AndroidInput, songs: [JSON], facts: @autoclosure () throws -> SceneFacts)
    throws -> (scene: Bool, shared: Bool, paths: Set<String>) {
    let pack = input.files
    var paths = try publicFiles(pack) { try facts() }
    let shared = !paths.isEmpty
    var scene = shared || pack.files["auth_3d/mod_auth_3d_db.bin"] != nil ||
        pack.files["objset/mod_obj_db.bin"] != nil
    // 只排除登记过的动作组。坏场景由转换器单独报告，不因此拒绝歌曲。
    if paths.contains("rob/mod_mot_db.farc"), let groups = try? sceneMotions(pack) {
        for name in groups.rows.keys {
            let stem = name.lowercased()
            paths.insert("rob/mot_\(stem).farc")
            paths.insert("rob/mothead_\(stem).bin")
        }
    }
    if input.core != nil {
        paths.formUnion(["mod_pv_db.txt", "mod_pv_field.txt", "pv_field.txt", "fontmap.farc"])
        paths.formUnion(pack.keys.filter {
            $0.hasPrefix("script/") || $0.hasPrefix("sound/song/") || $0.hasPrefix("lang2/") || $0.hasPrefix("2d/spr_fnt_")
        })
    }
    if !input.tracks.isEmpty { paths.insert("mod_pv_db.txt") }
    let rows = try Dictionary(songs.compactMap { row -> (String, JSON)? in
        guard row.get("charts") != nil else { return nil }
        return try (row["id"].text, row)
    }, uniquingKeysWith: { a, _ in a })
    for track in input.tracks {
        guard let row = rows[track.pid] else { continue }
        paths.insert("mod_pv_field.txt")
        paths.insert("pv_field.txt")
        if SceneSong.hasFields(track.song) || SceneSong.hasFields(input.sceneFields[track.pv, default: [:]]) {
            scene = true
        }
        paths.insert(String(format: "2d/spr_sel_pv%03d.farc", track.pv))
        for (_, chart) in try row["charts"].pairs { paths.insert(try chart["path"].text) }
        for (key, name) in track.song where key == "song_file_name" ||
            (key.hasPrefix("another_song.") && key.hasSuffix(".song_file_name")) {
            paths.insert(name.dropFirst(4).lowercased())
        }
        if let movie = try movieCandidates(track).first(where: { pack.movieRecords[$0]?.get("movie") != nil }) {
            paths.insert(movie)
        }
    }
    if !rows.isEmpty {
        paths.formUnion(pack.keys.filter { $0.hasPrefix("2d/spr_sel_pvtmb") && $0.hasSuffix(".farc") })
    }
    return (scene, shared, paths)
}

private func publicFiles(_ pack: DevicePackFiles, facts: () throws -> SceneFacts) throws -> Set<String> {
    var paths = Set(["mod_stage_data.bin", "rob/mod_mot_db.farc"].filter { pack.files[$0] != nil })
    if try !handItems(pack).isEmpty { paths.insert("mod_hand_item_data.txt") }
    let graphics = try SceneGraphics(pack)
    if graphics.aet.keys.contains(where: { $0.prefixMatch(of: #/AET_GAM_EFF\d/#) != nil }) {
        paths.insert("2d/mod_aet_db.bin")
    }
    if !graphics.back.isEmpty { paths.insert("2d/mod_spr_db.bin") }
    guard !pack.keys.isEmpty && pack.keys.allSatisfy({
        $0.wholeMatch(of: #/2d/(aet|spr)_gam_eff\d{3}\.(bin|farc)/#) != nil
    }) else { return paths }
    // 裸特效必须找到对应的空槽和配对图集。只在导入碰到这种包时才读取场景清单。
    return try Set(SceneSource.bare(pack, facts: facts()).values.joined())
}

private func handItems(_ pack: DevicePackFiles) throws -> [String: SongFields] {
    var items = [String: SongFields]()
    for file in pack.registrations["mod_hand_item_data.txt"] ?? [] {
        let rows = try propertyGroup(looseProperties(Data(contentsOf: file)), "data")
        for (i, row) in rows.sorted(by: { $0.key < $1.key }) {
            guard let name = row["item_str"] else {
                throw ModKitError("mod_hand_item_data.txt: data.\(i).item_str")
            }
            if items[name] == nil { items[name] = row }
        }
    }
    return items
}

func previewScenes(_ pack: DevicePackFiles, songs: [SceneSong], facts: SceneFacts, taken: [JSON]) throws -> JSON {
    try convertScenes(pack, songs: songs, facts: facts, taken: taken, out: nil, step: { _, _, _, _ in }).part
}

func convertScenes(_ pack: DevicePackFiles, songs: [SceneSong], facts: SceneFacts, taken: [JSON], out: URL?,
                   step: DeviceStep) throws -> (part: JSON, rows: JSON, counts: [(SceneKind, Int)]) {
    let request = SceneRequest(pack, songs: songs, out: out)
    if !songs.isEmpty && request.songs.isEmpty { return try SceneManifest().save(out) }
    return try convertScenes([request], facts: facts, taken: taken, step: step)[pack.id]!
}

// G01–G04。先按当前启用次序确定来源，再给实际用到的组分号，最后写出各歌对它们的引用。
func convertScenes(_ requests: [SceneRequest], facts: @autoclosure () throws -> SceneFacts,
                   taken: [JSON] = [], reuse: SceneReuse? = nil, upperBound: Bool = false,
                   step: DeviceStep) throws -> [String: SceneResult] {
    let previous = SceneStudy.latest
    var next = [SceneStudy.Key: SceneStudy]()
    guard !requests.isEmpty else { SceneStudy.latest = [:]; return [:] }
    let base = try facts()
    var jobs = [SceneConversion](), results = [String: SceneResult]()
    for request in requests {
        do {
            let key = SceneStudy.Key(request, reuse)
            let job = try SceneConversion(request, facts: base, reuse: reuse, prior: key.flatMap { previous[$0] })
            job.output.upperBound = upperBound
            jobs.append(job)
        } catch {
            try AndroidWork.propagate(error)
            var result = SceneManifest()
            result.reject(request.songs, error)
            results[request.files.id] = try result.save(request.out)
        }
    }
    for job in jobs { try job.prepare(jobs) }
    // 供给按方案次序。先保留仍有引用的旧号和名称，再按包身份为新增项取空位。
    let pool = try SceneNumberPool(taken)
    var names = SceneNames(base)
    let ordered = jobs.sorted { byteOrder($0.pack.id, $1.pack.id) }
    for job in ordered where job.history.hasPrevious {
        let order = try job.allocate(job.keys, pool: pool, keeping: true)
        job.history.keepNames(job.symbols(order), names: &names)
    }
    for job in ordered {
        do {
            let order = try job.allocate(job.keys, pool: pool, keeping: false)
            job.aliases = try job.history.reserve(job.symbols(order), names: &names)
            try job.convert(order, step: step)
        } catch {
            try AndroidWork.propagate(error)
            try job.refuse(error)
        }
    }
    for job in jobs {
        results[job.pack.id] = try job.finish(jobs)
        if job.motionChecksComplete, job.failure == nil, let key = SceneStudy.Key(job.request, reuse) {
            next[key] = job.study
        }
    }
    SceneStudy.latest = next
    return results
}

struct SceneSong {
    let id: String, original: Int, slot: Int
    let rows: SongFields, dropped: SongFields
    let field: SongFields
    let movie: Bool, movieOnly: Bool
    let charts: [(source: String, name: String)]
    let lyricEdits: [String: [Int: Int]]
    let hasScene: Bool
    var missingMovie = false

    var isScene: Bool {
        hasScene && !(movie && movieOnly) && (Self.hasFields(dropped) || Self.hasFields(field))
    }

    static func hasFields(_ rows: SongFields) -> Bool {
        rows.contains { raw, value in
            let key = sceneKey(raw)
            return key.wholeMatch(of: sceneStageOrBack) != nil ||
                (key.wholeMatch(of: sceneMotion) != nil && !poses.contains(value))
        }
    }

    func notes(_ pack: DevicePackFiles) -> [String] {
        let keys = Set(dropped.keys).union(field.keys), old = String(format: "%03d", original)
        var notes = [String]()
        if keys.contains(where: isParticle) { notes.append("没有放粒子") }
        if keys.contains("pv_expression.file_name") { notes.append("没有放表情") }
        if keys.contains(where: { $0.hasPrefix("effect_se_") }) { notes.append("没有放歌内音效") }
        if pack.keys.contains(where: { $0.hasPrefix("material_adjust_param/pv\(old)/") }) {
            notes.append("没有放材质微调")
        }
        if pack.files["light_param/light_pv\(old).farc"] != nil { notes.append("没有放整曲灯光") }
        return notes
    }
}

// 各包数万条场景键共用同一批表达式。
private let sceneStageOrBack = #/field\.\d+\.((ex_)?stage|spr_set_back)/#
private let sceneMotion = #/motion(\dP)?\.\d+/#
private let sceneLevel = #/difficulty\.(easy|normal|hard|extreme)\.\d+\./#
private let sceneParticle = #/field\.\d+\.(play_eff_list|stop_eff_list|effect_rs_list|effect_emision_rs_list)\..+/#
private let sceneSection = #/(field|chrcam|chreff|chrmot|osage_init|hand_a3d|hand_item|pv_item)\..+/#
private let sceneParams = #/(stage_param|disp2d|edit_effect|edit_effect_low_field|motion(\dP)?)\..+/#
private let sceneOther = #/frame_texture\w*|performer\.\d+\.(size|fixed|pseudo_same_id|item_\w+)/#
private let sceneIndex = #/\.\d+/#
private let sceneMotionPattern = #/motion(\dP)?\.N/#
private let sceneAuthPattern = #/field\.N\.((ex_)?auth_3d(_list\.N)?|light)/#
private let sceneItem = #/performer\.(\d+)\.item_\w+/#
private let sceneStage = #/field\.\d+\.(ex_)?stage/#
private let sceneAuth = #/field\.\d+\.((ex_)?auth_3d(_list\.\d+)?|light)/#
private let sceneCollision = #/stage_param\.\d+\.collision_file/#
private let sceneWind = #/stage_param\.\d+\.wind_file/#

private let poses = ["CMN_POSE_DEFAULT_T", "CMN_MRA00_13_01"]
private let sceneCode = #/[Pp][Vv]([0-9]{3})(?![0-9])/#
let sceneFirst = [
    "sets": 10000, "textures": 200000, "motionSets": 2000, "motions": 8000, "auth3d": 11500,
    "aets": 1400, "scenes": 1400, "sprites": 0x18000, "images": 0x40000, "items": 1000, "codes": 0,
]

private func sceneKey(_ key: String) -> String {
    if key.hasPrefix("difficulty."), let m = key.prefixMatch(of: sceneLevel) {
        return String(key.dropFirst(m.0.count))
    }
    return key
}

private func isParticle(_ key: String) -> Bool {
    sceneKey(key).wholeMatch(of: sceneParticle) != nil
}

private func sceneField(_ raw: String) -> Bool {
    let key = sceneKey(raw)
    switch key {
    case "edit", "edit_chara_scale", "disable_calc_motfrm_limit", "eyes_base_adjust_type", "eyes_xrot_adjust",
         "npr.chara_lightness", "is_old_pv", "resolution_scale", "resolution_scale_neo", "s3d.screen_dist",
         "mdata.flag", "pre_play_script":
        return true
    default:
        return key.wholeMatch(of: sceneSection) != nil ||
            key.wholeMatch(of: sceneParams) != nil ||
            key.wholeMatch(of: sceneOther) != nil
    }
}

private func sceneEffect(_ name: String) -> String {
    guard let m = name.wholeMatch(of: #/AET_GAM_EFF([0-9]{3})/#), Int(m.1)! > 83 else { return name }
    return "AET_GAM_EFF000X" + m.1
}

func sceneSheet(_ file: String) -> String {
    let lower = file.lowercased()
    return "2d/" + (lower.hasSuffix(".bin") ? String(lower.dropLast(4)) : lower) + ".farc"
}

private func byteOrder(_ a: String, _ b: String) -> Bool {
    a.utf8.lexicographicallyPrecedes(b.utf8)
}

struct SceneKey: Hashable, Comparable {
    enum Kind: String { case stage, set, auth, motions, motion, aet, item, back }
    let kind: Kind, name: String
    var original: String { kind.rawValue + ":" + name }

    init(_ kind: Kind, _ name: String) {
        self.kind = kind
        self.name = name
    }

    static func < (a: Self, b: Self) -> Bool {
        a.kind == b.kind ? byteOrder(a.name, b.name) : byteOrder(a.kind.rawValue, b.kind.rawValue)
    }
}

struct SceneSource {
    var sets = [String: ObjectSet](), setName = [Int: String]()
    var meshes = [Int: [ObjectMesh]](), object = [String: String](), textures = [Int: String]()
    var stage = [String: StageRow]()
    var auth3d = [String: (id: Int, category: String, size: Int)](), uidName = [Int: String]()
    var auth = [String: [String]]()
    var motions = [String: [MotionRow]](), motion = [String: (group: String, index: Int)]()
    var sheets = [Int: (group: SpriteGroup, images: [SpriteRow])](), back = [String: Int]()
    var aet = [String: (group: AetGroup, scenes: [AetScene])]()
    var item = [String: SongFields]()
    var registered = Set<[UInt8]>()

    init(_ pack: DevicePackFiles, facts: SceneFacts) throws {
        func has(_ file: String) -> Bool { pack.files[file.lowercased()] != nil }
        var groups = SceneKeys(), members = SceneKeys(), labels = SceneKeys(), uids = SceneKeys()
        for db in try pack.sceneTables("objset/mod_obj_db.bin", ObjectDB.init) {
            let bySet = Dictionary(grouping: db.meshes, by: \.set)
            for set in db.sets where has("objset/" + set.archive) {
                guard groups.take(set.id, set.name, group: true) else { continue }
                if sets[set.name] == nil {
                    sets[set.name] = set
                    setName[set.id] = set.name
                }
                for mesh in bySet[set.id, default: []] where members.take(set.id << 16 | mesh.id, mesh.name) {
                    meshes[set.id, default: []].append(mesh)
                    object[mesh.name] = set.name
                }
            }
        }
        for rows in try pack.sceneTables("objset/mod_tex_db.bin", textureRows) {
            for row in rows where labels.take(row.id, row.name) { textures[row.id] = row.name }
        }
        for rows in try pack.sceneTables("mod_stage_data.bin", stageRows) {
            for row in rows where setName[Int(row.raw[2])] != nil && stage[row.name] == nil {
                stage[row.name] = row
            }
        }
        var directories = [String: Set<String>](), checked = Set<String>()
        for fields in try pack.sceneTables("auth_3d/mod_auth_3d_db.bin", looseProperties) {
            // org_uid can differ from the row number, which determines the allocation order.
            let rows = propertyGroup(fields, "uid")
            for (i, row) in rows.sorted(by: { $0.key < $1.key }) {
                guard let value = row["value"], value.hasPrefix("A "), let category = row["category"],
                      has("auth_3d/\(category).farc"), let id = Int(row["org_uid"] ?? String(i)),
                      let size = Int(row["size"] ?? "0") else { continue }
                let name = String(value.dropFirst(2)), path = "auth_3d/\(category.lowercased()).farc"
                if checked.insert(path).inserted {
                    do {
                        let data = try pack.read(path)
                        let names = try DeviceArchive.memberNames(size: data.count) { try data.part($0, $1) }
                        directories[path] = Set(names.map { $0.lowercased() })
                    } catch {
                        // 归档不可读时交给引用它的那首歌处理。取消和空间不足仍然中止应用。
                        try AndroidWork.propagate(error)
                        directories[path] = []
                    }
                }
                if let entries = directories[path], !entries.contains(name.lowercased() + ".a3da") { continue }
                guard uids.take(id, name) else { continue }
                auth3d[name] = (id, category, size)
                uidName[id] = name
                auth[category, default: []].append(name)
            }
        }
        (motions, motion) = try sceneMotions(pack, bones: facts.bones)
        let graphics = try SceneGraphics(pack)
        sheets = graphics.sheets
        back = graphics.back
        aet = graphics.aet
        item = try handItems(pack)
        for names in [Array(sets.keys), Array(object.keys), Array(textures.values), Array(stage.keys),
                      Array(auth3d.keys), Array(auth.keys), Array(motions.keys), Array(motion.keys)] {
            registered.formUnion(names.map { Array($0.uppercased().utf8) })
        }
    }

    static func bare(_ pack: DevicePackFiles, facts: SceneFacts) throws -> [String: [String]] {
        var numbers = Set<String>()
        for path in pack.keys {
            guard let m = path.wholeMatch(of: #/2d/(aet|spr)_gam_eff(\d{3})\.(bin|farc)/#) else { return [:] }
            numbers.insert(String(m.2))
        }
        var found = [String: [String]]()
        for number in numbers.sorted() {
            let name = "AET_GAM_EFF" + number
            let paths = ["2d/aet_gam_eff\(number).bin", "2d/spr_gam_eff\(number).farc"]
            try autoreleasepool {
                let body = try pack.read(paths[0])
                if body.isEmpty { return }
                let used = try Set(aetSpots(body).map { try body.word($0) }).subtracting([0xffffffff])
                if let images = facts.empty[name], used.isSubset(of: images), try !pack.read(paths[1]).isEmpty {
                    found[name] = paths
                }
            }
        }
        return found
    }
}

private struct ScenePlan {
    let song: SceneSong
    var roots = Set<SceneKey>()
    var borrowed = [String: Set<SceneKey>]()
    var must = Set<String>(), may = Set<String>(), local = Set<String>()
    var db = SongFields(), field = SongFields()
    var notes = Set<String>()
}

private final class SceneConversion {
    let request: SceneRequest, facts: SceneFacts
    var study: SceneStudy
    var motionChecksComplete = true
    var source: SceneSource { study.source }
    var pack: DevicePackFiles { request.files }
    var shared: Bool { request.originals.isEmpty }
    let history: SceneHistory
    var aliases = SongFields(), words = SongFields()
    var keys = Set<SceneKey>()
    var plans = [(SceneSong, [String: Set<SceneKey>])]()
    var result = SceneManifest()
    var failure: String?
    var slots = [SceneKey: String](), codes = [Int: String]()
    var ids = SceneNumbers()
    var output: SceneOutput
    var motionInfo = [String: AndroidMotion]()
    var checked = Set<SceneKey>()

    init(_ request: SceneRequest, facts: SceneFacts, reuse: SceneReuse?, prior: SceneStudy?) throws {
        self.request = request
        self.history = SceneHistory(request, reuse)
        self.study = try prior ?? SceneStudy(source: SceneSource(request.files, facts: facts))
        self.facts = facts
        self.output = SceneOutput(request.out, pack: request.files)
    }

    func checkMotion(_ name: String, _ key: SceneKey) throws {
        let at = source.motion[name]!
        do {
            if motionInfo[at.group] == nil {
                // 同组的单个动作检查不能替代整组的连续性、头位置检查。
                let check = SceneKey(key.kind, at.group)
                let motion = try study.motions[check] ?? AndroidMotion(
                    pack, group: at.group, rows: source.motions[at.group]!, whole: key.kind == .motions)
                study.motions[check] = motion
                motionInfo[at.group] = motion
            }
            try motionInfo[at.group]!.check(at.index, name: name)
        } catch {
            motionChecksComplete = false
            throw error
        }
    }

    func closure(_ roots: Set<SceneKey>) throws -> Set<SceneKey> {
        var done = Set<SceneKey>(), todo = roots.sorted()
        while let key = todo.popLast() {
            if !done.insert(key).inserted { continue }
            if study.dependencies[key] == nil {
                // 只在该项成功时写入。个别可选动画缺图仍会重查，不影响其余已核过的模型和动作。
                study.dependencies[key] = try autoreleasepool { try needs(key).subtracting([key]).sorted() }
            } else if key.kind == .motions && motionInfo[key.name] == nil {
                // 首次分析整组时会顺带检查表情动作。命中依赖表时也要恢复表情组的检查结果。
                motionInfo[key.name] = study.motions[key]
            }
            if key.kind == .auth && !usableCategory(key.name) {
                done.remove(key)
                continue
            }
            todo += study.dependencies[key]!
        }
        return done
    }

    private func usableCategory(_ name: String) -> Bool {
        source.auth[name]?.contains { !study.missingAuth.contains($0) } == true
    }

    private func needs(_ key: SceneKey) throws -> Set<SceneKey> {
        let s = source, name = key.name
        var found = Set<SceneKey>()
        switch key.kind {
        case .stage:
            let row = s.stage[name]!
            found.insert(SceneKey(.set, s.setName[Int(row.raw[2])]!))
            for i in 3...8 where row.raw[i] != -1 {
                let value = UInt32(bitPattern: row.raw[i])
                let group = Int(value >> 16), index = Int(value & 0xffff)
                if let model = s.setName[group], let mesh = s.meshes[group]?.first(where: { $0.id == index }) {
                    let set = SceneKey(.set, model)
                    _ = try closure([set])
                    if !study.missingMeshes.contains(mesh.name) {
                        found.insert(set)
                        continue
                    }
                }
                guard i == 7 else { throw ModKitError("舞台《\(name)》缺网格 \(group):\(index)") }
                study.unavailableReflect.insert(name)
            }
            if s.auth[row.auth] != nil { found.insert(SceneKey(.auth, row.auth)) }
            for id in row.uids {
                if let uid = s.uidName[id] { found.insert(SceneKey(.auth, s.auth3d[uid]!.category)) }
            }
            if let m = name.prefixMatch(of: #/STGPV.{3}|STGD2PV.{3}/#) {
                for group in [String(m.0), m.0 + "HRC"] where s.sets[group] != nil {
                    found.insert(SceneKey(.set, group))
                }
            }
        case .auth:
            for uid in s.auth[name]! {
                let stage = String(uid.prefix { $0 != "_" })
                if s.stage[stage] != nil { found.insert(SceneKey(.stage, stage)) }
            }
            let archive = try DeviceArchive(pack.read("auth_3d/\(name.lowercased()).farc"))
            let marker = Data("uid_name=".utf8)
            let labels = Dictionary(s.auth[name]!.map { ($0.lowercased() + ".a3da", $0) },
                                    uniquingKeysWith: { old, _ in old })
            for i in archive.names.indices {
                guard let uid = labels[archive.names[i].lowercased()] else { continue }
                let body = try archive.data(i)
                var start = body.startIndex
                while let match = body.range(of: marker, in: start..<body.endIndex) {
                    let tail = try body.part(match.upperBound - body.startIndex, body.endIndex - match.upperBound)
                    let word = tail.prefix { $0 != 32 && !(9...13).contains($0) }
                    let object = String(decoding: word, as: UTF8.self)
                    if let group = s.object[object] {
                        let model = SceneKey(.set, group)
                        _ = try closure([model])
                        if study.missingMeshes.contains(object) { study.missingAuth.insert(uid) }
                        else { found.insert(model) }
                    }
                    start = match.upperBound + word.count
                }
            }
            if s.sets[name] != nil { found.insert(SceneKey(.set, name)) }
        case .set:
            let row = s.sets[name]!
            let archive = try DeviceArchive(pack.read("objset/" + row.archive.lowercased()))
            guard let index = archive.names.lastIndex(of: row.object), archive.names.contains(row.texture) else {
                throw ModKitError("\(row.archive) 里缺文件")
            }
            let model = try DeviceModel(archive.data(index))
            _ = try archive.member(row.texture)
            let actual = Dictionary(grouping: model.meshes, by: \.id)
            for mesh in s.meshes[row.id, default: []] {
                let match = actual[mesh.id]?.contains { $0.name.uppercased().utf8.elementsEqual(mesh.name.utf8) }
                if match != true { study.missingMeshes.insert(mesh.name) }
            }
            study.models[name] = (model.meshes, model.textures, model.spots)
        case .motions:
            let names = Set(s.motions[name]!.map(\.name).filter { s.motion[$0]?.group == name })
            for (motion, location) in s.motion {
                if let m = motion.wholeMatch(of: #/[A-Z]{3}_FACE_(.*)/#), names.contains(String(m.1)),
                   location.group.contains(sceneCode) {
                    let group = SceneKey(.motions, location.group)
                    do {
                        try checkMotion(motion, group)
                        found.insert(group)
                    } catch { try AndroidWork.propagate(error) }
                }
            }
        case .item:
            for (field, value) in s.item[name]! where field.hasPrefix("objname") && !value.isEmpty {
                if let group = s.object[value] {
                    let set = SceneKey(.set, group)
                    _ = try closure([set])
                    try require(!study.missingMeshes.contains(value), "手持道具《\(name)》缺网格 \(value)")
                    found.insert(set)
                } else {
                    try require(facts.names[.object]!.contains(value), "手持道具《\(name)》缺网格 \(value)")
                }
            }
        case .aet, .back:
            let id = key.kind == .aet ? s.aet[name]!.group.sprites : s.back[name]!
            let sheet = s.sheets[id]!
            let archive = try DeviceArchive(pack.read(sceneSheet(sheet.group.file)))
            _ = try archive.member(sheet.group.file)
            if let aet = s.aet[name] {
                let data = try pack.read("2d/" + aet.group.file.lowercased())
                let ids = Set(sheet.images.map(\.id))
                for spot in try aetSpots(data) {
                    let image = try data.word(spot)
                    try require(image == 0xffffffff || ids.contains(image), "动画 \(name) 缺图 \(image)")
                }
            }
        case .motion: break
        }
        return found
    }

    func owned(_ kind: SceneKind, _ name: String) -> SceneKey? {
        switch kind {
        case .stage: return source.stage[name] == nil ? nil : SceneKey(.stage, name)
        case .auth3d: return source.auth3d[name].map { SceneKey(.auth, $0.category) }
        case .object: return source.object[name].map { SceneKey(.set, $0) }
        case .motion:
            guard let group = source.motion[name]?.group else { return nil }
            return !shared && group.contains(sceneCode) ? SceneKey(.motions, group) : SceneKey(.motion, name)
        case .aet: return source.aet[name] == nil ? nil : SceneKey(.aet, name)
        case .item: return source.item[name] == nil ? nil : SceneKey(.item, name)
        case .back: return source.back[name] == nil ? nil : SceneKey(.back, name)
        }
    }

    func symbols(_ order: [SceneKey]) -> [String: String] {
        var result = [String: String]()
        func add(_ name: String, as target: String? = nil) {
            result[name.uppercased()] = target ?? code(name)
        }
        for key in order {
            let name = key.name
            add(name, as: title(key))
            switch key.kind {
            case .set:
                for mesh in source.meshes[source.sets[name]!.id, default: []] { add(mesh.name) }
            case .auth:
                for uid in source.auth[name]! where ids.auth3d[uid] != nil { add(uid) }
            case .motions:
                for row in source.motions[name]!.prefix(motionInfo[name]!.usableCount) { add(row.name) }
            case .back, .aet:
                let sheet = key.kind == .back ? source.back[name]! : source.aet[name]!.group.sprites
                let info = source.sheets[sheet]!
                if key.kind == .aet {
                    add(info.group.name)
                    for scene in source.aet[name]!.scenes { add(scene.name) }
                }
                for image in info.images { add(image.name) }
            default: break
            }
        }
        for id in ids.textures.keys {
            if let name = source.textures[id] { add(name) }
        }
        return result
    }

    func filename(_ file: String) -> String {
        if aliases.isEmpty { return code(file) }
        let stem = (file as NSString).deletingPathExtension
        if let replacement = aliases[stem.uppercased()] {
            let fresh = stem == stem.lowercased() ? replacement.lowercased() : replacement
            return fresh + file.dropFirst(stem.count)
        }
        return code(file)
    }

    func code(_ name: String) -> String {
        if !aliases.isEmpty, let target = aliases[name.uppercased()] {
            return name == name.lowercased() ? target.lowercased() : target
        }
        if codes.isEmpty { return name }
        return name.replacing(sceneCode) { m in
            guard let code = codes[Int(m.1)!] else { return String(m.0) }
            let prefix = m.0.prefix(2)
            return prefix + (prefix.last == "v" ? code.lowercased() : code)
        }
    }

    func title(_ key: SceneKey) -> String {
        if let slot = slots[key] { return slot }
        if key.kind == .motion { return aliases[key.name.uppercased()] ?? key.name }
        if key.kind == .aet, let target = aliases[key.name.uppercased()] { return target }
        return code(key.kind == .aet ? sceneEffect(key.name) : key.name)
    }

    func label(_ key: SceneKey) -> String {
        key.kind.rawValue + ":" + title(key)
    }

    func recode(_ data: Data) throws -> Data {
        var result = Data(data)
        if !history.active && codes.isEmpty && aliases.isEmpty { return result }
        func digit(_ byte: UInt8) -> Bool { (48...57).contains(byte) }
        func word(_ byte: UInt8) -> Bool { digit(byte) || byte == 95 || (65...90).contains(byte & 0xdf) }
        // 即使今天没有换名，也记下正文实际用到的登记词。以后新增代号可能改变其中一项。
        try data.withUnsafeBytes { (bytes: UnsafeRawBufferPointer) in
            try result.withUnsafeMutableBytes { (out: UnsafeMutableRawBufferPointer) in
                var i = 0
                while i < bytes.count {
                    if !word(bytes[i]) { i += 1; continue }
                    let start = i
                    var pv = false
                    while i < bytes.count && word(bytes[i]) {
                        if !pv && bytes[i] & 0xdf == 80 && i + 1 < bytes.count && bytes[i + 1] & 0xdf == 86 {
                            pv = true
                        }
                        i += 1
                    }
                    if !history.active && !pv && aliases.isEmpty { continue }
                    let token = bytes[start..<i].map { (97...122).contains($0) ? $0 - 32 : $0 }
                    guard source.registered.contains(token) else { continue }
                    let old = String(decoding: bytes[start..<i], as: UTF8.self)
                    let fresh = code(old)
                    if history.active { words[old] = fresh }
                    try require(fresh.utf8.count == i - start, "场景内部名称长度改变：" + old)
                    for (offset, byte) in fresh.utf8.enumerated() { out[start + offset] = byte }
                }
            }
        }
        return result
    }
}

private extension SceneConversion {
    func plan(_ song: SceneSong, providers: [SceneConversion]) throws -> ScenePlan {
        let old = String(format: "%03d", song.original), new = String(format: "%03d", song.slot)
        var plan = ScenePlan(song: song)
        for stem in ["CAMPV", "ITMPV"] {
            let name = stem + old
            if source.auth[name] != nil {
                slots[SceneKey(.auth, name)] = stem + new
                plan.roots.insert(SceneKey(.auth, name))
            }
            if source.sets[name] != nil {
                slots[SceneKey(.set, name)] = stem + new
                plan.roots.insert(SceneKey(.set, name))
            }
        }
        func sources(_ kind: SceneKind, _ name: String) -> [(SceneConversion, SceneKey)]? {
            let own = request.owns(name)
            if !own && facts.names[kind]!.contains(name) { return nil }
            let jobs = own ? [self] : [self] + providers.filter { $0 !== self }
            return jobs.compactMap { job in job.owned(kind, name).map { (job, $0) } }
        }
        func refer(_ kind: SceneKind, _ name: String) -> String {
            guard let (job, key) = sources(kind, name)?.first else { return name }
            return key.kind == .motion ? job.title(key) : job.code(name)
        }
        func want(_ kind: SceneKind, _ name: String, required: Bool = false) throws -> String? {
            guard let options = sources(kind, name) else { return name }
            var problem: Error?
            for (job, key) in options {
                do {
                    if kind == .motion { try job.checkMotion(name, key) }
                    if !job.checked.contains(key) {
                        _ = try job.closure([key])
                        job.checked.insert(key)
                    }
                    if kind == .auth3d && job.study.missingAuth.contains(name) ||
                        kind == .object && job.study.missingMeshes.contains(name) { continue }
                    if key.kind == .stage && job.study.unavailableReflect.contains(name) {
                        plan.notes.insert("舞台《\(name)》少了 1 个舞台机关")
                    }
                    if job === self { plan.roots.insert(key) }
                    else { plan.borrowed[job.pack.id, default: []].insert(key) }
                    if key.kind == .motion { return job.title(key) }
                    if key.kind == .auth, let slot = job.slots[key], name.hasPrefix(key.name) {
                        return slot + name.dropFirst(key.name.count)
                    }
                    return job.code(name)
                } catch {
                    try AndroidWork.propagate(error)
                    if problem == nil { problem = error }
                }
            }
            if let problem, required {
                if importReason(problem) == "归档是加密的" {
                    throw ModKitError("\(kind.label)《\(name)》是加密的，用不了")
                }
                throw problem
            }
            if pack.bareScene(kind, name) {
                let why = "\(kind.label)《\(name)》缺登记表，暂时用不了"
                if required { throw ModKitError(why) }
                plan.notes.insert(why)
            } else {
                let missing = kind.rawValue + ":" + (kind == .aet ? sceneEffect(name) : name)
                if required {
                    plan.must.insert(missing)
                    if request.owns(name) { plan.local.insert(missing) }
                    return name
                }
                plan.may.insert(missing)
            }
            return nil
        }
        func value(_ raw: String, _ v: String) throws -> String? {
            let key = sceneKey(raw)
            let pattern = key.replacing(sceneIndex, with: ".N")
            switch pattern {
            case "field.N.stage", "field.N.ex_stage":
                return try want(.stage, v, required: true)
            case "field.N.spr_set_back":
                return try want(.back, v, required: true)
            case "edit_effect.N":
                guard let effect = try want(.aet, "AET_GAM_EFF" + v) else { return nil }
                return String(sceneEffect(effect).dropFirst("AET_GAM_EFF".count))
            case "field.N.aet_id_front", "field.N.aet_id_front_low":
                let name = v.hasSuffix("_MAIN") ? String(v.dropLast(5)) : v
                guard let effect = try want(.aet, name) else { return nil }
                return sceneEffect(effect) + v.dropFirst(name.count)
            case "hand_item.N":
                return try want(.item, v)
            case "pv_item.N" where v != "DUMMY":
                return try want(.object, v)
            case "disp2d.set_name":
                let layer = "AET_GAM_PV" + v
                guard let title = try want(.aet, layer) else { return nil }
                return String(title.dropFirst("AET_GAM_PV".count))
            case "chrcam.N.name", "chrcam.N.org_name":
                let prefix = "CAMPV" + old, tail = v.dropFirst(prefix.count)
                return v.hasPrefix(prefix) && tail.first?.isNumber != true ? "CAMPV" + new + tail : v
            case "chrmot.N.name", "chrmot.N.org_name", "osage_init.N.motion":
                return refer(.motion, v)
            case "osage_init.N.stage", "stage_param.N.stage":
                return refer(.stage, v)
            case "stage_param.N.collision_file", "stage_param.N.wind_file":
                return v.lowercased()
            case "chreff.N.data.N.name", "hand_a3d.NP.N.name":
                return try want(.auth3d, v)
            default:
                if pattern.wholeMatch(of: sceneMotionPattern) != nil && !poses.contains(v) {
                    return try want(.motion, v, required: true)
                }
                if pattern.wholeMatch(of: sceneAuthPattern) != nil {
                    return try want(.auth3d, v)
                }
                if pattern.hasPrefix("frame_texture") { return String(decoding: try recode(Data(v.utf8)), as: UTF8.self) }
                if let m = key.wholeMatch(of: sceneItem) {
                    let chara = "performer.\(m.1).chara"
                    let role = song.dropped[chara].flatMap { $0.isEmpty ? nil : $0 } ?? song.rows[chara] ?? ""
                    guard let id = Int(v), v.allSatisfy(\.isNumber),
                          facts.items[role.lowercased() + "itm"]?.contains(id) == true else { return nil }
                }
                return v
            }
        }
        // 同键先取补表。两表的机关和帧是同一条列表，压紧之后按各项原来的来源拆回。
        let declared = song.dropped.merging(song.field) { _, extra in extra }
        var selected = [String: SceneValue]()
        for key in declared.keys.sorted(by: byteOrder) where sceneField(key) && !isParticle(key) {
            if let result = try value(key, declared[key]!) {
                selected[key] = (result, song.field[key] != nil)
            }
        }
        if selected["disp2d.set_name"] == nil {
            for key in selected.keys where key.hasPrefix("disp2d.") { selected[key] = nil }
        }
        compactSceneLists(&selected)
        for (key, entry) in selected {
            if entry.extra { plan.field[key] = entry.value } else { plan.db[key] = entry.value }
        }
        return plan
    }

}

private struct SceneChild<Value: Hashable>: Hashable {
    let key: SceneKey, value: Value
    init(_ key: SceneKey, _ value: Value) {
        self.key = key
        self.value = value
    }
}

private struct SceneNumbers {
    var ranges = sceneFirst.mapValues { JSON.array([.int($0), .int($0)]) }
    var sets = [String: Int](), textures = [Int: Int]()
    var motionSets = [SceneKey: Int](), motions = [SceneChild<Int>: Int]()
    var auth3d = [String: Int](), aets = [String: Int](), scenes = [SceneChild<String>: Int]()
    var sprites = [SceneKey: Int](), images = [SceneChild<Int>: Int](), items = [String: Int]()
}

private extension SceneConversion {
    func allocate(_ keys: Set<SceneKey>, pool: SceneNumberPool, keeping: Bool) throws -> [SceneKey] {
        ids = SceneNumbers()
        func assign<T: Hashable>(_ kind: String, _ list: [T], key: (T) -> String) throws -> [T: Int] {
            var result = [T: Int]()
            for value in list {
                result[value] = try history.number(kind, source: key(value), count: 1, start: sceneFirst[kind]!,
                                                   pool: pool, keeping: keeping)
            }
            return result
        }
        if !shared {
            var used = Set<Int>()
            for key in keys where key.kind != .motion {
                for m in key.name.matches(of: sceneCode) { used.insert(Int(m.1)!) }
            }
            let alphabet = Array("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ")
            codes = try assign("codes", used.sorted(), key: String.init).mapValues { "Q\(alphabet[$0 / 36])\(alphabet[$0 % 36])" }
        }
        let order = keys.sorted { byteOrder(label($0), label($1)) }
        var sets = [String](), textures = [Int](), seen = Set<Int>()
        var motionSets = [SceneKey]()
        var auth3d = [String](), aets = [String](), scenes = [SceneChild<String>]()
        var sprites = [SceneKey](), images = [SceneChild<Int>](), items = [String]()
        for key in order {
            let name = key.name
            switch key.kind {
            case .set:
                sets.append(name)
                for id in study.models[name]!.textures where seen.insert(id).inserted { textures.append(id) }
            case .motions, .motion:
                motionSets.append(key)
                let count = key.kind == .motion ? 1 : motionInfo[name]!.usableCount
                if let first = try history.number("motions", source: key.original, count: count,
                                                  start: sceneFirst["motions"]!, pool: pool, keeping: keeping) {
                    for i in 0..<count { ids.motions[SceneChild(key, i)] = first + i }
                }
            case .auth:
                auth3d += source.auth[name]!.filter { !study.missingAuth.contains($0) }
            case .aet, .back:
                let number: Int
                if key.kind == .aet {
                    let aet = source.aet[name]!
                    number = aet.group.sprites
                    aets.append(name)
                    scenes += aet.scenes.map { SceneChild(key, $0.name) }
                } else {
                    number = source.back[name]!
                }
                sprites.append(key)
                images += source.sheets[number]!.images.map { SceneChild(key, $0.id) }
            case .item:
                items.append(name)
            case .stage:
                break
            }
        }
        ids.sets = try assign("sets", sets) { $0 }
        ids.textures = try assign("textures", textures, key: String.init)
        ids.motionSets = try assign("motionSets", motionSets, key: \.original)
        ids.auth3d = try assign("auth3d", auth3d) { $0 }
        ids.aets = try assign("aets", aets) { $0 }
        ids.scenes = try assign("scenes", scenes) { $0.key.original + "/" + $0.value }
        ids.sprites = try assign("sprites", sprites, key: \.original)
        ids.images = try assign("images", images) { $0.key.original + "/" + String($0.value) }
        ids.items = try assign("items", items) { $0 }
        for kind in sceneFirst.keys {
            if let extent = history.extent(kind) { ids.ranges[kind] = extent }
        }
        return order
    }
}

private typealias SceneRow = (files: [String], row: JSON)

private extension SceneConversion {
    func material(_ path: String, _ key: SceneKey, _ fields: JSON, produce: () throws -> Void) throws {
        let inputs: JSON = .array([.string(key.original), .string(title(key)), .string(path), fields])
        if try history.reuse(path, inputs, rename: code, output: &output) { return }
        words.removeAll(keepingCapacity: true)
        try produce()
        try history.remember(path, inputs, words)
    }

    func write(_ key: SceneKey) throws -> SceneRow {
        switch key.kind {
        case .set: return try writeModel(key)
        case .stage: return try writeStage(key)
        case .auth: return try writeAuth(key)
        case .motions, .motion: return try writeMotion(key)
        case .back, .aet: return try writeSheet(key)
        case .item:
            var row = source.item[key.name]!
            for (field, value) in row where field.hasPrefix("objname") && source.object[value] != nil {
                row[field] = code(value)
            }
            row["item_str"] = title(key)
            row["uid"] = String(ids.items[key.name]!)
            return ([], ["row": .fields(row)])
        }
    }

    func writeModel(_ key: SceneKey) throws -> SceneRow {
        let name = key.name, model = study.models[name]!, row = source.sets[name]!
        let file = row.archive.lowercased(), archive = try DeviceArchive(pack.read("objset/" + file))
        var seen = Set<Int>()
        let textures = model.textures.filter { seen.insert($0).inserted }.map { JSON.int(ids.textures[$0]!) }
        func filename(_ file: String) -> String {
            guard let target = slots[key] ?? aliases[name.uppercased()],
                  file.lowercased().hasPrefix(name.lowercased()) else { return self.filename(file) }
            return target.lowercased() + file.dropFirst(name.count)
        }
        let path = "objset/" + filename(file)
        let outputs = archive.names.map(filename)
        let signature: JSON = .array([.int(ids.sets[name]!), .strings(outputs), .array(textures)])
        try material(path, key, signature) {
            if output.upperBound {
                try output.measureModel(path, archive, names: outputs, replacing: row.object)
                return
            }
            var body = try recode(archive.member(row.object))
            for at in model.spots {
                let old = try body.word(at)
                if seen.contains(old) { body.put(at, [ids.textures[old]!]) }
            }
            try output.put(path, archive: archive, names: outputs, replacing: (row.object, body))
        }
        let meshes = source.meshes[row.id, default: []].filter { !study.missingMeshes.contains($0.name) }
            .map { JSON.array([.int($0.id), .string(code($0.name))]) }
        return ([path], [
            "set": .array([.int(ids.sets[name]!), .string(title(key)), .string(filename(row.object)),
                           .string(filename(row.texture)), .string(filename(file))]),
            "meshes": .array(meshes), "textures": .array(textures),
        ])
    }

    func writeStage(_ key: SceneKey) throws -> SceneRow {
        let row = source.stage[key.name]!, stem = key.name.dropFirst(3).lowercased()
        var raw = row.raw.map(Int.init)
        raw[2] = ids.sets[source.setName[raw[2]]!]!
        if study.unavailableReflect.contains(key.name) { raw[7] = -1 }
        for i in 3...8 where raw[i] != -1 {
            if let group = source.setName[(raw[i] & 0xffffffff) >> 16] {
                raw[i] = ids.sets[group]! << 16 | raw[i] & 0xffff
            }
        }
        for i in [9, 10, 11, 14, 15] { raw[i] = ids.textures[raw[i] & 0xffffffff] ?? raw[i] }
        for i in [0, 1, 16, 19, 20] { raw[i] = 0 }
        let uids = row.uids.compactMap { source.uidName[$0].flatMap { ids.auth3d[$0] } }
        var paths = [String]()
        for path in pack.keys {
            let light = path.hasSuffix("_\(stem).txt") && path.dropLast(stem.count + 5)
                .wholeMatch(of: #/light_param\/(light|glow|fog|face|wind|chara|ibl)/#) != nil
            let stage = ["_\(stem).txt", "_stg\(stem).txt"].contains { suffix in
                path.hasSuffix(suffix) && path.dropLast(suffix.count).wholeMatch(of: #/stage_param\/[a-z_]+/#) != nil
            }
            if light || stage || path == "ibl/\(stem).ibl" {
                let target = aliases[key.name.uppercased()].map {
                    path.replacing(stem, with: $0.dropFirst(3).lowercased())
                } ?? code(path)
                try output.put(target, pack.read(path))
                paths.append(target)
            }
        }
        let auth = usableCategory(row.auth) ? code(row.auth) : ""
        return (paths, stageEntry(row, name: title(key), auth: auth, raw: raw, uids: uids))
    }

    func stageEntry(_ row: StageRow, name: String, auth: String, raw: [Int], uids: [Int]) -> JSON {
        func hex(_ bytes: Data) -> JSON { .string(bytes.map { String(format: "%02x", $0) }.joined()) }
        return [
            "name": .string(name), "auth": .string(auth),
            "collision": row.collision.map(JSON.string) ?? .null, "raw": .array(raw.map(JSON.int)),
            "effects": hex(row.effects), "reflect": hex(row.reflect), "refract": hex(row.refract),
            "uids": .array(uids.map(JSON.int)),
        ]
    }

    func writeAuth(_ key: SceneKey) throws -> SceneRow {
        let name = key.name, target = title(key)
        let archive = try DeviceArchive(pack.read("auth_3d/\(name.lowercased()).farc"))
        func slot(_ value: String) -> String {
            slots[key] != nil && value.uppercased().hasPrefix(name) ? target + value.dropFirst(name.count) : code(value)
        }
        var uids = [String: String](), rows = [JSON]()
        for uid in source.auth[name]! {
            if let id = ids.auth3d[uid] {
                uids[uid.lowercased() + ".a3da"] = uid + ".a3da"
                rows.append(.array([.string(slot(uid)), .int(id), .int(source.auth3d[uid]!.size)]))
            }
        }
        let path = "auth_3d/\(target).farc"
        try material(path, key, .array(rows)) {
            if output.upperBound {
                try output.measureAuth(path, archive) { uids[$0.lowercased()].map(slot) }
                return
            }
            let members = try archive.names.enumerated().map { i, member in
                guard let label = uids[member.lowercased()] else { return (member, [try archive.data(i)]) }
                return (slot(label), [try recode(archive.data(i))])
            }
            try output.put(path, members, compressed: false)
        }
        return ([path], ["category": .string(target), "uids": .array(rows)])
    }
}

private extension SceneConversion {
    func writeMotion(_ key: SceneKey) throws -> SceneRow {
        let name = key.name, group = key.kind == .motions ? name : source.motion[name]!.group
        let number = ids.motionSets[key]!, info = motionInfo[group]!
        let rows = source.motions[group]!.prefix(info.usableCount)
        let target = key.kind == .motions ? title(key) : "PVM\(number)"
        let first = ids.motions[SceneChild(key, 0)]!
        let motions: [JSON]
        if key.kind == .motions {
            motions = rows.enumerated().map { .array([.int(first + $0.offset), .string(code($0.element.name))]) }
        } else {
            motions = [.array([.int(first), .string(title(key))])]
        }
        let row: JSON = ["group": .array([.int(number), .string(target)]), "motions": .array(motions)]
        var paths = ["rob/mot_\(target).farc"]
        try material(paths[0], key, row) {
            let archive = try DeviceArchive(pack.read("rob/mot_\(group.lowercased()).farc"))
            if key.kind == .motions {
                try output.put(paths[0], archive: archive, names: archive.names.map(filename))
            } else {
                let index = source.motion[name]!.index
                let body = try archive.member("mot_\(group).bin")
                try output.put(paths[0], [("mot_\(target).bin", [try cutMotion(body, index: index)])], compressed: true)
            }
        }
        let original = try pack.read("rob/mothead_\(group.lowercased()).bin")
        if !original.isEmpty {
            paths.append("rob/mothead_\(target).bin")
            try material(paths[1], key, row) {
                var head = original.withUnsafeBytes { Data($0) }
                if key.kind == .motions {
                    _ = try head.part(32, 12)
                    head.put(32, [number, first, first + rows.count - 1])
                } else {
                    let index = source.motion[name]!.index
                    head = try cutHead(head, motion: info.head(index)!, group: number, number: first)
                }
                try output.put(paths[1], head)
            }
        }
        return (paths, row)
    }

    func writeSheet(_ key: SceneKey) throws -> SceneRow {
        let name = key.name, target = title(key)
        let number = key.kind == .aet ? source.aet[name]!.group.sprites : source.back[name]!
        let sheet = source.sheets[number]!, file = sheet.group.file.lowercased()
        let path = sceneSheet(filename(file))
        func label(_ value: String) -> String {
            if key.kind == .aet && target.hasPrefix("AET_GAM_EFF") {
                return code(value.replacing(name.dropFirst(8), with: target.dropFirst(8), maxReplacements: 1))
            }
            return code(value)
        }
        let images = sheet.images.map { image in
            JSON.array([.int(ids.images[SceneChild(key, image.id)]!), .string(code(image.name)),
                        .int(image.info & 0x10007fff)])
        }
        let row: JSON = [
            "sheet": .array([.int(ids.sprites[key]!), .string(label(sheet.group.name)), .string(filename(file))]),
            "images": .array(images),
        ]
        try material(path, key, row) {
            let archive = try DeviceArchive(pack.read(sceneSheet(file)))
            try output.put(path, archive: archive, names: archive.names.map(filename))
        }
        if key.kind == .back { return ([path], row) }
        let aet = source.aet[name]!, movie = aet.group.file.lowercased()
        let moviePath = "2d/" + filename(movie)
        let scenes = aet.scenes.map { scene in
            JSON.array([.int(ids.scenes[SceneChild(key, scene.name)]!), .string(label(scene.name)),
                        .int(scene.info & 0xffff)])
        }
        let result = try row.merging([
            "aet": .array([.int(ids.aets[name]!), .string(target), .string(filename(movie))]), "scenes": .array(scenes),
        ])
        try material(moviePath, key, result) {
            var body = try pack.read("2d/" + movie).withUnsafeBytes { Data($0) }
            for at in try aetSpots(body) {
                let old = try body.word(at)
                if let fresh = ids.images[SceneChild(key, old)] { body.put(at, [fresh]) }
            }
            try output.put(moviePath, body)
        }
        return ([path, moviePath], result)
    }
}

private struct SceneManifest {
    var assets = [String: JSON](), table = [String: JSON](), names = SongFields(), textures = SongFields()
    var songs = [String: JSON](), rows = [String: JSON]()
    var numbers = SceneNumbers().ranges, files = [String: JSON]()

    mutating func refuse(_ song: SceneSong, _ reason: String) {
        songs[song.id] = [
            "assets": .array([]), "files": .array([]), "may": .array([]), "must": .array([]),
            "notes": .array([]), "refused": .string(reason),
        ]
    }

    var notes = [String]()
    var reuse: JSON?

    mutating func reject(_ songs: [SceneSong], _ error: Error) {
        let reason = "场景素材转不了：" + importReason(error)
        if songs.isEmpty { notes.append(reason) }
        for song in songs { refuse(song, reason) }
    }

    func save(_ out: URL?) throws -> (part: JSON, rows: JSON, counts: [(SceneKind, Int)]) {
        var part: JSON = [
            "notes": .strings(notes),
            "format": .string("pjdios-device-scenes-part/1"), "numbers": .object(numbers.map { ($0.key, $0.value) }),
            "assets": .object(assets.map { ($0.key, $0.value) }), "names": .fields(names),
            "songs": .object(songs.map { ($0.key, $0.value) }), "files": .object(files.map { ($0.key, $0.value) }),
        ]
        let data: JSON = [
            "assets": .object(table.map { ($0.key, $0.value) }), "songs": .object(rows.map { ($0.key, $0.value) }),
            "textures": .fields(textures),
        ]
        if let out {
            if let reuse { part = try part.merging(["reuse": reuse]) }
            try part.save(out.appendingPathComponent("part.json").path)
            try data.save(out.appendingPathComponent("rows.json").path)
        }
        let kinds: [SceneKind] = [.motion, .stage, .aet, .item, .back]
        return (part, data, kinds.map { kind in
            (kind, assets.keys.filter { $0.hasPrefix(kind.rawValue + ":") }.count)
        })
    }
}

private extension SceneConversion {
    func publicRoots() -> Set<SceneKey> {
        var roots = Set<SceneKey>()
        for name in source.stage.keys where !facts.names[.stage]!.contains(name) {
            roots.insert(SceneKey(.stage, name))
        }
        for name in source.motion.keys where !facts.names[.motion]!.contains(name) {
            roots.insert(SceneKey(.motion, name))
        }
        for name in source.aet.keys where name.prefixMatch(of: #/AET_GAM_EFF\d/#) != nil &&
            !facts.names[.aet]!.contains(name) {
            roots.insert(SceneKey(.aet, name))
        }
        for name in source.item.keys where !facts.names[.item]!.contains(name) { roots.insert(SceneKey(.item, name)) }
        for name in source.back.keys where !facts.names[.back]!.contains(name) { roots.insert(SceneKey(.back, name)) }
        return roots
    }

    // R06。没有歌曲请求场景时，公共包只列原登记及实际存在的依赖。
    // 这里没有输出号段、转换件或复用键。以后启用歌曲仍从原表选择所需素材。
    func catalog() throws {
        var listed = Set<SceneKey>()
        for key in publicRoots().sorted() {
            do {
                if key.kind == .motion { try checkMotion(key.name, key) }
                listed.formUnion(try closure([key]))
            } catch {
                try AndroidWork.propagate(error)
                let subject = key.kind == .motion ? "动作" : "素材"
                result.notes.append("\(subject)《\(key.name)》用不了：\(importReason(error))")
            }
        }
        for key in listed {
            let linked = study.dependencies[key]!.filter(listed.contains).map(\.original).sorted(by: byteOrder)
            result.assets[key.original] = ["needs": .strings(linked), "files": .array([])]
            result.table[key.original] = try registration(key)
        }
    }

    func registration(_ key: SceneKey) throws -> JSON {
        let name = key.name
        switch key.kind {
        case .item: return ["row": .fields(source.item[name]!)]
        case .stage:
            let row = source.stage[name]!
            return stageEntry(row, name: name, auth: row.auth, raw: row.raw.map(Int.init), uids: row.uids)
        case .set:
            let set = source.sets[name]!, model = study.models[name]!
            for id in model.textures { result.textures[String(id)] = source.textures[id] }
            let meshes = source.meshes[set.id, default: []].filter { !study.missingMeshes.contains($0.name) }
            return [
                "set": .array([.int(set.id), .string(name), .string(set.object), .string(set.texture), .string(set.archive)]),
                "meshes": .array(meshes.map { .array([.int($0.id), .string($0.name)]) }),
                "textures": .array(model.textures.map(JSON.int)),
            ]
        case .auth:
            let uids = source.auth[name]!.filter { !study.missingAuth.contains($0) }
            return ["category": .string(name), "uids": .array(uids.map { uid in
                let row = source.auth3d[uid]!
                return .array([.string(uid), .int(row.id), .int(row.size)])
            })]
        case .back, .aet:
            let number = key.kind == .back ? source.back[name]! : source.aet[name]!.group.sprites
            let sheet = source.sheets[number]!
            let row: JSON = [
                "sheet": .array([.int(number), .string(sheet.group.name), .string(sheet.group.file)]),
                "images": .array(sheet.images.map { .array([.int($0.id), .string($0.name), .int($0.info)]) }),
            ]
            guard key.kind == .aet, let aet = source.aet[name] else { return row }
            return try row.merging([
                "aet": .array([.int(aet.group.id), .string(name), .string(aet.group.file)]),
                "scenes": .array(aet.scenes.map { .array([.int($0.id), .string($0.name), .int($0.info)]) }),
            ])
        case .motion, .motions:
            let group = source.motion[name]?.group ?? name
            let rows = source.motions[group]!.filter { key.kind == .motions || $0.name == name }
            return ["group": .string(group), "motions": .array(rows.map { .array([.int($0.id), .string($0.name)]) })]
        }
    }

    func prepare(_ jobs: [SceneConversion]) throws {
        if shared && jobs.allSatisfy({ $0.request.songs.isEmpty }) { try catalog() }
        for song in request.songs.sorted(by: { $0.original < $1.original }) {
            do {
                let choice = try plan(song, providers: jobs)
                var reach = [String: Set<SceneKey>]()
                if choice.must.isEmpty {
                    for job in jobs {
                        let id = job.pack.id
                        let roots = job === self ? choice.roots : choice.borrowed[id, default: []]
                        if !roots.isEmpty { reach[id] = try job.closure(roots) }
                    }
                    for job in jobs {
                        if let used = reach[job.pack.id] { job.keys.formUnion(used) }
                    }
                }
                plans.append((song, reach))
            } catch {
                try AndroidWork.propagate(error)
                let reason = importReason(error)
                result.refuse(song, reason.hasSuffix(" 里缺文件") ? reason : "场景素材转不了：" + reason)
            }
        }
    }

    func refuse(_ error: Error) throws {
        failure = importReason(error)
        if let files = request.out?.appendingPathComponent("files"), exists(files) {
            try FileManager.default.removeItem(at: files)
        }
        result = SceneManifest()
        result.reject(request.songs, error)
    }

    func convert(_ order: [SceneKey], step: DeviceStep) throws {
        result.numbers = ids.ranges
        for (old, fresh) in ids.textures {
            result.textures[String(fresh)] = source.textures[old].map(code) ?? "PVM_TEX_\(fresh)"
        }
        var bytes = 0
        for (i, key) in order.enumerated() {
            try autoreleasepool {
                let start = output.files.count
                let row = try write(key)
                let needs = study.dependencies[key]!.filter(keys.contains).map(label).sorted(by: byteOrder)
                let name = label(key)
                result.assets[name] = ["needs": .strings(needs), "files": .strings(row.files.sorted(by: byteOrder))]
                result.table[name] = row.row
                for (_, entry) in output.files.dropFirst(start) { bytes += try entry["bytes"].integer }
                try step("场景", i + 1, order.count, bytes)
            }
        }
        // 日版已登记的空特效槽只原样保留两份文件，不登记成可跨包引用的新素材。
        if shared {
            for (name, paths) in try SceneSource.bare(pack, facts: facts) {
                for path in paths { try output.put(path, pack.read(path)) }
                result.assets["aet:" + name] = ["needs": .array([]), "files": .strings(paths)]
                result.table["aet:" + name] = [:]
            }
        }
        result.reuse = history.record(aliases)
        result.files = Dictionary(output.files, uniquingKeysWith: { _, b in b })
    }

    func finish(_ jobs: [SceneConversion]) throws -> SceneResult {
        if failure == nil {
            for (song, reach) in plans {
                do {
                    var bytes = 0
                    let choice = try plan(song, providers: jobs)
                    var sources = [String: JSON]()
                    for job in jobs {
                        let id = job.pack.id
                        guard let used = reach[id] else { continue }
                        if let reason = job.failure { throw ModKitError(reason) }
                        if let roots = choice.borrowed[id] {
                            sources[id] = .strings(roots.map(job.label).sorted(by: byteOrder))
                        }
                        for key in used {
                            let asset = job.result.assets[job.label(key)]!
                            for path in try asset["files"].strings {
                                bytes += try job.result.files[path]!["bytes"].integer
                            }
                        }
                    }
                    try writeSong(choice, size: bytes, borrowed: .object(sources.map { ($0.key, $0.value) }))
                } catch {
                    try AndroidWork.propagate(error)
                    result.refuse(song, "场景素材转不了：" + importReason(error))
                }
            }
            for (path, entry) in output.files { result.files[path] = entry }
        }
        return try result.save(request.out)
    }

    func writeSong(_ plan: ScenePlan, size: Int, borrowed: JSON) throws {
        let song = plan.song
        var db = plan.db
        let all = db.merging(plan.field) { _, b in b }
        var stages = Set<String>(), effects = Set<String>()
        for (raw, value) in all {
            let key = sceneKey(raw)
            if key.wholeMatch(of: sceneStage) != nil { stages.insert(value) }
            if key.wholeMatch(of: sceneAuth) != nil {
                effects.insert(value)
            }
        }
        if all["edit"] != nil { db["use_osage_play_data"] = "false" }
        let old = String(format: "%03d", song.original), slot = String(format: "%03d", song.slot)
        var wanted = song.charts.map { chart in
            (chart.source, String(chart.name.trimmingPrefix("rom/").dropLast(4)) + "_3d.dsc")
        }
        wanted.append(("add_param/pv_\(old).adp", "add_param/pv_\(slot).adp"))
        for name in ["bloom", "cc", "chara_light", "dof", "stage_light"] {
            wanted.append(("pv_param/pv\(old)/\(name).txt", "pv_param/pv\(slot)/\(name).txt"))
        }
        for (key, value) in all {
            if key.wholeMatch(of: sceneCollision) != nil {
                wanted.append(("stage_param/" + value, "stage_param/" + value))
            }
            if key.wholeMatch(of: sceneWind) != nil {
                let path = String(value.trimmingPrefix("rom/")) + ".txt"
                wanted.append((path, path))
            }
        }
        var paths = Set<String>()
        for (source, target) in wanted where pack.files[source] != nil {
            let bytes = try pack.read(source)
            let edits = target.hasSuffix("_3d.dsc") ? song.lyricEdits[source] : nil
            try output.put(target, edits.map { remapLyrics(bytes, using: $0) } ?? bytes)
            paths.insert(target)
        }
        result.songs[song.id] = [
            "assets": .strings(plan.roots.map(label).filter { result.assets[$0] != nil }.sorted(by: byteOrder)),
            "files": .strings(paths.sorted(by: byteOrder)),
            "may": .strings(plan.may.sorted(by: byteOrder)), "must": .strings(plan.must.sorted(by: byteOrder)),
            "usage": ["bytes": .int(size), "stages": .int(stages.count), "auth3d": .int(effects.count)],
            "borrowed": borrowed, "local": .strings(plan.local.sorted(by: byteOrder)),
            "missingMovie": .bool(song.missingMovie),
            "notes": .strings(plan.notes.sorted() + song.notes(pack)), "refused": .null,
        ]
        result.rows[song.id] = ["db": .fields(db), "field": .fields(plan.field)]
    }
}
