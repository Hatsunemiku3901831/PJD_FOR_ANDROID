import Foundation
import Testing
@testable import PJDModKit

// R06。用自制 101 实际收包和应用，从游戏会读取的路径表取合表和实物。
struct AndroidSceneRegistrationTests {
    let fixture: DeviceScenesTests
    let first: URL, next: URL
    let prefix = "rom_switch_dlc/dlc_patch/rom/"

    init() throws {
        let source = try DeviceScenesTests()
        fixture = source
        first = source.folder.appendingPathComponent("rom")
        next = source.folder.appendingPathComponent("more/rom")
    }

    private func apply(_ actions: [String]? = nil, replacing: Bool = false) throws -> JSON {
        let f = fixture.f
        if exists(next) {
            try Data("id='scenes'\ninclude=['.','more']\n".utf8).write(to: fixture.folder.appendingPathComponent("config.toml"))
        }
        if let actions {
            let rows = actions.enumerated().map { "pv_101.motion.\($0.offset)=\($0.element)\n" }.joined()
            try Data(rows.utf8).writeFile(first.appendingPathComponent("mod_pv_field.txt"))
        }
        let answer = try f.library.importSource(fixture.folder, available: .max, media: f.media, imported: "now")
        let pack = try #require(answer["packs"].items.first)
        try #require(pack["result"].text == (replacing ? "updated" : "imported"))
        let id = try pack["songs"].items[0]["id"].text
        try f.library.apply(mounted: [])
        return try f.library.list()["pv"][id]
    }

    private func file(_ name: String) throws -> Data {
        try Data(contentsOf: appliedFile(fixture.f.mods, prefix + name))
    }

    private func groups() throws -> [MotionGroup] {
        try MotionDB(DeviceArchive(file("rob/dlc_patch_mot_db.farc")).member("mot_db.bin")).groups
    }

    private func body(_ name: String) throws -> Data {
        try DeviceArchive(file("rob/mot_\(name).farc")).member("mot_\(name).bin")
    }

    private func register(_ root: URL, _ category: String, _ label: String, _ member: String, _ byte: UInt8) throws {
        let dir = root.appendingPathComponent("auth_3d")
        try sceneUIDTable(categories: [category], rows: [(label, 24, category, 1)])
            .writeFile(dir.appendingPathComponent("mod_auth_3d_db.bin"))
        try writeArchive([(member + ".a3da", [Data([byte])])], to: dir.appendingPathComponent(category + ".farc"),
                         compressed: true)
    }

    private func missingMember(_ root: URL) throws {
        try register(root, "CAMPV101", "MISSING", "OTHER", 1)
        let pv = try apply()
        #expect(try pv["shown"].text == "3d")
        let rows = try groups()
        #expect(rows.map(\.name) == ["PVQ00_A", "PVQ00_B"])
        #expect(try body("PVQ00_A") == sceneAction)
        #expect(try body("PVQ00_B") == sceneAction)
        let folder = try appliedFolder(fixture.f.mods)
        let map = try String(contentsOf: folder.appendingPathComponent("files.map"), encoding: .utf8)
        #expect(!map.contains("dlc_patch_auth_3d_db.bin"))
    }

    @Test func absentSecondRoot() throws {
        try Data("category.length=0\nuid.length=0\nuid.max=0\n".utf8)
            .writeFile(first.appendingPathComponent("auth_3d/mod_auth_3d_db.bin"))
        try missingMember(next)
    }

    @Test func absentSingleRoot() throws {
        try missingMember(first)
    }

    @Test func firstRealMember() throws {
        try register(first, "CAMPV101", "LIVE", "OTHER", 1)
        try register(next, "ITMPV101", "LIVE", "LIVE", 7)
        let pv = try apply()
        #expect(try pv["shown"].text == "3d")
        let table = try looseProperties(file("auth_3d/dlc_patch_auth_3d_db.bin"))
        #expect(table["category.length"] == "1" && table["uid.length"] == "1")
        #expect(table["uid.0.category"] == "ITMPV983" && table["uid.0.value"] == "A LIVE")
        #expect(try DeviceArchive(file("auth_3d/ITMPV983.farc")).member("LIVE.a3da") == Data([7]))
    }

    private func motions(_ root: URL, _ groups: [MotionGroup]) throws {
        let data = MotionDB(groups: groups, bones: []).serialized()
        try writeArchive([("mot_db.bin", [data])], to: root.appendingPathComponent("rob/mod_mot_db.farc"), compressed: true)
    }

    private let turn = MotionGroup(id: 1, name: "PV101_A", motions: [MotionRow(id: 10, name: "TURN")])

    private func sharedMotion(twoRoots: Bool) throws {
        let b = MotionGroup(id: 2, name: "SHARED_B", motions: [
            MotionRow(id: 10, name: "DUPLICATE"), MotionRow(id: 11, name: "PUBLIC_WAVE"),
        ])
        let root = twoRoots ? next : first
        try motions(first, twoRoots ? [turn] : [turn, b])
        if twoRoots { try motions(next, [b]) }
        // 下标 0 从 64 开始，下标 1 从 48 开始。独立给出第二段的完整正文。
        let data = Data.words([64, 68, 72, 76, 48, 52, 56, 60, 0, 0, 0, 0]) + Data(0..<32)
        try writeArchive([("mot_SHARED_B.bin", [data])], to: root.appendingPathComponent("rob/mot_SHARED_B.farc"),
                         compressed: true)
        let pv = try apply(["TURN", "PUBLIC_WAVE"])
        #expect(try pv["shown"].text == "3d")
        let publicGroup = try #require(groups().first { $0.motions.map(\.name) == ["PUBLIC_WAVE"] })
        let bytes = try body(publicGroup.name)
        #expect(bytes.count == 48)
        #expect(Data(bytes.dropFirst(32)) == Data(0..<16))
        let lost = try apply(["DUPLICATE"], replacing: true)
        #expect(try lost["notes"].strings.contains { $0.contains("缺动作 DUPLICATE") })
    }

    @Test func secondRootSlot() throws {
        try sharedMotion(twoRoots: true)
    }

    @Test func singleTableSlot() throws {
        try sharedMotion(twoRoots: false)
    }

    @Test func wholeGroupSlots() throws {
        let b = MotionGroup(id: 2, name: "PV101_B", motions: [
            MotionRow(id: 10, name: "OTHER"), MotionRow(id: 11, name: "WAVE"), MotionRow(id: 10, name: "AGAIN"),
        ])
        try motions(first, [turn])
        try motions(next, [b])
        let data = Data.words([64, 68, 72, 76, 80, 84, 88, 92, 96, 100, 104, 108, 0, 0, 0, 0]) + Data(0..<48)
        try writeArchive([("mot_PV101_B.bin", [data])], to: first.appendingPathComponent("rob/mot_PV101_B.farc"),
                         compressed: true)
        let pv = try apply(["TURN", "WAVE"])
        #expect(try pv["shown"].text == "3d")
        let rows = try groups()
        #expect(rows.map(\.name) == ["PVQ00_A", "PVQ00_B"])
        #expect(rows.flatMap { $0.motions.map(\.name) } == ["TURN", "OTHER", "WAVE", "AGAIN"])
        #expect(rows.flatMap { $0.motions.map(\.id) } == [8000, 8001, 8002, 8003])
        #expect(try body("PVQ00_B") == data)
        for name in ["OTHER", "AGAIN"] {
            let lost = try apply([name], replacing: true)
            #expect(try lost["notes"].strings.contains { $0.contains("缺动作 " + name) })
        }
    }

    @Test func occupiedSlot() throws {
        try motions(first, [turn])
        try motions(next, [MotionGroup(id: 1, name: "PV101_A", motions: [MotionRow(id: 11, name: "JUMP")])])
        let pv = try apply(["TURN"])
        #expect(try pv["shown"].text == "3d")
        #expect(try groups().flatMap { $0.motions.map(\.name) } == ["TURN"])
        #expect(try body("PVQ00_A") == sceneAction)
        let lost = try apply(["JUMP"], replacing: true)
        #expect(try lost["shown"].text != "3d")
        #expect(try lost["notes"].strings.contains { $0.contains("缺动作 JUMP") })
    }
}
