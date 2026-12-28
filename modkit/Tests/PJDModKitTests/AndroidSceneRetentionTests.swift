import Foundation
import Testing
@testable import PJDModKit

private let stamp = Data([0x11, 0x22, 0x33, 0x44])

func hasSceneStamp(_ raw: Data) throws -> Bool {
    let archive = try DeviceArchive(raw)
    return archive.names.indices.allSatisfy { archive.stored($0).packed.dropFirst(4).prefix(4) == stamp }
}

// 只改自制库里的上次转换件，已投影给独立读表器的对应文件同步改动。原件不动。
func stampScene(_ root: URL, projected: URL?) throws {
    let location = root.appendingPathComponent("part.json")
    let part = try JSON.read(location.path)
    var changed = [(String, JSON)]()
    for (path, entry) in try part["files"].pairs {
        let file = root.appendingPathComponent("files/" + path)
        var data = try Data(contentsOf: file)
        if path.hasSuffix(".farc") {
            let archive = try DeviceArchive(data)
            if archive.kind == "FArC" {
                var offset = 12
                for name in archive.names {
                    offset += name.utf8.count + 1
                    let start = Int(UInt32(try data.word(offset)).byteSwapped)
                    try #require(data[start] == 0x1f && data[start + 1] == 0x8b)
                    data.replaceSubrange(start + 4..<start + 8, with: stamp)
                    offset += 12
                }
            } else {
                try #require(archive.kind == "FArc" && data.last == 10)
                data[data.count - 1] = 9
            }
        } else if path.hasPrefix("2d/aet_") {
            data[12] = 0x5a
        } else if path.hasPrefix("rob/mothead_") {
            data[28] = 0x5a
        } else {
            changed.append((path, entry))
            continue
        }
        try data.write(to: file)
        if let projected {
            let copy = projected.appendingPathComponent("rom_switch_dlc/dlc_patch/rom/" + path)
            if exists(copy) { try data.write(to: copy) }
        }
        changed.append((path, try entry.merging(["sha256": .string(sha256(data))])))
    }
    try part.merging(["files": .object(changed)]).save(location.path)
}

struct AndroidSceneRetentionTests {
    @Test func retainMixed() throws { try retain("retainMixed", aWhole: false, bWhole: true) }
    @Test func retainSplit() throws { try retain("retainSplit", aWhole: false, bWhole: false) }
    @Test func retainWhole() throws { try retain("retainWhole", aWhole: true, bWhole: true) }
    @Test func retainFull() throws { try retain("retainFull", aWhole: false, bWhole: true) }

    private func retain(_ label: String, aWhole: Bool, bWhole: Bool) throws {
        let first = try SceneFixture(label, first: 701), f = first.f
        let second = try SceneFixture("bbb", count: 2, first: 702)
        try Data("id='aaa'\ninclude=['.']\n".utf8).write(to: first.folder.appendingPathComponent("config.toml"))
        let firstMotion = try action(first, whole: aWhole, mark: 33)
        let secondMotion = try action(second, whole: bWhole, mark: 44)
        first.songs(["motion.01=" + firstMotion])
        var bFields = ["motion.01=" + secondMotion]
        if label == "retainFull" {
            try full(first, second)
            bFields += ["field.01.stage=STGPV101", "field.01.auth_3d=STGPV101_LIGHT",
                        "field.01.spr_set_back=SPR_EDIT_DAY", "field.01.aet_id_front=AET_GAM_EFF110_MAIN",
                        "hand_item.0=HAND_STAR"]
        }
        let fieldText = bFields.map { "pv_702." + $0 + "\n" }.joined()
        try second.put("mod_pv_field.txt", Data(fieldText.utf8))
        let songTable = second.rom.appendingPathComponent("mod_pv_db.txt")
        try (Data(contentsOf: songTable) + Data("pv_703.motion.01=POOL_ONE\n".utf8)).write(to: songTable)
        let a = try first.receive()["id"].text, b = try voiceIntake(f, second.folder)["id"].text
        let light = try f.folder("ccc")
        try f.addFiles(["light_param/B.txt"], to: light)
        let c = try voiceIntake(f, light)["id"].text
        let p = try provider(f)
        let start = [a, b, c, p], reordered = [b, p, c, a]
        var order = start
        var original = ""
        for step in 0...8 {
            if step == 5 {
                let extra = try f.pack("ddd", charts: [1], fields: ["motion.01=POOL_TWO"], first: 704)
                try sceneChart.write(to: extra.appendingPathComponent("rom/script/pv_704_easy.dsc"))
                order.append(try voiceIntake(f, extra)["id"].text)
            }
            if step == 7 {
                try Data("changed".utf8).write(to: light.appendingPathComponent("rom/light_param/B.txt"))
                #expect(try voiceIntake(f, light)["id"].text == c)
            }
            let off: Set<String> = step == 2 ? [c] : step == 3 ? [c, a] : [6, 7].contains(step) ? [p] : []
            let mode = step == 3 ? "3d+3d" : step < 5 ? "3d+3d+3d" :
                off.contains(p) ? "3d+3d+cover+cover" : "3d+3d+3d+3d"
            try first.applied((1...3).contains(step) ? reordered : order, off: off, step: step, mode: mode)
            let key = try AndroidPreview(f.library).key
            let cache = f.mods.appendingPathComponent("cache/" + key + "/ready/scenes")
            if step == 0 {
                original = key
                for id in [a, b, p] { try stampScene(cache.appendingPathComponent(id), projected: first.evidence(step)) }
            }
            if step == 4 { #expect(key == original) }
            if let out = first.evidence(step) {
                let record: JSON = ["key": .string(key)]
                try record.save(out.appendingPathComponent("cache.json").path)
                try FileManager.default.copyItem(at: cache, to: out.appendingPathComponent("cache"))
            }
            for id in [a, b, p] where !off.contains(id) {
                let dir = cache.appendingPathComponent(id + "/files")
                let motions = try inventory(dir.path).filter { $0.hasPrefix("rob/mot_") && $0.hasSuffix(".farc") }
                #expect(motions.count == (id == p && step >= 5 ? 2 : 1))
                for file in motions {
                    let data = try Data(contentsOf: dir.appendingPathComponent(file))
                    let body = try DeviceArchive(data).data(0)
                    let expected = id != p || (step < 6 && body.last == 11)
                    #expect(try hasSceneStamp(data) == expected)
                }
            }
            if step == 6 {
                let idle = try openSceneFixture(f)
                if let out = first.evidence(step) {
                    let removed = !exists(f.mods.appendingPathComponent("cache/" + original))
                    try idle.merging(["removed": .bool(removed)]).save(out.appendingPathComponent("idle.json").path)
                }
                #expect(!exists(f.mods.appendingPathComponent("cache/" + original)))
            }
        }
    }

    private func action(_ pack: SceneFixture, whole: Bool, mark: UInt8) throws -> String {
        pack.group = (whole ? "PV" : "GROUP") + String(pack.first)
        let name = whole ? pack.group + "_TURN" : pack.first == 701 ? "ACTION_A" : "ACTION_B"
        pack.actions = [name]
        if whole { pack.head = (10, 1) }
        pack.body = Data(sceneAction.prefix(32)) + Data(repeating: mark, count: 16)
        try pack.motions()
        return name
    }

    private func provider(_ f: DeviceFixture) throws -> String {
        let pack = try SceneFixture("pool", count: 0)
        var groups = [MotionGroup]()
        for (group, name, mark) in [("FIRST", "POOL_ONE", 11), ("SECOND", "POOL_TWO", 22)] {
            let row = MotionRow(id: groups.count + 10, name: name)
            groups.append(MotionGroup(id: groups.count + 1, name: group, motions: [row]))
            let bytes = Data(sceneAction.prefix(32)) + Data(repeating: UInt8(mark), count: 16)
            try pack.archive("rob/mot_\(group).farc", [("mot_\(group).bin", bytes)])
        }
        try pack.archive("rob/mod_mot_db.farc", [("mot_db.bin", MotionDB(groups: groups, bones: []).serialized())])
        return try voiceIntake(f, pack.folder)["id"].text
    }

    private func full(_ a: SceneFixture, _ b: SceneFixture) throws {
        a.stageNames = ["STG_A"]
        try a.stages()
        try a.put("mod_hand_item_data.txt", propertyTable([("data", "length", [["item_str": "HAND_A", "objname": "STG_A_STAR"]])]))
        try a.put("auth_3d/mod_auth_3d_db.bin", sceneUIDTable(categories: ["ENGINE_A"], rows: [("MACHINE_A", 42, "ENGINE_A", 1)]))
        try a.archive("auth_3d/ENGINE_A.farc", [("MACHINE_A.a3da", Data("uid_name=STG_A_STAR\n".utf8))])
        let sprite = SpriteGroup(8, "SPR_GAM_EFF082", "spr_gam_eff082.bin", 0)
        try a.put("2d/mod_spr_db.bin", SpriteDB([sprite], [SpriteRow(51, "SPR_GAM_EFF082_IMAGE", 0)]).serialized())
        try a.archive("2d/spr_gam_eff082.farc", [(sprite.file, Data([9]))])
        let animated = AetGroup(id: 3, name: "AET_GAM_EFF082", file: "aet_gam_eff082.bin", index: 0, sprites: 8)
        let scene = AetScene(id: 4, name: "AET_GAM_EFF082_MAIN", info: 0)
        try a.put("2d/mod_aet_db.bin", AetDB(groups: [animated], scenes: [scene]).serialized())
        try a.put("2d/aet_gam_eff082.bin", Data(count: 16))
        a.songs(["field.01.stage=STG_A", "field.01.auth_3d=MACHINE_A",
                 "field.01.aet_id_front=AET_GAM_EFF082_MAIN", "hand_item.0=HAND_A"])
        b.effects = ["STGPV101_LIGHT"]
        try b.stages(item: true)
        try b.auth()
        try b.graphics()
        try b.put("light_param/light_pv101.txt", Data("beam=0.4\n".utf8))
    }
}

// SceneFixture 给标准自制底另加了 scenes.json。空闲开库使用清单相同的原始底，核对同一库和 current。
private func openSceneFixture(_ f: DeviceFixture) throws -> JSON {
    let plain = try DeviceFixture()
    let base = plain.root.appendingPathComponent("DeviceBase")
    let original = f.root.appendingPathComponent("DeviceBase/base.json")
    let clean = base.appendingPathComponent("base.json")
    let file = f.mods.appendingPathComponent("current")
    let state = try Data(contentsOf: file)
    let result = try JSON.read(file.path)["result"].text
    try #require(try Data(contentsOf: original) == Data(contentsOf: clean))
    try #require(try digest(original.path) == digest(clean.path))
    try #require(try plain.library.base.doc["kit"].text == f.library.base.doc["kit"].text)
    let view = try withExtendedLifetime(plain) {
        try DeviceLibrary.open(mods: f.mods, base: base, mounted: [], busy: false, kit: nil)
    }
    #expect(try view["state"].text == "ready", "\(view.pythonString)")
    #expect(try view["result"].text == result)
    #expect(try view["messages"].strings.isEmpty)
    #expect(try Data(contentsOf: file) == state)
    return try view.merging(["priorResult": .string(result)])
}

extension AndroidSceneCacheTests {
    @Test func unmarkedLibrary() throws {
        let song = try SceneFixture("unmarkedLibrary"), f = song.f
        song.songs(["motion.01=PV101_TURN"])
        try song.motions()
        try song.check("3d")
        let path = "rob/mot_PVQ00.farc"
        let bytes = try song.bytes(path)
        #expect(try !hasSceneStamp(bytes))
        let view = try DeviceLibrary.open(mods: f.mods, base: f.root.appendingPathComponent("DeviceBase"),
                                          mounted: [], busy: false, kit: nil)
        #expect(try view["state"].text == "base")
        #expect(try view["messages"].strings == ["自制测试底的内容不符"])
        let idle = try openSceneFixture(f)
        #expect(try song.bytes(path) == bytes)
        if let out = song.evidence(0) {
            try view.save(out.appendingPathComponent("additional.json").path)
            try idle.save(out.appendingPathComponent("idle.json").path)
        }
    }
}
