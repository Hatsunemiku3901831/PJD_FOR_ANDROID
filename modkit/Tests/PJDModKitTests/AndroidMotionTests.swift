import Foundation
import Testing
@testable import PJDModKit

@Suite(.serialized)
struct AndroidMotionTests {
    @Test func faults() throws {
        for name in ["failure", "badMember", "shifted", "noEnd", "badOffset", "oneByte"] {
            let pack = try SceneFixture(name, count: 2)
            pack.field(["field.01.stage=STG_OFFICIAL"], index: 1)
            if name == "badMember" {
                try pack.stages()
                try pack.archive("objset/stgpv101.farc", [("stgpv101_tex.bin", Data([2]))])
                pack.field(["field.01.stage=STGPV101"])
            } else {
                pack.songs(["motion.01=PV101_TURN"])
                switch name {
                case "shifted":
                    pack.actions.append("PV101_WAVE")
                    pack.actionIDs = [10, 12]
                    pack.body = scenePair
                    pack.head = (10, 3)
                case "noEnd": pack.body = Data.words([16, 20, 24, 28]) + Data(0..<16)
                case "badOffset": pack.body.put(8, [48])
                case "oneByte": pack.body = Data([1])
                default: break
                }
                try pack.motions()
                if name == "failure" { try pack.put("rob/mot_PV101.farc", Data("bad".utf8)) }
            }
            try pack.check("cover+3d")
        }
    }

    @Test func missingHeads() throws {
        for name in ["shortHead", "shortWhole", "holes"] {
            let holes = name == "holes"
            let pack = try SceneFixture(name, count: holes ? 3 : 2)
            pack.group = name == "shortWhole" ? "PV101" : "SHARED"
            pack.actions = holes ? ["A", "B", "C"] : ["A", "B"]
            pack.actionIDs = holes ? [10, 12, 14] : [10, 11]
            pack.head = (10, holes ? 3 : 1)
            pack.body = holes ? Data.words([64,68,72,76, 80,84,88,92, 96,100,104,108, 0,0,0,0]) + Data(0..<48)
                              : scenePair
            try pack.motions()
            for (i, action) in pack.actions.enumerated() { pack.songs(["motion.01=" + action], index: i) }
            try pack.check(holes ? "3d+3d+cover" : "3d+cover", note: "动作头")
        }
    }

    @Test func shortOne() throws { try short("shortOne", count: 2) }
    @Test func shortTwo() throws { try short("shortBody", count: 3) }
    @Test func shortWhole() throws { try short("shortWholeBody", count: 3) }

    private func short(_ name: String, count: Int) throws {
        let pack = try SceneFixture(name, count: count)
        pack.group = name == "shortWholeBody" ? "PV101" : "SHARED"
        pack.actions = Array(["A", "B", "C"].prefix(count))
        pack.actionIDs = Array(10..<(10 + count))
        pack.head = (10, count)
        try pack.motions()
        for (i, action) in pack.actions.enumerated() { pack.songs(["motion.01=" + action], index: i) }
        try pack.check(count == 2 ? "3d+cover" : "3d+cover+cover", note: "缺少正文")
    }

    @Test func positions() throws {
        for name in ["rebase", "rebaseSingle", "moreHeads", "noHead", "badBones"] {
            let pair = !["noHead", "badBones"].contains(name)
            let pack = try SceneFixture(name, count: pair ? 2 : 1)
            if pair {
                pack.group = name == "rebaseSingle" ? "SHARED" : "PV101"
                pack.actions = ["A", "B"]
                pack.actionIDs = [100, 101]
                pack.head = name == "moreHeads" ? (100, 4) : (5, 2)
                pack.body = scenePair
            }
            if name == "badBones" { pack.bones = ["UNEXPECTED"] }
            try pack.motions()
            for (i, action) in pack.actions.enumerated() { pack.songs(["motion.01=" + action], index: i) }
            try pack.check(pair ? "3d+3d" : name == "badBones" ? "cover" : "3d")
        }
    }

    @Test func badPublic() throws {
        let pack = try SceneFixture("badPublic", count: 0)
        let groups = [MotionGroup(id: 1, name: "P", motions: [MotionRow(id: 10, name: "A")]),
                      MotionGroup(id: 2, name: "Q", motions: [MotionRow(id: 11, name: "B")])]
        try pack.archive("rob/mod_mot_db.farc", [("mot_db.bin", MotionDB(groups: groups, bones: []).serialized())])
        try pack.archive("rob/mot_P.farc", [("mot_P.bin", sceneAction)])
        try pack.archive("rob/mot_Q.farc", [("mot_Q.bin", Data(count: 16))])
        let row = try pack.receive()
        try pack.verify(pack.f.library, "")
        let summary = try pack.f.library.list()["packs"].items[0]
        #expect(try summary["notes"].strings.contains { $0.contains("动作") })
        let cache = try AndroidPreview(pack.f.library).key
        let part = try pack.f.mods.appendingPathComponent("cache/\(cache)/ready/scenes/\(row["id"].text)/part.json")
        #expect(try JSON.read(part.path)["assets"].pairs.map(\.0) == ["motion:A"])
    }
}
