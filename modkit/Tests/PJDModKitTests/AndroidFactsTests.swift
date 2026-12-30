import Foundation
import Testing
@testable import PJDModKit

final class AndroidFactsTests {
    private let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)

    deinit { try? FileManager.default.removeItem(at: root) }

    @Test func officialNumbersAndInstalledScenes() throws {
        let main = try image("romfs", fixture())
        let more = try image("2", [
            "rom_switch_dlc/dlc2/rom/objset/STAGE.farc": Data(),
            "rom_switch_dlc/dlc2/rom/auth_3d/light.farc": try farcPack("blue", Data([1])),
            "rom_switch_dlc/dlc2/rom/2d/spr_name.farc": Data(),
            "rom_switch_dlc/dlc2/rom/2d/aet_name.bin": Data(),
            "rom_switch_dlc/dlc2/rom/rob/mot_demo.farc": Data(),
            "rom_switch_dlc/dlc2/rom/dlc2_module_info.txt": Data("module.0=4\ncustomize_item.0=7\n".utf8),
        ])
        let body = try AndroidFacts([main], rules: rules)
        let both = try AndroidFacts([main, more], rules: rules)
        for facts in [body, both] {
            #expect(facts.songMax == 1234)
            #expect(facts.occupied == [1, 2, 6, 9])
            #expect(try facts.assets["modules"].items.map { try $0.integer } == [1, 2, 4])
            #expect(try facts.assets["customs"].items.map { try $0.integer } == [0, 5, 7])
            #expect(try facts.assets["categories"].strings == ["air"])
        }
        #expect(body.paths.count == main.image.paths.count)
        #expect(both.paths.count == body.paths.count + 6)
        #expect(try both.assets["archives"]["auth_3d/light.farc"].strings == ["blue"])
        for (key, name) in [("stages", "STAGE"), ("auth3d", "LIGHT"), ("backs", "SPR_EDIT_DEMO"),
                            ("aets", "AET_EDIT_DEMO"), ("motions", "WALK")] {
            #expect(try body.scenes[key].strings.isEmpty)
            #expect(try both.scenes[key].strings == [name])
        }
        let reversed = try AndroidFacts([more, main], rules: rules)
        #expect(reversed.paths == both.paths)
        #expect(try reversed.assets.matches(both.assets))
        #expect(try reversed.scenes.matches(both.scenes))
    }

    @Test func readsOnlyTheDirectory() throws {
        let names = (0..<200).map { String(format: "original-name-%03d.bin", $0) }
        let archive = try farcData("FArc", names.map { ($0, Data(count: 128)) }, gzip: false)
        var reads = 0
        let found = try DeviceArchive.memberNames(size: archive.count) { offset, count in
            reads += count
            return try archive.part(offset, count)
        }
        #expect(found == names)
        #expect(reads == Int(UInt32(try archive.word(4)).byteSwapped) + 8)
        #expect(throws: ModKitError.self) {
            try DeviceArchive.memberNames(size: archive.count - 1) { try archive.part($0, $1) }
        }
        let locked = try farcData("FARC", [("locked", Data([1]))], gzip: false, flags: 4)
        let error = #expect(throws: ModKitError.self) {
            try DeviceArchive.memberNames(size: locked.count) { try locked.part($0, $1) }
        }
        #expect(error?.message == "归档是加密的")
    }

    private func image(_ name: String, _ files: [String: Data]) throws -> (name: String, image: AndroidRomImage) {
        let file = root.appendingPathComponent(name + ".img")
        try androidRomFixture(files).writeFile(file)
        return try (name, AndroidRomImage(file))
    }

    private var rules: JSON {
        ["pools": [
            "SONG": ["max": .int(1234), "occupied": .array([.array([.int(1), .int(2)]), .array([.int(6), .int(6)])]),
                     "reserved": .array([.int(2), .int(9)])],
            "MODULE": ["occupied": .array([.array([.int(4), .int(4)])]), "reserved": .array([])],
            "ITEM": ["occupied": .array([.array([.int(7), .int(7)])]), "reserved": .array([])],
        ]]
    }

    private func fixture() throws -> [String: Data] {
        let sw = "rom_switch/rom/", cn = "rom_switch_cn/rom/", extra = "rom_ps4_dlc/rom/"
        let costumes = try farcPack("mikitm_tbl.txt", Data("cos.0.id=1\nitem.0.no=2\n".utf8))
        let stage = ObjectSet(id: 1, name: "SET", object: "obj", texture: "tex", archive: "stage.farc")
        let models = ObjectDB([stage], []).serialized()
        let textures = textureDB([TextureRow(id: 42, name: "TEX")])
        var raw = [Int32](repeating: 0, count: 28)
        raw[2] = 1
        let row = StageRow(name: "STAGE", auth: "A", collision: nil, raw: raw, effects: Data(count: 96),
                           reflect: Data(), refract: Data(), uids: [])
        let sprites = [SpriteGroup(1, "SPR_SEL_MD002CMN", "a.bin", 0),
                       SpriteGroup(2, "SPR_CMNITM_THMB005", "b.bin", 1),
                       SpriteGroup(3, "SPR_EDIT_DEMO", "spr_name.bin", 2)]
        let aet = AetGroup(id: 4, name: "AET_EDIT_DEMO", file: "aet_name.bin", index: 0, sprites: 3)
        let motion = MotionGroup(id: 1, name: "DEMO", motions: [MotionRow(id: 1, name: "WALK")])
        return try [
            sw + "gm_module_tbl.farc": farcPack("gm_module_id.bin", Data("module.0.id=1\n".utf8)),
            sw + "gm_customize_item_tbl.farc": farcPack("gm_customize_item_id.bin", Data("cstm_item.0.id=0\n".utf8)),
            sw + "chritm_prop.farc": costumes, "rom_ps4_patch/rom/chritm_prop.farc": costumes,
            extra + "mdata_chritm_prop.farc": costumes,
            sw + "objset/obj_db.bin": models, extra + "objset/mdata_obj_db.bin": models,
            sw + "objset/tex_db.bin": textures, extra + "objset/mdata_tex_db.bin": textures,
            sw + "skin_param/osage_setting.txt": Data("cat.0.name=air\n".utf8),
            sw + "stage_data.bin": stageTable([row]),
            sw + "auth_3d/auth_3d_db.bin": sceneUIDTable(categories: ["LIGHT"], rows: [("LIGHT", 2, "LIGHT", 4)]),
            sw + "rob/mot_db.farc": farcPack("mot_db.bin", MotionDB(groups: [motion], bones: ["BODY"]).serialized()),
            cn + "2d/spr_db.bin": SpriteDB(sprites, []).serialized(),
            cn + "2d/aet_db.bin": AetDB(groups: [aet], scenes: []).serialized(),
            sw + "2d/spr_sel_pvtmb.farc": Data("不要读取".utf8),
        ]
    }
}
