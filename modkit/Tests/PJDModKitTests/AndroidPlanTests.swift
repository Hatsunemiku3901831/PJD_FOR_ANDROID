import Foundation
import Testing
@testable import PJDModKit
@testable import PJDKit

struct AndroidPlanTests {
    private let a = "mods-a-ca978112", b = "mods-b-3e23e816"

    private func receive(_ f: DeviceFixture, _ name: String, version: String = "1") throws -> JSON {
        let folder = try f.folder(name)
        let config = "id='\(name)'\nversion='\(version)'\ninclude=['.']\n"
        try Data(config.utf8).write(to: folder.appendingPathComponent("config.toml"))
        try f.addFiles([name == "a" ? "light_param/a.txt" : "light_param/B.txt"], to: folder)
        return try f.library.importSource(folder, available: .max, media: f.media, imported: "now")["packs"].items[0]
    }

    private func check(_ library: DeviceLibrary, _ name: String, _ order: [String], _ enabled: [Bool]) throws {
        let list = try library.list(), rows = try list["packs"].items
        #expect(try list["current"].text == name)
        #expect(try rows.map { try $0["id"].text } == order)
        #expect(try rows.map { try $0["enabled"].boolean } == enabled)
    }

    // U10-COPY。新方案只继承复制时的选择。
    @Test func copyRenameSwitch() throws {
        let f = try DeviceFixture(), lib = f.library
        #expect(try lib.list()["plans"].items.count == 1)
        _ = try receive(f, "b")
        _ = try receive(f, "a")
        try lib.setEnabled(a, enabled: false)
        try lib.editPlans { try $0.copy("二") }
        try check(lib, "二", [b, a], [true, false])
        try lib.setEnabled(a, enabled: true)
        try lib.setOrder([a, b])
        try lib.editPlans { try $0.rename("二", to: "三") }
        try check(lib, "三", [a, b], [true, true])
        try lib.editPlans { try $0.select("默认") }
        try check(lib, "默认", [b, a], [true, false])
        #expect(try lib.list()["plans"].items.map { try $0["name"].text } == ["默认", "三"])
        try lib.editPlans { try $0.select("三") }
        try check(lib, "三", [a, b], [true, true])
    }

    // U10-NEW。切回旧方案时仍能看见新包，但不会自行开启。
    @Test func newPack() throws {
        let f = try DeviceFixture(), lib = f.library
        _ = try receive(f, "a")
        try lib.editPlans { try $0.copy("二") }
        _ = try receive(f, "b")
        try check(lib, "二", [a, b], [true, true])
        try lib.editPlans { try $0.select("默认") }
        try check(lib, "默认", [a, b], [true, false])
        try lib.editPlans { try $0.select("二") }
        try check(lib, "二", [a, b], [true, true])
    }

    // U10-DELETE。重新构造库，从磁盘检查原件和方案。
    @Test func deletePlan() throws {
        let f = try DeviceFixture(), lib = f.library
        let pack = try receive(f, "a")
        let source = try f.mods.appendingPathComponent("files/\(pack["input"].text)/data/rom/light_param/a.txt")
        try lib.setEnabled(a, enabled: false)
        try lib.editPlans { try $0.copy("二") }
        try lib.setEnabled(a, enabled: true)
        try lib.editPlans { try $0.select("默认") }
        try lib.editPlans { try $0.delete("二") }
        let opened = DeviceLibrary(root: f.mods, base: lib.base, catalog: lib.catalog)
        try check(opened, "默认", [a], [false])
        #expect(try opened.list()["plans"].items.count == 1)
        #expect(try Data(contentsOf: source) == Data("light_param/a.txt".utf8))
    }

    // U02-PLANS。更新的是同一份原件，两套方案的完整次序和开关都不动。
    @Test func replaceForAll() throws {
        let f = try DeviceFixture(), lib = f.library
        _ = try receive(f, "a")
        _ = try receive(f, "b")
        try lib.setEnabled(a, enabled: false)
        try lib.editPlans { try $0.copy("二") }
        try lib.setOrder([b, a])
        try lib.setEnabled(a, enabled: true)
        try lib.setEnabled(b, enabled: false)
        let old = try lib.list()["plans"].canonical()
        _ = try receive(f, "a", version: "2")
        #expect(try lib.list()["plans"].canonical() == old)
        try check(lib, "二", [b, a], [false, true])
        #expect(try lib.list()["packs"].items.map { try $0["version"].text } == ["1", "2"])
        try lib.editPlans { try $0.select("默认") }
        try check(lib, "默认", [a, b], [false, true])
        #expect(try lib.list()["packs"].items.map { try $0["version"].text } == ["2", "1"])
    }

    // U09-ALL、T15。核游戏实读的号、键和整曲修订；库只需原样保留成绩字节。
    @Test func deleteAndReturn() throws {
        let f = try DeviceFixture(), lib = f.library
        let pack = try f.pack("a", charts: [1], first: 820)
        let key = "\(a)-820/pv-820"
        let revision = "e9f272ab37845220ee974babaa9e85006b429b8e1af51acafc7136782e2fa818"
        let roster = "820\t\(key)\t\(revision)\t0\n"
        let score = Data("\(key)\t\(revision)\tfixture\teasy\t999\n".utf8)
        let records = f.root.appendingPathComponent("records.sqlite3")
        let ledger = f.mods.appendingPathComponent("ledger.json")
        func applyRoster() throws -> String {
            try lib.apply(mounted: [])
            let path = try appliedFolder(f.mods).appendingPathComponent("tables/roster.tsv")
            return try String(contentsOf: path, encoding: .utf8)
        }
        _ = try lib.importSource(pack, available: .max, media: f.media, imported: "now")
        #expect(try applyRoster() == roster)
        try score.write(to: records)
        let registered = try Data(contentsOf: ledger)
        #expect(try lib.ledger().songs.isEmpty)
        try lib.editPlans { try $0.copy("二") }
        try lib.setEnabled(a, enabled: false)
        try lib.delete(a)
        let plans = try lib.list()["plans"].items
        #expect(plans.count == 2)
        for plan in plans {
            #expect(try plan["order"].strings.isEmpty)
            #expect(try plan["disabled"].strings.isEmpty)
        }
        #expect(try lib.list()["packs"].items.isEmpty)
        #expect(try applyRoster().isEmpty)
        #expect(try Data(contentsOf: ledger) == registered)
        #expect(try Data(contentsOf: records) == score)
        _ = try lib.importSource(pack, available: .max, media: f.media, imported: "again")
        try check(lib, "二", [a], [true])
        #expect(try applyRoster() == roster)
        #expect(try Data(contentsOf: ledger) == registered)
        #expect(try Data(contentsOf: records) == score)
        try lib.editPlans { try $0.select("默认") }
        try check(lib, "默认", [a], [false])
    }

    // U01-ORDER。歌曲、衣装、参数、场景只排一次，重开也不能各自还原成目录顺序。
    @Test func mixedOrder() throws {
        let f = try DeviceFixture(), lib = f.library
        try f.addSceneFacts(empty: ["AET_GAM_EFF004": .array([])])
        let song = try f.pack("a", charts: [1], first: 820)
        let costume = try f.folder("b"), resource = try f.folder("c"), effect = try f.folder("d")
        try f.addCostumes([(31, 12)], to: costume)
        try f.addFiles(["light_param/a.txt"], to: resource)
        try Data(count: 16).writeFile(effect.appendingPathComponent("rom/2d/aet_gam_eff004.bin"))
        try f.addFiles(["2d/spr_gam_eff004.farc"], to: effect)
        for folder in [song, costume, resource, effect] {
            _ = try lib.importSource(folder, available: .max, media: f.media, imported: "now")
        }
        let c = "mods-c-2e7d2c03", d = "mods-d-18ac3e73"
        try check(lib, "默认", [a, b, c, d], [true, true, true, true])
        let packs = try lib.list()["packs"].items
        try #require(packs.count == 4)
        #expect(try packs[0]["songs"].items.first?["original"].integer == 820)
        #expect(try packs[1]["costumes"].items.first?["status"].text == "ok")
        #expect(try packs[2]["resources"].items.count == 1)
        #expect(try packs[3]["scene"].boolean)
        try lib.setOrder([d, a, c, b])
        let opened = DeviceLibrary(root: f.mods, base: lib.base, catalog: lib.catalog)
        try check(opened, "默认", [d, a, c, b], [true, true, true, true])
    }

    @Test func legacyAndMissing() throws {
        let old: JSON = ["disabled": .strings([a]), "order": .strings([b, "absent"])]
        for doc in [old, try old.merging(["format": .string("pjdios-device-mods/1")])] {
            let migrated = try AndroidPlans(doc, ids: [a, b])
            #expect(migrated.order == [b, a])
            #expect(migrated.disabled == [a])
            #expect(migrated.current == "默认")
        }
        var plans = try AndroidPlans(nil, ids: [])
        plans.add(a, enabled: false)
        try plans.copy("二")
        plans.add(a, enabled: true)
        #expect(plans.disabled == [a])
        plans = try AndroidPlans(plans.doc, ids: [b, a])
        for name in ["二", "默认"] {
            try plans.select(name)
            #expect(plans.order == [a, b])
            #expect(plans.disabled == [a, b])
        }
        try plans.delete("默认")
        #expect(plans.current == "二")
    }

    @Test func rejectInvalid() throws {
        var plans = try AndroidPlans(nil, ids: [a, b])
        let before = try plans.doc.canonical()
        #expect(throws: ModKitError.self) { try plans.copy("  ") }
        #expect(throws: ModKitError.self) { try plans.copy("默认") }
        #expect(throws: ModKitError.self) { try plans.delete("默认") }
        #expect(throws: ModKitError.self) { try plans.select("不存在") }
        #expect(throws: ModKitError.self) { try plans.set(disabled: [], order: [a, a]) }
        #expect(try plans.doc.canonical() == before)
        try plans.copy("二")
        #expect(throws: ModKitError.self) { try plans.rename("默认", to: "二") }
        let row: JSON = ["name": .string("二"), "order": .strings([a]), "disabled": .strings([])]
        let invalid: [JSON] = [
            ["format": .string("未知")], ["current": .string("空")], ["plans": .array([])],
            ["plans": .array([row, row])], ["plans": .array([try row.merging(["order": .strings([a, a])])])],
        ]
        for fields in invalid {
            #expect(throws: ModKitError.self) { try AndroidPlans(plans.doc.merging(fields), ids: [a, b]) }
        }
    }

    @Test func commands() throws {
        let f = try DeviceFixture()
        let file = f.mods.appendingPathComponent("mods.json")
        try f.library.editPlans { try $0.copy("二") }
        let before = try Data(contentsOf: file)
        #expect(throws: ModKitError.self) { try f.library.editPlans { try $0.rename("二", to: "默认") } }
        #expect(try Data(contentsOf: file) == before)
        #if DEBUG
        let base = f.root.appendingPathComponent("DeviceBase")
        func call(_ operation: String, _ name: String, to: String = "") throws {
            let doc: JSON = ["mods": .string(f.mods.path), "base": .string(base.path),
                             "name": .string(name), "to": .string(to)]
            let response = try androidResponse("device-plan-" + operation, doc.canonical())
            #expect(String(decoding: response, as: UTF8.self) == #"{"ok":{}}"#)
        }
        try call("copy", "三")
        try call("rename", "三", to: "四")
        #expect(try f.library.list()["current"].text == "四")
        try call("switch", "默认")
        try call("delete", "二")
        #expect(try f.library.list()["current"].text == "默认")
        #expect(try f.library.list()["plans"].items.map { try $0["name"].text } == ["默认", "四"])
        let request: JSON = ["mods": .string(f.mods.path), "base": .string(base.path), "mounted": .strings([])]
        let response = try androidResponse("device-apply", request.canonical())
        let reply = try JSON.parse(response, name: "device-apply")
        #expect(try reply["ok"]["result"].text == "applied/1/result.json")
        let current = try JSON.read(f.mods.appendingPathComponent("current").path)
        #expect(try current["result"].text == "applied/1/result.json")
        #endif
    }
}
