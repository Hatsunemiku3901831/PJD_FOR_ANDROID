import Foundation
import Testing
@testable import PJDModKit

struct AndroidSceneRootTests {
    // 两个根各自的字段和动作都须出现在游戏读取的合表里。冲突键仍取首根。
    @Test func motionAndField() throws {
        let fixture = try DeviceScenesTests(), f = fixture.f, folder = fixture.folder
        try Data("id='scenes'\ninclude=['.','more']\n".utf8).write(to: folder.appendingPathComponent("config.toml"))
        let a = folder.appendingPathComponent("rom"), b = folder.appendingPathComponent("more/rom")
        try Data("pv_101.motion.0=PV101_TURN\n".utf8).writeFile(a.appendingPathComponent("mod_pv_field.txt"))
        try Data("pv_101.motion.0=BAD\npv_101.motion.1=PV101_WAVE\n".utf8)
            .writeFile(b.appendingPathComponent("mod_pv_field.txt"))
        try writeArchive([("mot_PV101_A.bin", [scenePair])],
                         to: a.appendingPathComponent("rob/mot_PV101_A.farc"), compressed: true)
        let first = MotionDB(groups: [
            MotionGroup(id: 1, name: "PV101_A", motions: [MotionRow(id: 10, name: "PV101_TURN")]),
            MotionGroup(id: 2, name: "MISSING", motions: [MotionRow(id: 12, name: "SHADOW")]),
        ], bones: [])
        let second = MotionDB(groups: [
            MotionGroup(id: 1, name: "PV101_A", motions: [MotionRow(id: 10, name: "BAD"),
                                                           MotionRow(id: 11, name: "PV101_JUMP")]),
            MotionGroup(id: 2, name: "PV101_B", motions: [MotionRow(id: 12, name: "PV101_WAVE")]),
        ], bones: [])
        for (root, db) in [(a, first), (b, second)] {
            try writeArchive([("mot_db.bin", [db.serialized()])], to: root.appendingPathComponent("rob/mod_mot_db.farc"),
                             compressed: true)
        }
        let result = try f.library.importSource(folder, available: .max, media: f.media, imported: "now")
        let pack = try #require(result["packs"].items.first)
        #expect(try pack["skipped"].items.isEmpty)
        try f.library.apply(mounted: [])
        let prefix = "rom_switch_dlc/dlc_patch/rom/"
        let table = try Data(contentsOf: appliedFile(f.mods, prefix + "rob/dlc_patch_mot_db.farc"))
        let db = try MotionDB(DeviceArchive(table).member("mot_db.bin"))
        #expect(db.groups.map(\.name) == ["PVQ00_A", "PVQ00_B"])
        #expect(db.groups.flatMap { $0.motions.map(\.name) } == ["PVQ00_TURN", "PVQ00_JUMP", "PVQ00_WAVE"])
        let text = try Data(contentsOf: appliedFile(f.mods, prefix + "dlc_patch_pv_field.txt"))
        let fields = try looseProperties(text)
        #expect(fields["pv_983.motion.0"] == "PVQ00_TURN")
        #expect(fields["pv_983.motion.1"] == "PVQ00_WAVE")
    }

    private func converted(_ f: DeviceFixture, _ folder: URL) throws -> JSON {
        try f.addSceneFacts()
        try Data("id='test'\ninclude=['a','b']\n".utf8).write(to: folder.appendingPathComponent("config.toml"))
        let result = try f.library.importSource(folder, available: .max, media: f.media, imported: "now")
        let pack = try #require(result["packs"].items.first)
        try #require(pack["scene"].boolean == true)
        try f.library.apply(mounted: [])
        let cache = try AndroidPreview(f.library).key
        return try JSON.read(f.mods.appendingPathComponent("cache/\(cache)/ready/scenes/\(pack["id"].text)/rows.json").path)
    }

    @Test func stageAndModels() throws {
        let f = try DeviceFixture(), folder = try f.folder("stage")
        for (id, letter) in [(1, "A"), (2, "B")] {
            let root = folder.appendingPathComponent(letter.lowercased() + "/rom")
            let model = modelData([(name: "MESH_" + letter, id: 7, materials: [])], textures: [50 + id])
            let set = ObjectSet(id: id, name: "SET_" + letter, object: "model.bin", texture: "tex.bin",
                                archive: letter + ".farc")
            try writeArchive([("model.bin", [model]), ("tex.bin", [Data([1])])],
                             to: root.appendingPathComponent("objset/" + set.archive), compressed: true)
            var sets = [set], meshes = [ObjectMesh(id: 7, set: id, name: "MESH_" + letter)]
            var textures = [TextureRow(id: 50 + id, name: "TEX_" + letter)]
            var raw = [Int32](repeating: -1, count: 28)
            raw[2] = Int32(id)
            var stages = [StageRow(name: "STG_" + letter, auth: "CAT_" + letter, collision: nil, raw: raw,
                                   effects: Data(count: 96), reflect: Data(), refract: Data(), uids: [20 + id])]
            var uids = [("UID_" + letter, 20 + id, "CAT_" + letter, id)]
            if id == 1 {
                sets.append(ObjectSet(id: 2, name: "SET_B", object: "x", texture: "y", archive: "absent.farc"))
            } else {
                sets.append(ObjectSet(id: 1, name: "SET_A", object: "model.bin", texture: "tex.bin", archive: "B.farc"))
                meshes.append(ObjectMesh(id: 7, set: 1, name: "BAD"))
                textures.append(TextureRow(id: 51, name: "BAD"))
                var duplicate = stages[0]
                duplicate.name = "STG_A"
                stages.append(duplicate)
                uids.append(("BAD", 21, "CAT_B", 77))
            }
            try ObjectDB(sets, meshes).serialized().writeFile(root.appendingPathComponent("objset/mod_obj_db.bin"))
            try textureDB(textures).writeFile(root.appendingPathComponent("objset/mod_tex_db.bin"))
            try stageTable(stages).writeFile(root.appendingPathComponent("mod_stage_data.bin"))
            try sceneUIDTable(categories: ["CAT_" + letter], rows: uids)
                .writeFile(root.appendingPathComponent("auth_3d/mod_auth_3d_db.bin"))
            try writeArchive([("UID_\(letter).a3da", [Data([1])]), ("BAD.a3da", [Data([2])])],
                             to: root.appendingPathComponent("auth_3d/CAT_\(letter).farc"), compressed: true)
        }
        let rows = try converted(f, folder), assets = try rows["assets"]
        #expect(try assets.pairs.map(\.0).sorted() == ["auth:CAT_A", "auth:CAT_B", "set:SET_A", "set:SET_B",
                                                        "stage:STG_A", "stage:STG_B"])
        #expect(try rows["textures"].fields.values.sorted() == ["TEX_A", "TEX_B"])
        for letter in ["A", "B"] {
            #expect(try assets["stage:STG_" + letter]["auth"].text == "CAT_" + letter)
            #expect(try assets["set:SET_" + letter]["meshes"].items.map { try $0.items[1].text } == ["MESH_" + letter])
            #expect(try assets["auth:CAT_" + letter]["uids"].items.map { try $0.items[0].text } == ["UID_" + letter])
        }
    }

    @Test func animationAndSheets() throws {
        let f = try DeviceFixture(), folder = try f.folder("effects")
        // 首根没有公共特效，次根才有。两份表的本地组下标都从 0 开始。
        for (id, letter) in [(1, "a"), (2, "b")] {
            let root = folder.appendingPathComponent(letter + "/rom/2d")
            let sprites = SpriteDB([SpriteGroup(id, "SPR_" + letter, "spr_\(letter).bin", 0)],
                                   [SpriteRow(id + 10, "IMAGE_" + letter, 0)])
            try sprites.serialized().writeFile(root.appendingPathComponent("mod_spr_db.bin"))
            try writeArchive([("spr_\(letter).bin", [Data([1])])], to: root.appendingPathComponent("spr_\(letter).farc"),
                             compressed: true)
            let name = id == 1 ? "PRIVATE" : "AET_GAM_EFF020"
            let aet = AetDB(groups: [AetGroup(id: id, name: name, file: "aet_\(letter).bin", index: 0, sprites: id)],
                            scenes: [AetScene(id: id + 20, name: "SCENE_" + letter, info: 0)])
            try aet.serialized().writeFile(root.appendingPathComponent("mod_aet_db.bin"))
            try Data(count: 16).writeFile(root.appendingPathComponent("aet_\(letter).bin"))
        }
        let rows = try converted(f, folder), asset = try rows["assets"]["aet:AET_GAM_EFF020"]
        #expect(try asset["images"].items.map { try $0.items[1].text } == ["IMAGE_b"])
        #expect(try asset["scenes"].items.map { try $0.items[1].text } == ["SCENE_b"])
    }
}
