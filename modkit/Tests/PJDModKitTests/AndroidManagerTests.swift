import Foundation
import Testing
@testable import PJDModKit
@testable import PJDKit

struct AndroidManagerTests {
    private let light = "light_param/a.txt"

    @discardableResult
    private func receive(_ f: DeviceFixture, _ source: URL) throws -> JSON {
        let result = try f.library.importSource(source, available: .max, media: f.media, imported: "now")
        let pack = try #require(result["packs"].items.first)
        try #require(pack["result"].text != "rejected")
        return pack
    }

    @Test func list() throws {
        let f = try DeviceFixture()
        let empty = try f.library.list(available: 512)
        let a = try f.pack("a", charts: [1])
        try Data("id='a'\ninclude=['.']\ndescription='<b>说明</b>'\n".utf8).write(to: a.appendingPathComponent("config.toml"))
        let winner = try receive(f, a)["id"].text
        try receive(f, f.pack("b", charts: [1]))
        let c = try f.folder("c")
        try f.addCostumes([(31, 12)], to: c)
        try receive(f, c)
        let d = try f.folder("d")
        try f.addFiles([light], to: d)
        let disabled = try receive(f, d)["id"].text
        try f.library.setEnabled(disabled, enabled: false)
        let reply = try f.library.list(available: 321)
        let packs = try reply["packs"].items
        try #require(packs.count == 4)
        #expect(try reply["enabledCount"].integer == 3)
        #expect(try !reply["preparing"].boolean)
        #expect(try reply["remaining"]["bytes"].integer == 321)
        #expect(try reply["remaining"]["songs"].integer == empty["remaining"]["songs"].integer - 1)
        #expect(try reply["remaining"]["costumes"].integer == 1021)
        #expect(try packs[0]["description"].text == "<b>说明</b>")
        #expect(try packs[0]["labels"].strings.contains("song"))
        let song = try packs[0]["songs"].items[0]
        #expect(try song["title"].text == "甲")
        #expect(try song["original"].matches(song["slot"]))
        #expect(try song["reason"].matches(.null))
        #expect(try packs[1]["songs"].items[0]["winner"].text == winner)
        #expect(try packs[1]["songs"].items[0]["status"].text == "covered")
        #expect(try packs[2]["labels"].strings.contains("costume"))
        #expect(try packs[3]["resources"].items[0]["status"].text == "off")
        #expect(try packs[3]["resources"].items[0]["title"].text == light)
        #if DEBUG
        let request: JSON = ["base": .string(f.root.appendingPathComponent("DeviceBase").path),
                             "mods": .string(f.mods.path), "available": .int(321)]
        let answer = try JSON.parse(androidResponse("device-list", request.canonical()), name: "列表")
        #expect(try answer["ok"]["packs"].matches(.array(packs)))
        #endif
        try receive(f, f.pack("official", charts: [1], first: 1))
        try receive(f, f.pack("large", charts: [1], first: 24576))
        let added = try f.library.list(available: 321)["packs"].items.suffix(2)
        let reasons = try added.map { try $0["songs"].items[0]["reason"].text }
        #expect(reasons == ["1 是原版占用的曲号", "24576 超过曲号上限 24575"])
    }

    @Test func reapply() throws {
        let f = try DeviceFixture()
        let a = try f.folder("a"), b = try f.folder("b")
        try f.addFiles([light], to: a)
        try f.addFiles(["light_param/B.txt"], to: b)
        let first = try receive(f, a), second = try receive(f, b)
        let ids = try [first["id"].text, second["id"].text]
        try f.library.apply(mounted: [])
        let original = try appliedFolder(f.mods)
        try f.library.setOrder(Array(ids.reversed()))
        try f.library.setEnabled(ids[0], enabled: false)
        try Data([99]).write(to: a.appendingPathComponent("rom/" + light))
        let updated = try receive(f, a)
        #expect(try updated["result"].text == "updated")
        try f.library.delete(ids[1])
        let plans = f.mods.appendingPathComponent("mods.json")
        let pending = try Data(contentsOf: plans)
        let other = try DeviceFixture(images: "changed")
        let library = DeviceLibrary(root: f.mods, base: other.library.base, catalog: other.library.catalog)
        let result = try library.reapply(mounted: ["1"])
        #expect(exists(original))
        let doc = try JSON.read(f.mods.appendingPathComponent(result).path)
        #expect(try doc["packs"].strings == ids)
        let key = sha256(Data(#"{"images":"changed","kit":"fixture"}"#.utf8))
        #expect(try doc["base"].text == key)
        #expect(try Data(contentsOf: plans) == pending)
        #expect(try library.list()["pending"].boolean)
        let path = try appliedFile(f.mods, "rom_switch_dlc/dlc_patch/rom/" + light)
        #expect(try Data(contentsOf: path) == Data(light.utf8))
        try DeviceLibrary.removeUnusedLayers(mods: f.mods, mounted: [])
        #expect(!exists(original))
        let marker = f.mods.appendingPathComponent("current")
        let current = try Data(contentsOf: marker)
        try Data().write(to: path)
        #expect(throws: ModKitError.self) { try library.reapply(mounted: []) }
        #expect(try Data(contentsOf: marker) == current)
        #if DEBUG
        try f.library.apply(mounted: [])
        try f.library.setEnabled(ids[0], enabled: true)
        let request: JSON = ["base": .string(f.root.appendingPathComponent("DeviceBase").path),
                             "mods": .string(f.mods.path), "mounted": .strings([])]
        let answer = try JSON.parse(androidResponse("device-reapply", request.canonical()), name: "重合")
        let empty = try JSON.read(f.mods.appendingPathComponent(answer["ok"]["result"].text).path)
        #expect(try empty["packs"].items.isEmpty)
        #expect(try f.library.list()["pending"].boolean)
        #endif
    }

    @Test func editing() throws {
        let f = try DeviceFixture()
        let a = try receive(f, f.pack("a", charts: [1]))["id"].text
        let b = try receive(f, f.pack("b", charts: [1]))["id"].text
        try f.library.editPlans { try $0.copy("导入前") }
        var edited = false
        let response = try f.library.importSource(f.pack("c", charts: [1]), available: .max, media: f.media,
                                                  imported: "now", progress: { stage, _, _, _ in
            if stage == "入库" && !edited {
                edited = true
                do {
                    try f.library.editPlans { try $0.select("默认") }
                    try f.library.setOrder([b, a])
                    try f.library.setEnabled(a, enabled: false)
                } catch { Issue.record(error) }
            }
        })
        #expect(edited)
        let list = try f.library.list(available: 100)
        let rows = try list["packs"].items
        #expect(try list["current"].text == "默认")
        #expect(try rows.map { try $0["id"].text } == [b, a, "mods-c-2e7d2c03"])
        #expect(try rows[1]["songs"].items[0]["status"].text == "off")
        #expect(try rows[2]["songs"].items[0]["winner"].text == b)
        #expect(try response["packs"].items[0]["songs"].items[0]["winner"].text == b)
    }
}
