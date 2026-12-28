import Foundation
import Testing
@testable import PJDModKit

// 每个包使用同一原号、同一登记名，只有动作或模型的正文标明实际来源。
private func action(_ mark: UInt8) -> Data {
    Data.words([32, 36, 40, 44, 0, 0, 0, 0]) + Data(repeating: mark, count: 16)
}

extension SceneFixture {
    func provide(_ name: String, mark: UInt8) throws {
        group = "GROUP"
        actions = [name]
        body = action(mark)
        try motions()
    }

    func applied(_ order: [String], off: Set<String> = [], step: Int, mode: String, note: String? = nil,
                 limits: SceneLimits? = nil) throws {
        var library = f.library
        if let limits { library.sceneLimits = limits }
        let plan = try library.plans()
        if plan.order != order { try library.setOrder(order) }
        let prior = plan.disabled
        for id in order where prior.contains(id) != off.contains(id) {
            try library.setEnabled(id, enabled: !off.contains(id))
        }
        try verify(library, mode, note: note, index: step)
        if let out = evidence(step) {
            let current = try library.plans()
            let state: JSON = ["order": .strings(current.order), "disabled": .strings(current.disabled.sorted())]
            try state.save(out.appendingPathComponent("order.json").path)
            try voiceRoster(f).writeFile(out.appendingPathComponent("tables/roster.tsv"))
            if let limits { try limits.doc.save(out.appendingPathComponent("limits.json").path) }
        }
    }

    func evidence(_ step: Int) -> URL? {
        ProcessInfo.processInfo.environment["PJD_SCENE_CASE"].map {
            URL(fileURLWithPath: $0).appendingPathComponent("\(name)/\(step)")
        }
    }

    func selectedAction(_ expected: String, _ mark: UInt8?) throws {
        let map = try String(contentsOf: appliedFolder(f.mods).appendingPathComponent("files.map"), encoding: .utf8)
        let present = map.contains("/dlc_patch_pv_db.txt\t")
        #expect(present)
        guard present else { return }
        let fields = try looseProperties(bytes("dlc_patch_pv_db.txt"))
        #expect(fields["pv_983.motion.01"] == expected)
        let path = "rob/dlc_patch_mot_db.farc"
        guard let mark else {
            #expect(!map.contains("/" + path + "\t"))
            return
        }
        let groups = try MotionDB(DeviceArchive(bytes(path)).member("mot_db.bin")).groups
        #expect(groups.flatMap(\.motions).map(\.name) == [expected])
        let name = try #require(groups.first?.name)
        let archive = try DeviceArchive(bytes("rob/mot_\(name).farc"))
        #expect(try archive.member("mot_\(name).bin") == action(mark))
    }
}

struct AndroidSceneSharingTests {
    @Test func own() throws { try supply("own", "PV701_TURN") }
    @Test func ownSeparated() throws { try supply("ownSeparated", "pV_701_TURN") }
    @Test func ownLong() throws { try supply("ownLong", "PV7010_TURN") }
    @Test func boundary() throws { try supply("boundary", "PV7010_TURN") }
    @Test func shared() throws { try supply("shared", "SHARED_TURN") }
    @Test func localFirst() throws { try supply("localFirst", "LOCAL_TURN") }
    @Test func officialFirst() throws { try supply("officialFirst", "OFFICIAL_TURN") }

    private func supply(_ test: String, _ motion: String) throws {
        let pack = try SceneFixture(test, first: 701), f = pack.f
        pack.songs(["motion.01=" + motion])
        let own = test.hasPrefix("own")
        if own {
            let facts = f.library.base.files.appendingPathComponent("scenes.json")
            try JSON.read(facts.path).merging(["motions": .strings([motion])]).save(facts.path)
        }
        if test == "ownLong" {
            // 归属看全包自带谱，不只看眼前引用动作的 701。
            let extra = try f.pack("extra", charts: [1], first: 7010).appendingPathComponent("rom")
            let db = pack.rom.appendingPathComponent("mod_pv_db.txt")
            try (Data(contentsOf: db) + Data(contentsOf: extra.appendingPathComponent("mod_pv_db.txt"))).write(to: db)
            for path in ["script/pv_7010_easy.dsc", "sound/song/pv_7010.ogg", "2d/spr_sel_pv7010.farc"] {
                try pack.put(path, Data(contentsOf: extra.appendingPathComponent(path)))
            }
        }
        let local = test == "localFirst" || test == "officialFirst"
        if local { try pack.provide(motion, mark: 33) }
        let main = try pack.receive()["id"].text
        let mixed = test == "shared"
        func other(_ name: String, pv: Int, mark: UInt8) throws -> String {
            let supply = try SceneFixture(name, count: mixed ? 1 : 0, first: pv)
            if mixed { try supply.chart(nil) }
            try supply.provide(motion, mark: mark)
            return try voiceIntake(f, supply.folder)["id"].text
        }
        let a = try other("source-a", pv: 711, mark: 11)
        let b = try other("source-b", pv: 712, mark: 22)
        let orders = [[main, a, b], [main, b, a], [main, b, a], [main, a, b], [main, a, b]]
        let disabled: [Set<String>] = [[], [], [a], [b], [a, b]]
        let marks: [UInt8?] = [11, 22, 22, 11, nil]
        for (step, order) in orders.enumerated() {
            let chosen = !own && (local || step < 4)
            let otherSongs = mixed ? 2 - disabled[step].count : test == "ownLong" ? 1 : 0
            let mode = (chosen ? "3d" : "cover") + String(repeating: "+cover", count: otherSongs)
            try pack.applied(order, off: disabled[step], step: step, mode: mode, note: chosen ? nil : "缺动作")
            if own {
                let notes = try f.library.list()["pv"][main + "-701"]["notes"].strings
                #expect(notes == ["缺动作 \(motion)，先用别的背景。请在歌曲所在包补齐动作 \(motion)"])
            }
            if chosen {
                let mark: UInt8? = test == "officialFirst" ? nil : local ? 33 : marks[step]
                try pack.selectedAction(motion, mark)
            }
        }
    }

    @Test func collision() throws {
        let pack = try SceneFixture("collision", first: 701)
        let next = try SceneFixture("source-a", first: 702)
        func stage(_ source: SceneFixture, mark: UInt8) throws -> String {
            source.stageNames = ["STG_A"]
            try source.stages()
            let model = modelData([(name: "STG_A_STAR", id: 4, materials: [[50]])], textures: [50])
            try source.archive("objset/stg_a.farc", [
                ("stg_a_obj.bin", model + Data(repeating: mark, count: 16)),
                ("stg_a_tex.bin", textureSet([threeLevelTexture])),
            ])
            let field = "pv_\(source.first).field.01.stage=STG_A\n"
            try source.put("mod_pv_field.txt", Data(field.utf8))
            return try voiceIntake(pack.f, source.folder)["id"].text
        }
        let main = try stage(pack, mark: 33), a = try stage(next, mark: 11)
        let orders = [[main, a], [a, main], [a, main], [main, a]]
        let disabled: [Set<String>] = [[], [], [main], [a]]
        for (step, order) in orders.enumerated() {
            let count = step < 2 ? 2 : 1
            try pack.applied(order, off: disabled[step], step: step, mode: count == 2 ? "3d+3d" : "3d")
            let fields = try looseProperties(pack.bytes("dlc_patch_pv_field.txt"))
            let rows = try stageRows(pack.bytes("dlc_patch_stage_data.bin"))
            let models = try ObjectDB(pack.bytes("objset/dlc_patch_obj_db.bin"))
            #expect(Set(rows.map(\.name)).count == count)
            #expect(Set(models.sets.map(\.id)).count == count)
            #expect(Set(models.sets.map(\.name)).count == count)
            for (id, slot, mark) in [(main, 983, 33), (a, 984, 11)] where !disabled[step].contains(id) {
                let name = try #require(fields["pv_\(slot).field.01.stage"])
                let row = try #require(rows.first { $0.name == name })
                let set = try #require(models.sets.first { $0.id == row.raw[2] })
                #expect(row.raw[3] == set.id << 16 | 4)
                let data = try DeviceArchive(pack.bytes("objset/" + set.archive)).member(set.object)
                #expect(data.suffix(16) == Data(repeating: UInt8(mark), count: 16))
            }
        }
    }

    @Test func reuse() throws {
        let pack = try SceneFixture("reuse", first: 701), f = pack.f
        pack.songs(["motion.01=REUSE_TURN"])
        let main = try pack.receive()["id"].text
        let source = try SceneFixture("source-a", count: 0)
        func register(swap: Bool) throws -> String {
            let names = swap ? ["NEVER_TURN", "REUSE_TURN"] : ["REUSE_TURN", "NEVER_TURN"]
            let groups = ["USED_UNUSED_A", "USED_UNUSED_B"].enumerated().map { index, group in
                MotionGroup(id: index + 1, name: group, motions: [MotionRow(id: index + 10, name: names[index])])
            }
            let table = MotionDB(groups: groups, bones: []).serialized()
            try source.archive("rob/mod_mot_db.farc", [("mot_db.bin", table)])
            return try voiceIntake(f, source.folder)["id"].text
        }
        for (group, mark) in [("USED_UNUSED_A", 11), ("USED_UNUSED_B", 99)] {
            try source.archive("rob/mot_\(group).farc", [("mot_\(group).bin", action(UInt8(mark)))])
        }
        let a = try register(swap: false)
        let other = try f.folder("source-b")
        try f.addFiles(["light_param/B.txt"], to: other)
        let b = try voiceIntake(f, other)["id"].text
        var previous: String?
        for (step, order) in [[main, a, b], [main, b, a], [main, b, a], [main, b, a], [main, a, b]].enumerated() {
            if step >= 3 { #expect(try register(swap: step == 3) == a) }
            try pack.applied(order, off: step == 2 || step == 3 ? [b] : [], step: step, mode: "3d")
            try pack.selectedAction("REUSE_TURN", step == 3 ? 99 : 11)
            let key = try AndroidPreview(f.library).key
            let root = f.mods.appendingPathComponent("cache/\(key)/ready/scenes/\(a)")
            let files = root.appendingPathComponent("files")
            if step == 0 { try stampScene(root, projected: pack.evidence(step)) }
            let part = try JSON.read(root.appendingPathComponent("part.json").path)
            let paths = try inventory(files.path)
            let signatures: [(String, JSON)] = try paths.map { path in
                (path, .string(try digest(files.appendingPathComponent(path).path)))
            }
            if let out = pack.evidence(step) {
                let cache: JSON = try ["key": .string(key), "signatures": .object(signatures), "assets": part["assets"]]
                try cache.save(out.appendingPathComponent("cache.json").path)
                for name in ["part.json", "rows.json"] {
                    try Data(contentsOf: root.appendingPathComponent(name)).writeFile(out.appendingPathComponent(name))
                }
            }
            #expect(try part["assets"].pairs.map(\.0) == ["motion:REUSE_TURN"])
            #expect(paths.count == 1)
            let signature = try #require(signatures.first).1.text
            let target = try #require(paths.first)
            let data = try Data(contentsOf: files.appendingPathComponent(target))
            #expect(try hasSceneStamp(data) == (step != 3))
            if let previous { #expect((signature == previous) == (step < 3)) }
            previous = signature
        }
    }
}

extension AndroidSceneSharingTests {
    @Test func mixSource() throws { try extras("mixSource", mixed: true) }
    @Test func borrowItem() throws { try extras("borrowItem", mixed: false) }

    private func extras(_ name: String, mixed: Bool) throws {
        let pack = try SceneFixture(name, first: 701), f = pack.f
        let source = try SceneFixture("source-a", count: mixed ? 1 : 0, first: 711)
        source.effects = ["STGPV101_LIGHT"]
        try source.stages(item: true)
        try source.auth()
        if mixed {
            try source.chart(nil)
            try source.graphics()
            pack.songs(["field.01.stage=STGPV101", "field.01.spr_set_back=SPR_EDIT_DAY",
                        "field.01.aet_id_front=AET_GAM_EFF110_MAIN"])
        } else {
            pack.songs(["field.01.stage=STG_OFFICIAL"])
        }
        pack.songs(["field.01.auth_3d=STGPV101_LIGHT", "pv_item.0=STGPV101_STAR", "hand_item.0=HAND_STAR"])
        let main = try pack.receive()["id"].text, a = try voiceIntake(f, source.folder)["id"].text
        for (step, order) in [[main, a], [a, main], [main, a]].enumerated() {
            let mode = mixed ? (step == 2 ? "cover" : "3d+cover") : "3d"
            try pack.applied(order, off: step == 2 ? [a] : [], step: step, mode: mode,
                             note: step == 2 ? (mixed ? "缺舞台" : "手持道具") : nil)
            if mode == "cover" { continue }
            let map = try String(contentsOf: appliedFolder(f.mods).appendingPathComponent("files.map"), encoding: .utf8)
            let present = map.contains("/dlc_patch_pv_db.txt\t")
            #expect(present)
            guard present else { continue }
            let fields = try looseProperties(pack.bytes("dlc_patch_pv_db.txt"))
            let prefix = "pv_983.", old = mixed ? "STGPVQ00" : "STGPV101"
            #expect(fields[prefix + "field.01.stage"] == (mixed ? old : "STG_OFFICIAL"))
            #expect(fields[prefix + "pv_item.0"] == (step == 2 ? nil : old + "_STAR"))
            #expect(fields[prefix + "hand_item.0"] == (step == 2 ? nil : "HAND_STAR"))
            #expect(fields[prefix + "field.01.auth_3d"] == (step == 2 ? nil : old + "_LIGHT"))
            if mixed {
                #expect(fields[prefix + "field.01.spr_set_back"] == "SPR_EDIT_DAY")
                #expect(fields[prefix + "field.01.aet_id_front"] == "AET_GAM_EFF000X110_MAIN")
            }
        }
    }

    @Test func borrowLimit() throws {
        let pack = try SceneFixture("borrowLimit", first: 701), f = pack.f
        pack.songs(["motion.01=LIMIT_TURN"])
        let supply = try SceneFixture("source-a", count: 0)
        try supply.provide("LIMIT_TURN", mark: 11)
        let main = try pack.receive()["id"].text, a = try voiceIntake(f, supply.folder)["id"].text
        for step in 0...2 {
            let limit = try step == 0 ? SceneLimits(["bytes": .int(0)]) : SceneLimits()
            try pack.applied([main, a], off: step == 2 ? [a] : [], step: step, mode: step == 1 ? "3d" : "cover",
                             note: ["超过 0 字节", nil, "缺动作"][step], limits: limit)
            if step == 1 { try pack.selectedAction("LIMIT_TURN", 11) }
        }
    }
}
