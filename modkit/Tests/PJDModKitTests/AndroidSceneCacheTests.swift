import Foundation
import Testing
@testable import PJDModKit

struct AndroidSceneCacheTests {
    @Test func catalog() throws {
        let song = try SceneFixture("catalogSong", first: 701), f = song.f
        song.songs(["field.01.stage=STGPV101", "hand_item.0=HAND_STAR"])
        let main = try song.receive()["id"].text
        let source = try SceneFixture("catalogSource", count: 0)
        source.effects = ["STGPV101_LIGHT"]
        try source.stages(item: true)
        try source.auth()
        try source.graphics()
        try source.motions()
        let id = try voiceIntake(f, source.folder)["id"].text
        let used = ["stage:STGPV101", "set:STGPV101", "auth:CATPV101", "item:HAND_STAR"]
        let listed = used + ["aet:AET_GAM_EFF110", "back:SPR_EDIT_DAY", "motion:PV101_TURN"]
        for (step, enabled) in [false, true, false, true].enumerated() {
            try f.library.setEnabled(main, enabled: enabled)
            try song.verify(f.library, enabled ? "3d" : "", index: step)
            let cache = try AndroidPreview(f.library).key
            let root = f.mods.appendingPathComponent("cache/\(cache)/ready/scenes/\(id)")
            let part = try JSON.read(root.appendingPathComponent("part.json").path)
            let table = try JSON.read(root.appendingPathComponent("rows.json").path)
            let entries = Set(enabled ? used : listed)
            #expect(try Set(part["assets"].pairs.map(\.0)) == entries)
            #expect(try Set(table["assets"].pairs.map(\.0)) == entries)
            #expect(try table["assets"]["item:HAND_STAR"]["row"]["objname"].text == "STGPV101_STAR")
            let paths = try inventory(root.path).filter { $0.hasPrefix("files/") }
            let expected = ["files/auth_3d/CATPV101.farc", "files/objset/stgpv101.farc"]
            #expect(paths == (enabled ? expected : []))
            #expect(try part["files"].pairs.count == (enabled ? 2 : 0))
            #expect((part.get("reuse") != nil) == enabled)
        }
    }

    @Test func handItemNames() throws {
        let a = try SceneFixture("item-a", first: 701)
        let b = try SceneFixture("item-b", first: 702)
        for source in [a, b] {
            try source.stages(item: true)
            let text = "pv_\(source.first).field.01.stage=STGPV101\npv_\(source.first).hand_item.0=HAND_STAR\n"
            try source.put("mod_pv_field.txt", Data(text.utf8))
            try voiceIntake(a.f, source.folder)
        }
        try a.verify(a.f.library, "3d+3d")
        let rows = try propertyGroup(looseProperties(a.bytes("dlc_patch_hand_item_data.txt")), "data")
        let fields = try looseProperties(a.bytes("dlc_patch_pv_field.txt"))
        #expect(Set(rows.values.compactMap { $0["uid"] }) == ["1000", "1001"])
        for slot in [983, 984] {
            let stage = try #require(fields["pv_\(slot).field.01.stage"])
            let item = try #require(fields["pv_\(slot).hand_item.0"])
            let matches = rows.values.filter { $0["item_str"] == item }
            #expect(matches.count == 1)
            #expect(matches.first?["objname"] == stage + "_STAR")
        }
    }

    @Test func shiftedNumbers() throws {
        // 甲只含拆段动作。停用甲后乙沿用整组名、编号和带标记的实物。
        let a = try SceneFixture("aaa", first: 701)
        let b = try SceneFixture("bbb", first: 702)
        func install(_ pack: SceneFixture, _ group: String) throws -> String {
            pack.group = group
            pack.actions = [group + "_TURN"]
            try pack.motions()
            let row = "pv_\(pack.first).motion.01=\(pack.actions[0])\n"
            try pack.put("mod_pv_field.txt", Data(row.utf8))
            return try voiceIntake(a.f, pack.folder)["id"].text
        }
        let first = try install(a, "GROUP701")
        let second = try install(b, "PV702")
        var before: Data?
        for (step, on) in [true, false].enumerated() {
            if !on { try a.f.library.setEnabled(first, enabled: false) }
            try a.verify(a.f.library, on ? "3d+3d" : "3d", index: step)
            let raw = try DeviceArchive(a.bytes("rob/dlc_patch_mot_db.farc")).member("mot_db.bin")
            let groups = try MotionDB(raw).groups
            let group = try #require(groups.first { $0.name == "PVQ00" })
            #expect(group.id == 2001)
            #expect(group.motions == [MotionRow(id: 8001, name: "PVQ00_TURN")])
            let path = "rom_switch_dlc/dlc_patch/rom/rob/mot_PVQ00.farc"
            let file = try appliedFile(a.f.mods, path)
            if on {
                let key = try AndroidPreview(a.f.library).key
                let root = a.f.mods.appendingPathComponent("cache/\(key)/ready/scenes/" + second)
                try stampScene(root, projected: nil)
            }
            let bytes = try Data(contentsOf: file)
            let archive = try DeviceArchive(bytes)
            #expect(try archive.member("mot_PVQ00.bin") == sceneAction)
            #expect(try hasSceneStamp(bytes))
            if let before { #expect(before == bytes) }
            before = bytes
        }
    }
}

extension AndroidSceneCacheTests {
    @Test func privateOrigin() throws {
        let one = try SceneFixture("originA", first: 701)
        let two = try SceneFixture("originB", first: 702)
        let motion = "PV701_PV702_TURN"
        one.songs(["motion.01=" + motion])
        let a = try one.receive()["id"].text
        two.group = "GROUP"
        two.actions = [motion]
        try two.motions()
        try two.put("mod_pv_field.txt", Data("pv_702.motion.01=\(motion)\n".utf8))
        let b = try voiceIntake(one.f, two.folder)["id"].text
        let library = one.f.library
        for (step, order) in [[a, b], [b, a]].enumerated() {
            try library.setOrder(order)
            try one.verify(library, "cover+3d", index: step)
            let pv = try library.list()["pv"]
            let reason = "缺动作 \(motion)，先用别的背景。请在歌曲所在包补齐动作 \(motion)"
            #expect(try pv[a + "-701"]["notes"].strings == [reason])
            #expect(try pv[b + "-702"]["notes"].strings.isEmpty)
        }
    }
}

extension AndroidSceneCacheTests {
    @Test func reserveNames() throws {
        let b = try SceneFixture("bbb", first: 702)
        let a = try SceneFixture("aaa", first: 701)
        func add(_ source: SceneFixture) throws -> String {
            source.stageNames = ["STG_A"]
            try source.stages()
            let field = "pv_\(source.first).field.01.stage=STG_A\n"
            try source.put("mod_pv_field.txt", Data(field.utf8))
            return try voiceIntake(b.f, source.folder)["id"].text
        }
        let old = try add(b)
        try b.verify(b.f.library, "3d")
        let original = try AndroidPreview(b.f.library).key
        try stampScene(b.f.mods.appendingPathComponent("cache/\(original)/ready/scenes/" + old), projected: nil)
        let added = try add(a)
        let path = "objset/stg_a.farc"
        #expect(try Data(contentsOf: a.rom.appendingPathComponent(path)) == Data(contentsOf: b.rom.appendingPathComponent(path)))
        try b.f.library.setOrder([added, old])
        try b.verify(b.f.library, "3d+3d", index: 1)
        let fields = try looseProperties(b.bytes("dlc_patch_pv_field.txt"))
        #expect(fields["pv_983.field.01.stage"] == "STG_A")
        #expect(fields["pv_984.field.01.stage"] != "STG_A")
        let stages = try stageRows(b.bytes("dlc_patch_stage_data.bin"))
        let objects = try ObjectDB(b.bytes("objset/dlc_patch_obj_db.bin"))
        for (slot, id, image) in [(983, 10000, 200000), (984, 10001, 200001)] {
            let name = try #require(fields["pv_\(slot).field.01.stage"])
            let entry = try #require(stages.first { $0.name == name })
            #expect(entry.raw[2] == id && entry.raw[9] == image)
            let model = try #require(objects.sets.first { $0.id == entry.raw[2] })
            let data = try b.bytes("objset/" + model.archive)
            let body = try DeviceModel(DeviceArchive(data).member(model.object))
            #expect(body.textures == [image])
            #expect(try hasSceneStamp(data) == (slot == 983))
        }
    }

    @Test func damagedHead() throws {
        let pack = try SceneFixture("damagedHead")
        pack.head = (10, 1)
        try pack.motions()
        pack.songs(["motion.01=PV101_TURN"])
        let id = try pack.receive()["id"].text
        try pack.verify(pack.f.library, "3d")
        let key = try AndroidPreview(pack.f.library).key
        let cache = pack.f.mods.appendingPathComponent("cache/\(key)/ready/scenes/" + id)
        let path = "rob/mothead_PVQ00.bin"
        let head = try pack.bytes(path)
        try stampScene(cache, projected: nil)
        let file = cache.appendingPathComponent("files/" + path)
        try Data(head.dropLast()).write(to: file)
        try pack.verify(pack.f.library, "3d", index: 1)
        #expect(try pack.bytes(path) == head)
        #expect(try hasSceneStamp(pack.bytes("rob/mot_PVQ00.farc")))
    }

    @Test func registeredWord() throws {
        let old = try SceneFixture("oldWord", first: 701)
        old.stageNames = ["STG_A", "STGPV202"]
        try old.stages()
        try old.put("auth_3d/mod_auth_3d_db.bin",
                    sceneUIDTable(categories: ["ENGINE"], rows: [("MACHINE", 20, "ENGINE", 1)]))
        let first = Data("title=STGPV202\n".utf8)
        try old.archive("auth_3d/ENGINE.farc", [("MACHINE.a3da", first)])
        old.songs(["field.01.stage=STG_A", "field.01.auth_3d=MACHINE"])
        let id = try old.receive()["id"].text
        let path = "auth_3d/ENGINE.farc"
        try old.verify(old.f.library, "3d")
        #expect(try DeviceArchive(old.bytes(path)).member("MACHINE.a3da") == first)
        let previous = try AndroidPreview(old.f.library).key
        try stampScene(old.f.mods.appendingPathComponent("cache/\(previous)/ready/scenes/" + id), projected: nil)
        let other = try old.f.pack("borrowStage", charts: [1], fields: ["field.01.stage=STGPV202"], first: 702)
        try sceneChart.write(to: other.appendingPathComponent("rom/script/pv_702_easy.dsc"))
        try voiceIntake(old.f, other)
        try old.verify(old.f.library, "3d+3d", index: 1)
        let table = try looseProperties(old.bytes("dlc_patch_pv_db.txt"))
        #expect(table["pv_984.field.01.stage"] == "STGPVQ00")
        #expect(try DeviceArchive(old.bytes(path)).member("MACHINE.a3da") == Data("title=STGPVQ00\n".utf8))
        #expect(try hasSceneStamp(old.bytes("objset/stg_a.farc")))
    }
}

// 两个请求引用同一份原件和同一个底，只有使用方式和选中的歌会改变。
extension AndroidSceneCacheTests {
    @Test func partialMotion() throws {
        let pack = try SceneFixture("partialMotion"), library = pack.f.library
        pack.group = "PV101"
        pack.actions = ["TURN"]
        pack.head = (9, 2)
        try pack.motions()
        pack.songs(["motion.01=TURN"])
        _ = try pack.receive()
        // 公共目录单查第 10 号动作时能找到对应头，整组第一项却与第 9 号头错位。
        let preview = try AndroidPreview(library)
        let source = try #require(preview.sources().packs.first)
        let doc = try source.doc.merging(["songs": .array([])])
        let one = try SceneRequest(source.input, doc: doc, songs: [], out: nil)
        let facts = try SceneFacts(library.base.files, library.catalog.facts())
        let catalog = try convertScenes([one], facts: facts, reuse: SceneReuse(preview)) { _, _, _, _ in }
        let row = try #require(catalog[source.input.id])
        #expect(try row.part["assets"].get("motion:TURN") != nil)
        try pack.verify(library, "cover", note: "动作头错位")
    }

    @Test func faceMotion() throws {
        let pack = try SceneFixture("faceMotion"), library = pack.f.library
        let groups = [
            MotionGroup(id: 1, name: "PV101", motions: [MotionRow(id: 10, name: "TURN")]),
            MotionGroup(id: 2, name: "PV101_FACE", motions: [MotionRow(id: 11, name: "MIK_FACE_TURN")]),
        ]
        try pack.archive("rob/mod_mot_db.farc", [("mot_db.bin", MotionDB(groups: groups, bones: []).serialized())])
        for group in groups {
            try pack.archive("rob/mot_\(group.name).farc", [("mot_\(group.name).bin", sceneAction)])
        }
        pack.songs(["motion.01=TURN"])
        _ = try pack.receive()
        _ = try library.list()
        try pack.verify(library, "3d")
        let table = try DeviceArchive(pack.bytes("rob/dlc_patch_mot_db.farc")).member("mot_db.bin")
        let motions = try MotionDB(table).groups.flatMap(\.motions)
        #expect(Set(motions.map(\.name)) == ["TURN", "MIK_FACE_TURN"])
    }

    @Test func unlistedMember() throws {
        let pack = try SceneFixture("unlistedMember")
        pack.effects = ["CUE"]
        try pack.auth()
        let path = "auth_3d/CATPV101.farc"
        try pack.archive(path, [("CUE.a3da", Data([1])), ("unused.bin", Data([2]))])
        var data = try Data(contentsOf: pack.rom.appendingPathComponent(path))
        data[data.count - 1] ^= 1
        try pack.put(path, data)
        let archive = try DeviceArchive(data)
        #expect(try archive.member("CUE.a3da") == Data([1]))
        #expect(throws: ModKitError.self) { try archive.member("unused.bin") }
        pack.songs(["field.01.stage=STG_OFFICIAL", "field.01.auth_3d=CUE"])
        try pack.check("cover", note: "归档不完整")
    }
}
