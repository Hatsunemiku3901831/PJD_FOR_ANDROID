import Foundation
import Testing
@testable import PJDModKit

struct AndroidRegistrationTests {
    @Test func onlyRegistration() throws {
        // U11。自制歌引用 TURN 和 WAVE，两组动作都生效。只改 A 组第二条登记的名字。
        let scenes = try DeviceScenesTests(), f = scenes.f
        try writeArchive([("mot_PV101_A.bin", [scenePair])],
                         to: scenes.folder.appendingPathComponent("rom/rob/mot_PV101_A.farc"), compressed: true)
        let input = "rom/rob/mod_mot_db.farc"
        let rob = "rom_switch_dlc/dlc_patch/rom/rob/"
        let table = rob + "dlc_patch_mot_db.farc"
        let owner = "mods-scenes-6dd792f8"

        func install(_ action: String, result: String) throws {
            let db = MotionDB(groups: [
                MotionGroup(id: 1, name: "PV101_A", motions: [MotionRow(id: 10, name: "PV101_TURN"),
                                                            MotionRow(id: 11, name: "PV101_" + action)]),
                MotionGroup(id: 2, name: "PV101_B", motions: [MotionRow(id: 12, name: "PV101_WAVE")]),
            ], bones: [])
            try writeArchive([("mot_db.bin", [db.serialized()])], to: scenes.folder.appendingPathComponent(input),
                             compressed: true)
            let report = try f.library.importSource(scenes.folder, available: .max, media: f.media, imported: scenes.imported)
            let pack = try #require(report["packs"].items.first)
            try #require(pack["result"].text == result)
            #expect(try pack["id"].text == owner)
            #expect(try pack["songs"].items[0]["slot"].integer == 983)
        }

        func check(_ action: String, pending: Bool) throws -> Data {
            let list = try f.library.list()
            #expect(try list["pending"].boolean == pending)
            #expect(try list["packs"].items.map { try $0["id"].text } == [owner])
            #expect(try list["packs"].items[0]["enabled"].boolean)
            let bytes = try Data(contentsOf: appliedFile(f.mods, table))
            let db = try MotionDB(DeviceArchive(bytes).member("mot_db.bin"))
            let expected = MotionDB(groups: [
                MotionGroup(id: 2000, name: "PVQ00_A", motions: [MotionRow(id: 8000, name: "PVQ00_TURN"),
                                                               MotionRow(id: 8001, name: "PVQ00_" + action)]),
                MotionGroup(id: 2001, name: "PVQ00_B", motions: [MotionRow(id: 8002, name: "PVQ00_WAVE")]),
            ], bones: [])
            #expect(db == expected)
            return bytes
        }

        func bodies() throws -> [Data] {
            try ["mot_PVQ00_A.farc", "mot_PVQ00_B.farc"].map { try Data(contentsOf: appliedFile(f.mods, rob + $0)) }
        }

        try install("WALK", result: "imported")
        let original = try payloadFiles(scenes.folder.path)
        try f.library.apply(mounted: [])
        let old = try check("WALK", pending: false), assets = try bodies()
        let previous = try appliedFolder(f.mods)

        try install("JUMP", result: "updated")
        let changed = try payloadFiles(scenes.folder.path)
        #expect(try original.pairs.map(\.0) == changed.pairs.map(\.0))
        let differences = try original.pairs.filter { try !$0.1.matches(changed[$0.0]) }
        #expect(differences.map(\.0) == [input])
        #expect(try check("WALK", pending: true) == old)
        #expect(try appliedFolder(f.mods) == previous)
        #expect(try bodies() == assets)

        try f.library.apply(mounted: [])
        #expect(try check("JUMP", pending: false) != old)
        #expect(try bodies() == assets)
    }
}
