import Foundation
import Testing
@testable import PJDModKit

// 自制谱和素材。形状与编号完全由这里给出，测试不调用转换器生成期望。
final class SceneFixture {
    let f: DeviceFixture
    let name: String, folder: URL, rom: URL
    let first: Int, count: Int
    var fields = [Int: [String]](), extra = [Int: [String]]()
    var group = "PV101", actions = ["PV101_TURN"], actionIDs = [10]
    var body = sceneAction, head: (Int, Int)?
    var bones = [String]()
    var stageNames = ["STGPV101"], effects = [String]()

    init(_ name: String, count: Int = 1, first: Int = 101, sceneBase: Bool = true) throws {
        let f = try DeviceFixture()
        self.f = f
        self.name = name
        self.count = count
        self.first = first
        let facts: JSON = [
            "format": .string("pjdios-device-scenes/1"), "empty": [:],
            "bones": .strings((0..<255).map { "BONE_\($0)" }),
            "stages": .strings(["STG_OFFICIAL", "STG_SECOND"]), "motions": .strings(["OFFICIAL_TURN"]),
            "auth3d": .strings(["LIGHT_ONE", "LIGHT_TWO"]), "aets": .array([]),
            "items": .array([]), "backs": .strings(["SPR_EDIT_SHARED"]),
        ]
        if sceneBase { try facts.save(f.library.base.files.appendingPathComponent("scenes.json").path) }
        if count > 0 {
            folder = try f.pack(name, charts: Array(repeating: 1, count: count), first: first)
        } else {
            folder = try f.folder(name)
        }
        rom = folder.appendingPathComponent("rom")
        for index in 0..<count {
            try sceneChart.write(to: rom.appendingPathComponent("script/pv_\(first + index)_easy.dsc"))
        }
    }

    func songs(_ rows: [String], index: Int = 0) {
        fields[first + index, default: []] += rows
    }

    func field(_ rows: [String], index: Int = 0) {
        extra[first + index, default: []] += rows
    }

    func put(_ path: String, _ data: Data) throws {
        try data.writeFile(rom.appendingPathComponent(path))
    }

    func chart(_ op: Int?, index: Int = 0, level: String = "easy") throws {
        let words = op.map { [$0] + [Int](repeating: 0, count: argumentCounts[$0]) } ?? []
        let data = Data(sceneChart.prefix(32)) + Data.words(words) + Data(sceneChart.dropFirst(52))
        try put("script/pv_\(first + index)_\(level).dsc", data)
    }

    func film() throws {
        try put("movie/pv_\(first).usm", DeviceMovieTests().vp9())
    }

    func archive(_ path: String, _ members: [(String, Data)]) throws {
        try writeArchive(members.map { ($0.0, [$0.1]) }, to: rom.appendingPathComponent(path), compressed: true)
    }

    func encrypted(_ path: String, flags: UInt8 = 6) throws {
        try put(path, Data("FARC".utf8) + Data([0, 0, 0, 24, 0, 0, 0, flags]) + Data(count: 20))
    }

    func motions() throws {
        let rows = zip(actionIDs, actions).map { MotionRow(id: $0, name: $1) }
        let groups = [MotionGroup(id: 1, name: group, motions: rows)]
        try archive("rob/mod_mot_db.farc", [("mot_db.bin", MotionDB(groups: groups, bones: bones).serialized())])
        try archive("rob/mot_\(group).farc", [("mot_\(group).bin", body)])
        if let (start, count) = head {
            // 第 n 个头开头写 100+n。核对换号之后仍能取回这一项，不能只对首尾号。
            let table = 32 + count * 32
            var data = Data(count: 32 + table + count * 4)
            data.put(0, [1, 32])
            data.put(32, [1, start, start + count - 1, table])
            for i in 0..<count {
                data.put(32 + table + 4 * i, [32 + i * 32])
                data.put(64 + 32 * i, [100 + i])
            }
            try put("rob/mothead_\(group).bin", data)
        }
    }

    func stages(item: Bool = false) throws {
        var sets = [ObjectSet](), meshes = [ObjectMesh](), rows = [StageRow]()
        for (index, name) in stageNames.enumerated() {
            let mesh = name + "_STAR", file = name.lowercased()
            let set = ObjectSet(id: index + 1, name: name, object: file + "_obj.bin", texture: file + "_tex.bin",
                                archive: file + ".farc")
            sets.append(set)
            meshes.append(ObjectMesh(id: 4, set: set.id, name: mesh))
            let model = modelData([(name: mesh, id: 4, materials: [[50]])], textures: [50])
            try archive("objset/" + set.archive, [(set.object, model), (set.texture, textureSet([threeLevelTexture]))])
            var raw = [Int32](repeating: -1, count: 28)
            raw[2] = Int32(set.id)
            raw[3] = Int32(set.id << 16 | 4)
            raw[9] = 50
            rows.append(StageRow(name: name, auth: effects.isEmpty ? "" : "CATPV101", collision: nil,
                                 raw: raw, effects: Data(count: 96), reflect: Data(), refract: Data(),
                                 uids: effects.indices.map { $0 + 12 }))
        }
        try put("objset/mod_obj_db.bin", ObjectDB(sets, meshes).serialized())
        try put("objset/mod_tex_db.bin", textureDB([TextureRow(id: 50, name: "TEX_PV101")]))
        try put("mod_stage_data.bin", stageTable(rows))
        if item {
            let row = ["item_str": "HAND_STAR", "objname": "STGPV101_STAR"]
            try put("mod_hand_item_data.txt", propertyTable([("data", "length", [row])]))
        }
    }

    func auth(_ category: String = "CATPV101") throws {
        let entries = effects.enumerated().map { ($1, 12 + $0, category, 1) }
        try put("auth_3d/mod_auth_3d_db.bin", sceneUIDTable(categories: [category], rows: entries))
        try archive("auth_3d/" + category + ".farc", effects.map { ($0 + ".a3da", Data("uid_name=STGPV101_STAR\n".utf8)) })
    }

    func graphics() throws {
        let names = ["SPR_EDIT_DAY", "SPR_GAM_EFF110"]
        let sheets = names.enumerated().map { SpriteGroup(10 + $0, $1, $1.lowercased() + ".bin", $0) }
        let rows = names.enumerated().map { SpriteRow(50 + $0, $1 + "_IMAGE", $0 << 16) }
        try put("2d/mod_spr_db.bin", SpriteDB(sheets, rows).serialized())
        for sheet in sheets {
            try archive(sceneSheet(sheet.file), [(sheet.file, Data([1]))])
        }
        let group = AetGroup(id: 3, name: "AET_GAM_EFF110", file: "aet_gam_eff110.bin", index: 0, sprites: 11)
        let scene = AetScene(id: 4, name: "AET_GAM_EFF110_MAIN", info: 0)
        try put("2d/mod_aet_db.bin", AetDB(groups: [group], scenes: [scene]).serialized())
        var aet = Data(count: 96)
        aet.put(0, [8, 0])
        aet.put(48, [1, 64])
        aet.put(76, [1, 88])
        aet.put(92, [51])
        try put("2d/aet_gam_eff110.bin", aet)
    }

    func receive() throws -> JSON {
        for (file, rows) in [("mod_pv_db.txt", fields), ("mod_pv_field.txt", extra)] where !rows.isEmpty {
            let url = rom.appendingPathComponent(file)
            var bytes = try exists(url) ? Data(contentsOf: url) : Data()
            for (number, entries) in rows.sorted(by: { $0.key < $1.key }) {
                for entry in entries { bytes.append(contentsOf: "pv_\(number).\(entry)\n".utf8) }
            }
            try bytes.writeFile(url)
        }
        let answer = try f.library.importSource(folder, available: .max, media: f.media, imported: "scene")
        let pack = try #require(answer["packs"].items.first)
        try #require(pack["result"].text == "imported", "\(name) \(pack.pythonString)")
        return pack
    }
}
