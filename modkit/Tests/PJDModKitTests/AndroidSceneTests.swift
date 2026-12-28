import Foundation
import Testing
@testable import PJDModKit

private let ordinaryRevision = "e9f272ab37845220ee974babaa9e85006b429b8e1af51acafc7136782e2fa818"
private let changeRevision = "8e7353ee8d649faefefea50b967cb447b1bdfcbae95e32767d443b93cc6200c4"
private let stage = "field.01.stage=STG_OFFICIAL"
private let motion = "motion.01=PV101_TURN"
private let layer = "rom_switch_dlc/dlc_patch/rom/"

func sceneEvidence(_ directory: URL, preview: JSON, after: JSON, songs: [JSON], files: SongFields) throws {
    let rows: [JSON] = try songs.map { song in
        try ["id": song["id"], "slot": song["slot"], "original": song["original"], "revision": song["revision"]]
    }
    let evidence: JSON = ["preview": preview, "after": after, "songs": .array(rows), "files": .fields(files)]
    try evidence.save(directory.appendingPathComponent("view.json").path)
}

extension SceneFixture {
    func check(_ expected: String, note: String? = nil, revision: String? = nil) throws {
        let pack = try receive()
        if let revision { #expect(try pack["songs"].items[0]["revision"].text == revision, "\(name)") }
        try verify(f.library, expected, note: note)
    }

    func verify(_ library: DeviceLibrary, _ expected: String, note: String? = nil, index: Int = 0) throws {
        let before = try library.list()
        let songs = try before["packs"].items.flatMap { try $0["songs"].items }
            .filter { try $0["status"].text == "ok" && $0["slot"].truth }
            .sorted { try $0["original"].integer < $1["original"].integer }
        let ids = try songs.map { try $0["id"].text }
        let selected = try before["pv"]
        let visible = try ids.map { try selected[$0]["shown"].text }.joined(separator: "+")
        #expect(visible == expected, "\(name) 预览 \(visible) ≠ \(expected)")
        try library.apply(mounted: [])
        let after = try library.list()["pv"]
        #expect(try selected.matches(after), "\(name) 预览与应用不同")
        let shown = try ids.map { try after[$0]["shown"].text }.joined(separator: "+")
        #expect(shown == expected, "\(name) 应用 \(shown) ≠ \(expected)")
        if let note {
            let messages = try ids.flatMap { try after[$0]["notes"].strings }.joined()
            #expect(messages.contains(note), "\(name) 缺提示 \(note) 实际 \(messages)")
        }
        let folder = try appliedFolder(library.root)
        let map = folder.appendingPathComponent("files.map")
        let text = try exists(map) ? String(contentsOf: map, encoding: .utf8) : ""
        #expect(text.contains("/" + layer + "dlc_patch_pv_db.txt\t") == expected.contains("3d"), "\(name)")
        if !expected.contains("3d") {
            // 歌曲层总会写宽精灵总表，场景层只写带前缀的增量。
            let own = text.split(separator: "\n").map { $0.prefix { $0 != "\t" } }
                .filter { $0.hasPrefix("/" + layer) && $0 != "/" + layer + "2d/spr_db.bin" }
            #expect(own.isEmpty, "\(name) 残留场景产物 \(own)")
        }
        if let base = ProcessInfo.processInfo.environment["PJD_SCENE_CASE"] {
            let out = URL(fileURLWithPath: base).appendingPathComponent("\(name)/\(index)")
            var files = SongFields()
            for line in text.split(separator: "\n") {
                let columns = line.split(separator: "\t")
                let key = String(columns[0].dropFirst())
                guard key.hasPrefix(layer) || key == "rom_switch/rom/pv_db.txt" ||
                    key.hasPrefix("rom_switch/rom/movie/") || key.hasPrefix("rom_switch/rom/script/") else { continue }
                let source = try appliedFile(library.root, key)
                try Data(contentsOf: source).writeFile(out.appendingPathComponent(key))
                files[key] = key
            }
            try sceneEvidence(out, preview: selected, after: after, songs: songs, files: files)
        }
    }

    func bytes(_ path: String) throws -> Data {
        try Data(contentsOf: appliedFile(f.mods, layer + path))
    }
}

@Suite(.serialized)
struct AndroidSceneTests {
    @Test func commands() throws {
        let codes = [7, 12, 13, 27, 31, 38, 42, 43, 47, 66, 74, 76, 77, 81]
        let pack = try SceneFixture("allOps", count: codes.count)
        for (index, op) in codes.enumerated() {
            try pack.chart(op, index: index)
            pack.songs([stage], index: index)
        }
        try pack.check(Array(repeating: "3d", count: codes.count).joined(separator: "+"))
    }

    @Test func templates() throws {
        for name in ["fieldOnly", "withoutMovie", "templateMotion", "commandsOnly", "changeField", "changeStill", "pose"] {
            let pack = try SceneFixture(name)
            let command = ["commandsOnly", "pose"].contains(name) ? 7 : name.hasPrefix("change") ? 14 : nil
            try pack.chart(command)
            switch name {
            case "fieldOnly", "changeField": try pack.film(); pack.songs([stage])
            case "templateMotion": pack.songs([motion]); try pack.motions()
            case "pose": pack.songs(["motion.01=CMN_POSE_DEFAULT_T", "motion.02=CMN_MRA00_13_01"])
            case "commandsOnly": break
            default: pack.songs([stage])
            }
            let revision = command == 7 ? sceneRevision : command == 14 ? changeRevision : ordinaryRevision
            let film = name == "fieldOnly" || name == "changeField"
            try pack.check(film ? "movie" : "cover", revision: revision)
        }
    }

    @Test func movies() throws {
        for name in ["only", "onlyMissing", "both", "brokenMovie"] {
            let pack = try SceneFixture(name)
            pack.songs([stage, name.hasPrefix("only") ? "movie_pv_type=ONLY" : "movie_surface=FRONT"])
            if name == "brokenMovie" {
                try pack.put("movie/pv_101.usm", Data(count: 50))
            } else if name != "onlyMissing" { try pack.film() }
            try pack.check(name == "only" ? "movie" : "3d", note: name == "brokenMovie" ? "影片" : nil)
            if name != "only" {
                let row = try looseProperties(pack.bytes("dlc_patch_pv_db.txt"))
                #expect((row["pv_983.movie_file_name"] != nil) == (name == "both"))
            }
        }
    }

    @Test func levels() throws {
        for name in ["levels", "badLevel"] {
            let pack = try SceneFixture(name)
            try pack.chart(14)
            try pack.chart(7, level: "hard")
            let hard = "difficulty.hard.0."
            pack.songs([stage, "difficulty.easy.0.field.01.stage=STG_OFFICIAL",
                        "difficulty.hard.length=1", hard + "edition=" + (name == "levels" ? "0" : "2"),
                        hard + "script_file_name=rom/script/pv_101_hard.dsc", hard + "level=PV_LV_01_0",
                        hard + "field.01.stage=STG_SECOND"])
            try pack.check(name == "levels" ? "3d" : "cover")
        }
    }

    @Test func plain() throws {
        for name in ["plain", "precedence"] {
            let pack = try SceneFixture(name)
            try pack.put("pv_field.txt", Data("""
                pv_001.field.01.stage=FORBIDDEN
                pv_101.field.01.stage=STG_OFFICIAL
                pv_101.field.02.stage=STG_OFFICIAL
                pv_102.field.01.stage=FORBIDDEN
                """.utf8))
            if name == "precedence" {
                try Data("id='precedence'\ninclude=['.','more']\n".utf8)
                    .write(to: pack.folder.appendingPathComponent("config.toml"))
                try Data("pv_101.field.01.stage=STG_SECOND\n".utf8)
                    .writeFile(pack.folder.appendingPathComponent("more/rom/mod_pv_field.txt"))
            } else {
                pack.songs(["song_name=借用", "song_name_reading=B", "date=1", "bpm=120",
                            "song_file_name=rom/sound/song/pv_102.ogg"], index: 1)
            }
            try pack.check("3d")
        }
    }

    @Test func required() throws {
        for (name, field, expected, note) in [
            ("stage", "field.01.stage=STAGE_LOST", "movie", "缺舞台"),
            ("motion", "motion.01=TURN_LOST", "cover", "缺动作"),
            ("back", "field.01.spr_set_back=SPR_EDIT_LOST", "movie", "缺背景图"),
        ] {
            let pack = try SceneFixture(name)
            pack.field([field])
            if expected == "movie" { try pack.film() }
            try pack.check(expected, note: note)
        }
    }

    @Test func unsupported() throws {
        for name in ["encryptedStage", "encryptedMotion", "encryptedBack", "bareStage", "bareBack", "bareItem"] {
            let pack = try SceneFixture(name)
            switch name {
            case "encryptedStage":
                try pack.stages()
                try pack.film()
                try pack.encrypted("objset/stgpv101.farc")
                pack.field(["field.01.stage=STGPV101"])
            case "encryptedMotion":
                try pack.motions()
                try pack.encrypted("rob/mot_PV101.farc", flags: 4)
                pack.songs([motion])
            case "encryptedBack":
                try pack.graphics()
                try pack.encrypted("2d/spr_edit_day.farc")
                pack.field(["field.01.spr_set_back=SPR_EDIT_DAY"])
            case "bareStage":
                try pack.archive("objset/stgpv101.farc", [("stage.bin", Data([1]))])
                pack.songs(["field.01.stage=STGPV101"])
            case "bareBack":
                try pack.archive("2d/spr_edit_day.farc", [("spr_edit_day.bin", Data([1]))])
                pack.field(["field.01.spr_set_back=SPR_EDIT_DAY"])
            default:
                try pack.archive("objset/hand_star.farc", [("star.bin", Data([1]))])
                pack.field([stage, "hand_item.0=HAND_STAR"])
            }
            try pack.check(name == "encryptedStage" ? "movie" : name == "bareItem" ? "3d" : "cover",
                           note: name.hasPrefix("bare") ? "缺登记表" : "加密")
        }
    }

    @Test func bareFiles() throws {
        let pack = try SceneFixture("bareFiles", count: 0)
        let paths = ["objset/stgpv101.farc", "2d/spr_edit_day.farc", "objset/hand_star.farc"]
        for path in paths { try pack.archive(path, [("body.bin", Data([1]))]) }
        try pack.put("unknown.bin", Data([8]))
        let row = try pack.receive()
        #expect(try !row["scene"].boolean && row["resources"].items.isEmpty)
        let skipped = try row["skipped"].items
        var reasons = SongFields()
        for item in skipped {
            for path in try item["paths"].strings { reasons[path] = try item["reason"].text }
        }
        for path in paths { #expect(reasons[path] == "缺登记表，暂时用不了") }
        #expect(reasons["unknown.bin"] == "日版没有这些文件")
        try pack.verify(pack.f.library, "")
        if let base = ProcessInfo.processInfo.environment["PJD_SCENE_CASE"] {
            try JSON.fields(reasons).save(URL(fileURLWithPath: base).appendingPathComponent("bareFiles/reasons.json").path)
        }
    }

    @Test func handMesh() throws {
        let pack = try SceneFixture("handMesh", count: 2)
        try pack.stages()
        let rows = [["item_str": "HAND_STAR", "objname": "STGPV101_STAR"],
                    ["item_str": "HAND_HOLE", "objname": "STGPV101_HOLE"]]
        try pack.put("mod_hand_item_data.txt", propertyTable([("data", "length", rows)]))
        pack.songs([stage, "hand_item.0=HAND_STAR", "hand_item.1=HAND_HOLE"])
        pack.songs([stage, "hand_item.0=HAND_STAR"], index: 1)
        try pack.check("3d+3d", note: "手持道具")
        let table = try looseProperties(pack.bytes("dlc_patch_hand_item_data.txt"))
        #expect(table["data.length"] == "1" && table["data.0.item_str"] == "HAND_STAR")
        let db = try looseProperties(pack.bytes("dlc_patch_pv_db.txt"))
        #expect(db.values.filter { $0 == "HAND_STAR" }.count == 2)
        #expect(!db.values.contains("HAND_HOLE"))
    }

    @Test func optional() throws {
        for name in ["effect", "item", "machine", "badMachine", "omissions"] {
            let pack = try SceneFixture(name)
            pack.songs([stage])
            switch name {
            case "effect": pack.songs(["edit_effect.0=110", "field.01.aet_id_front=AET_GAM_EFF111_MAIN"])
            case "item": pack.songs(["hand_item.0=TALK", "pv_item.0=POLE"])
            case "machine":
                pack.field(["field.01.auth_3d=GONE", "field.01.auth_3d_list.0=GONE2", "field.01.auth_3d_list.1=LIGHT_ONE",
                            "field.01.auth_3d_list.length=2", "field.01.auth_3d_frame_list.0=7",
                            "field.01.auth_3d_frame_list.1=9", "field.01.auth_3d_frame_list.length=2"])
            case "badMachine":
                pack.songs(["field.01.auth_3d=GONE"])
                pack.effects = ["GONE"]
                try pack.auth()
                try pack.put("auth_3d/CATPV101.farc", Data([4]))
            default:
                pack.songs(["field.01.play_eff_list.0=X", "pv_expression.file_name=expr", "effect_se_01=X"])
                try pack.put("light_param/light_pv101.farc", Data([1]))
                try pack.put("material_adjust_param/pv101/example.txt", Data([1]))
            }
            try pack.check("3d")
        }
    }

    @Test func complete() throws {
        for name in ["complete", "disable", "official"] {
            let pack = try SceneFixture(name)
            if name == "official" {
                pack.field([stage, "motion.01=OFFICIAL_TURN", "field.01.spr_set_back=SPR_EDIT_SHARED"])
            } else {
                try pack.motions()
                pack.effects = ["STGPV101_LIGHT"]
                try pack.stages(item: true)
                try pack.auth()
                try pack.graphics()
                pack.field(["field.01.stage=STGPV101", "field.01.auth_3d=STGPV101_LIGHT",
                            "field.01.spr_set_back=SPR_EDIT_DAY", "field.01.aet_id_front=AET_GAM_EFF110_MAIN"])
                pack.songs([motion, "hand_item.0=HAND_STAR", "pv_item.0=STGPV101_STAR"])
            }
            let report = try pack.receive()
            try pack.verify(pack.f.library, "3d")
            if name == "disable" {
                try pack.f.library.setEnabled(report["id"].text, enabled: false)
                try pack.verify(pack.f.library, "", index: 1)
            }
        }
    }

    @Test func brokenMesh() throws {
        let pack = try SceneFixture("brokenMesh")
        try pack.motions()
        pack.songs([motion])
        pack.effects = ["KEEP_A", "INVALID", "KEEP_B"]
        try pack.stages()
        try pack.auth()
        let set = ObjectSet(id: 1, name: "STGPV101", object: "model.bin", texture: "tex.bin", archive: "stgpv101.farc")
        let meshes = [ObjectMesh(id: 4, set: 1, name: "STGPV101_STAR"), ObjectMesh(id: 0, set: 1, name: "STGPV101_FLOOR")]
        try pack.put("objset/mod_obj_db.bin", ObjectDB([set], meshes).serialized())
        let model = modelData([("stgpv101_star", 3890844995, []), ("stgpv101_floor", 0, [])], textures: [50])
        try pack.archive("objset/stgpv101.farc", [("model.bin", model), ("tex.bin", textureSet([threeLevelTexture]))])
        var stage = try stageRows(Data(contentsOf: pack.rom.appendingPathComponent("mod_stage_data.bin")))[0]
        stage.raw[3] = 1 << 16
        try pack.put("mod_stage_data.bin", stageTable([stage]))
        try pack.archive("auth_3d/CATPV101.farc", [
            ("KEEP_A.a3da", Data("uid_name=STGPV101_FLOOR\n".utf8)),
            ("INVALID.a3da", Data("uid_name=STGPV101_STAR\n".utf8)), ("KEEP_B.a3da", Data([2])),
        ])
        let stem = "field.01.auth_3d"
        pack.field(["field.01.stage=STGPV101", stem + "_list.0=KEEP_A", stem + "_list.1=INVALID",
                    stem + "_list.2=KEEP_B", stem + "_list.length=3", stem + "_frame_list.0=3",
                    stem + "_frame_list.1=5", stem + "_frame_list.2=8", stem + "_frame_list.length=3"])
        try pack.check("3d", note: "舞台机关")
        let table = try ObjectDB(pack.bytes("objset/dlc_patch_obj_db.bin"))
        #expect(table.meshes.map(\.id) == [0])
        let effects = try sceneUIDs(pack.bytes("auth_3d/dlc_patch_auth_3d_db.bin"))
        #expect(effects.keys.sorted() == ["KEEP_A", "KEEP_B"])
    }

    @Test func brokenLayer() throws {
        let pack = try SceneFixture("brokenLayer")
        try pack.graphics()
        let effect = AetGroup(id: 3, name: "AET_GAM_PV101", file: "aet_gam_eff110.bin", index: 0, sprites: 11)
        try pack.put("2d/mod_aet_db.bin", AetDB(groups: [effect], scenes: []).serialized())
        var data = try Data(contentsOf: pack.rom.appendingPathComponent("2d/aet_gam_eff110.bin"))
        data.put(92, [3075038359])
        try pack.put("2d/aet_gam_eff110.bin", data)
        pack.songs([stage, "disp2d.set_name=101", "disp2d.aet_name=ANIM"])
        try pack.check("3d", note: "特效")
    }

    @Test func stageReferences() throws {
        for name in ["emptyReflect", "missingReflect", "validReflect", "missingGround"] {
            let ground = name == "missingGround"
            let extra = name == "emptyReflect" || name == "missingReflect"
            let pack = try SceneFixture(name, count: ground ? 2 : 1)
            if extra { pack.stageNames.append("STGPV101_ALT") }
            try pack.stages()
            let db = pack.rom.appendingPathComponent("mod_stage_data.bin")
            var rows = try stageRows(Data(contentsOf: db))
            for i in rows.indices {
                rows[i].raw[7] = rows[i].raw[3]
                rows[i].raw[12] = 91
                rows[i].reflect = Data.words([1, 2, 3])
                rows[i].refract = Data.words([4, 5])
                pack.field(["field.0\(i + 1).stage=" + rows[i].name])
            }
            if extra { rows[0].raw[7] = 1 << 16 | (name == "emptyReflect" ? 65535 : 3) }
            if ground {
                rows[0].raw[3] = 1 << 16 | 9
                pack.field([stage], index: 1)
            }
            try stageTable(rows).write(to: db)
            try pack.check(ground ? "cover+3d" : "3d", note: ground ? "网格" : extra ? "舞台机关" : nil)
            if ground { continue }
            let result = try stageRows(pack.bytes("dlc_patch_stage_data.bin"))
            #expect(result.count == pack.stageNames.count)
            for row in result {
                #expect(row.raw[12] == 91)
                #expect(row.reflect == Data.words([1, 2, 3]) && row.refract == Data.words([4, 5]))
                #expect(row.raw[3] == row.raw[2] << 16 | 4)
                #expect(row.raw[7] == (extra && row.name == "STGPVQ00" ? -1 : row.raw[3]))
            }
        }
    }

    @Test func fourDigits() throws {
        let pack = try SceneFixture("fourDigits", first: 1101)
        pack.stageNames = ["STGPV101", "STGPV1010", "ITMPV1101"]
        try pack.stages()
        pack.effects = ["CAMPV1101_VIEW"]
        try pack.auth("CAMPV1101")
        try pack.put("add_param/pv_1101.adp", Data([9]))
        try pack.put("pv_param/pv1101/dof.txt", Data([10]))
        pack.field(["field.01.stage=STGPV101", "field.02.stage=STGPV1010"])
        pack.songs(["chrcam.0.name=CAMPV1101_VIEW"])
        try pack.check("3d")
    }
}
