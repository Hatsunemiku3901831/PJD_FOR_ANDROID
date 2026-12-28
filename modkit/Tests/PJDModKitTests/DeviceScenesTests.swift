import Foundation
import Testing
@testable import PJDModKit

// 场景专用谱 S。在固定向量 A 的 68 1 后插入 7 和四个参数。原谱 A 仍供一般歌曲使用。
let sceneRevision = "07e63b089e32675562b382ff5a2d85a2364fa473734f6082f37e5a1ed4e33a86"
let sceneChart = Data.words([0x14050921, 1, 0, 25, 67, 1, 68, 1, 7, 0, 0, 0, 0, 58, 1200,
                            6, 1, 120001, 86000, 0, 220000, 500, 0, 1, 100000, 32, 0])
let sceneAction = Data.words([32, 36, 40, 44, 0, 0, 0, 0]) + Data(0..<16)
let scenePair = Data.words([48, 52, 56, 60, 64, 68, 72, 76, 0, 0, 0, 0]) + Data(0..<32)

extension DeviceFixture {
    func addSceneFacts(empty: JSON = [:]) throws {
        let scenes: JSON = [
            "format": .string("pjdios-device-scenes/1"), "bones": .array([]), "empty": empty,
            "stages": .array([]), "motions": .array([]), "auth3d": .array([]), "aets": .array([]),
            "items": .array([]), "backs": .array([]),
        ]
        try scenes.save(library.base.files.appendingPathComponent("scenes.json").path)
    }
}

@Suite(.serialized)
struct DeviceScenesTests {
    let f: DeviceFixture
    let folder: URL
    let imported = "2026-12-24T00:00:00Z"

    init() throws {
        let fixture = try DeviceFixture()
        f = fixture
        try fixture.addSceneFacts()
        folder = try fixture.pack("scenes", charts: [1])
        let rom = folder.appendingPathComponent("rom")
        let fields = "pv_101.motion.0=PV101_TURN\npv_101.motion.1=PV101_WAVE\n"
        try Data(fields.utf8).writeFile(rom.appendingPathComponent("mod_pv_field.txt"))
        let db = MotionDB(groups: [
            MotionGroup(id: 1, name: "PV101_A", motions: [MotionRow(id: 10, name: "PV101_TURN")]),
            MotionGroup(id: 2, name: "PV101_B", motions: [MotionRow(id: 11, name: "PV101_WAVE")]),
        ], bones: [])
        try writeArchive([("mot_db.bin", [db.serialized()])], to: rom.appendingPathComponent("rob/mod_mot_db.farc"),
                         compressed: true)
        for name in ["PV101_A", "PV101_B"] {
            try writeArchive([("mot_\(name).bin", [sceneAction])],
                             to: rom.appendingPathComponent("rob/mot_\(name).farc"), compressed: true)
        }
        try sceneChart.write(to: rom.appendingPathComponent("script/pv_101_easy.dsc"))
    }

    // R08。导入只保存原件。只用预览键定位应用真正发布的转换缓存。
    private func apply() throws -> URL {
        try f.library.apply(mounted: [])
        let preview = try AndroidPreview(f.library)
        let cache = f.mods.appendingPathComponent("cache/" + preview.key)
        try #require(exists(cache))
        return cache
    }

    @Test func brokenMotionKeepsSong() throws {
        try Data("bad".utf8).write(to: folder.appendingPathComponent("rom/rob/mot_PV101_B.farc"))
        let answer = try f.library.importSource(folder, available: .max, media: f.media, imported: imported)
        let pack = try #require(answer["packs"].items.first)
        try #require(pack["result"].text == "imported")
        let song = try #require(pack["songs"].items.first)
        #expect(try song["status"].text == "ok")
        #expect(!exists(f.mods.appendingPathComponent("cache")))
        let stored = try f.mods.appendingPathComponent("files/\(pack["input"].text)/data/rom/rob/mot_PV101_B.farc")
        #expect(try Data(contentsOf: stored) == Data("bad".utf8))
        let out = try apply().appendingPathComponent("ready/scenes/" + pack["id"].text)
        let part = try JSON.read(out.appendingPathComponent("part.json").path)
        #expect(try part["songs"][song["id"].text]["refused"].text == "场景素材转不了：不是 farc 归档")
        #expect(try part["files"].pairs.isEmpty)
        #expect(!exists(out.appendingPathComponent("files")))
    }

    @Test func cancelBetweenAssets() throws {
        // R08。转换已挪到应用。进度回调有限频，用正式取消回调观察首份完整动作归档。
        let answer = try f.library.importSource(folder, available: .max, media: f.media, imported: imported)
        let id = try answer["packs"].items[0]["id"].text
        let before = try payloadFiles(f.mods.path)
        var first: String?
        let work = AndroidWork(cancelled: {
            let paths = try? FileManager.default.subpathsOfDirectory(atPath: f.mods.path)
            let motions = paths?.filter { $0.contains("/scenes/files/rob/mot_") && $0.hasSuffix(".farc") }
            guard motions?.count == 1, let path = motions?.first,
                  let output = try? DeviceArchive(Data(contentsOf: f.mods.appendingPathComponent(path))),
                  output.names.count == 1, (try? output.data(0)) == sceneAction else { return false }
            first = (path as NSString).lastPathComponent
            return true
        })
        let error = #expect(throws: ModKitError.self) { try work.run { try f.library.apply(mounted: []) } }
        #expect(error?.message == "已取消")
        let name = try #require(first)
        #expect(try before.matches(payloadFiles(f.mods.path)))
        #expect(try FileManager.default.contentsOfDirectory(atPath: f.mods.appendingPathComponent("tmp").path).isEmpty)
        #expect(!exists(f.mods.appendingPathComponent("cache")))
        #expect(!exists(f.mods.appendingPathComponent("current")))
        let out = try apply().appendingPathComponent("ready/scenes/\(id)/files/rob")
        let finished = try inventory(out.path).filter { $0.hasPrefix("mot_") && $0.hasSuffix(".farc") }
        #expect(finished.count == 2 && finished.contains(name))
    }

    @Test func deleteRemovesScenes() throws {
        let answer = try f.library.importSource(folder, available: .max, media: f.media, imported: imported)
        let pack = try #require(answer["packs"].items.first)
        let id = try pack["id"].text
        // U09、U11。删除立即移出列表，但在用的结果要到下一次应用才切换。
        #expect(try pack["skipped"].items.isEmpty)
        let out = try apply().appendingPathComponent("ready/scenes/" + id)
        let part = try JSON.read(out.appendingPathComponent("part.json").path)
        #expect(try part["assets"].pairs.count == 2)
        let files = try payloadFiles(out.path)
        try f.library.delete(id)
        #expect(try f.library.packages().isEmpty)
        #expect(try f.library.list()["packs"].items.isEmpty)
        #expect(try files.matches(payloadFiles(out.path)))
        let next = try apply()
        #expect(!exists(next.appendingPathComponent("ready/scenes/" + id)))
        #expect(try f.library.list()["pv"].pairs.isEmpty)
    }

    @Test func importsBareEffect() throws {
        try f.addSceneFacts(empty: ["AET_GAM_EFF004": .array([])])
        let pack = try importBareEffect()
        try #require(pack["result"].text == "imported")
        // R08。只读清单先判断能否用，件数和 part 在应用后核对。
        #expect(try pack["scene"].boolean)
        #expect(try pack["skipped"].items.isEmpty)
        #expect(!exists(f.mods.appendingPathComponent("cache")))
        let cache = try apply()
        let id = try pack["id"].text
        let doc = try JSON.read(cache.appendingPathComponent("Packs/\(id)/pack.json").path)
        #expect(try doc["scenes"].matches(["aet": .int(1)]))
        #expect(try doc["parts"].pairs.map(\.0) == ["scenes"])
        let files = cache.appendingPathComponent("ready/scenes/\(id)/files")
        #expect(try inventory(files.path) == ["2d/aet_gam_eff004.bin", "2d/spr_gam_eff004.farc"])
    }

    @Test func rejectsUnusedBareEffect() throws {
        let pack = try importBareEffect()
        // P07、R08。没有可替换的特效槽也应留原始包与说明，不参与应用。
        #expect(try pack["result"].text == "imported")
        #expect(try !pack["scene"].boolean)
        #expect(try pack["reason"].text == "没有可以使用的文件")
        let skipped = try pack["skipped"].items.flatMap { try $0["paths"].strings }
        let raw = ["2d/aet_gam_eff004.bin", "2d/spr_gam_eff004.farc"]
        #expect(skipped == raw)
        let stored = try f.mods.appendingPathComponent("files/\(pack["input"].text)/data/rom")
        #expect(try Data(contentsOf: stored.appendingPathComponent(raw[0])) == Data(count: 16))
        #expect(try Data(contentsOf: stored.appendingPathComponent(raw[1])) == Data(raw[1].utf8))
        let cache = try apply()
        #expect(!exists(cache.appendingPathComponent("ready/scenes")))
    }

    @Test func emptyItemTableKeepsResources() throws {
        let folder = try f.folder("light")
        try f.addFiles(["light_param/a.txt"], to: folder)
        try Data().writeFile(folder.appendingPathComponent("rom/mod_hand_item_data.txt"))
        let answer = try f.library.importSource(folder, available: .max, media: f.media, imported: imported)
        let pack = try #require(answer["packs"].items.first)
        try #require(pack["result"].text == "imported")
        // R08。应用前只有资源清单，空物品表不能挡住灯光文件。
        #expect(try !pack["scene"].boolean)
        #expect(try pack["resources"].items.map { try $0["path"].text } == ["light_param/a.txt"])
        #expect(!exists(f.mods.appendingPathComponent("cache")))
        let cache = try apply()
        let id = try pack["id"].text
        let doc = try JSON.read(cache.appendingPathComponent("Packs/\(id)/pack.json").path)
        // U11，原样的文本直接指回原件。
        let light = try appliedFile(f.mods, "rom_switch_dlc/dlc_patch/rom/light_param/a.txt")
        #expect(try Data(contentsOf: light) == Data("light_param/a.txt".utf8))
        #expect(try doc["parts"].pairs.map(\.0) == ["resources"])
        #expect(doc.get("scenes") == nil)
        let skipped = try pack["skipped"].items.flatMap { try $0["paths"].strings }
        #expect(skipped == ["mod_hand_item_data.txt"])
    }

    @Test func emptyHandTableAloneIsInactive() throws {
        // P07。只有空表时留原件和说明，不参与正式转换。
        let folder = try f.folder("empty")
        let path = "rom/mod_hand_item_data.txt"
        try Data().writeFile(folder.appendingPathComponent(path))
        let answer = try f.library.importSource(folder, available: .max, media: f.media, imported: imported)
        let pack = try #require(answer["packs"].items.first)
        #expect(try pack["result"].text == "imported")
        #expect(try !pack["scene"].boolean)
        #expect(try pack["reason"].text == "没有可以使用的文件")
        let raw = try f.mods.appendingPathComponent("files/\(pack["input"].text)/data/" + path)
        #expect(try Data(contentsOf: raw).isEmpty)
        let cache = try apply()
        #expect(!exists(cache.appendingPathComponent("ready")))
    }

    @Test func recognizedFilesAndUnknownFilesAreReportedSeparately() throws {
        // R06、R08。歌曲和衣装已认领的文件不能又列为不支持，混在其中的未知文件仍应保留。
        let song = try f.pack("mixed", charts: [1])
        try f.addCostumes([(source: 7, cos: 12)], to: song)
        try f.addFiles(["other.xyz", "light_param/a.txt"], to: song)
        let answer = try f.library.importSource(song, available: .max, media: f.media, imported: imported)
        let pack = try #require(answer["packs"].items.first)
        #expect(try pack["songs"].items.first?["status"].text == "ok")
        #expect(try pack["costumes"].items.first?["status"].text == "ok")
        #expect(try pack["resources"].items.map { try $0["path"].text } == ["light_param/a.txt"])
        #expect(try pack["skipped"].items.flatMap { try $0["paths"].strings } == ["other.xyz"])
        let raw = try f.mods.appendingPathComponent("files/\(pack["input"].text)/data/rom/other.xyz")
        #expect(try Data(contentsOf: raw) == Data("other.xyz".utf8))

        // U11。实际应用同时保留歌、衣装、灯光，不把别的内容重复当作替换素材。
        let cache = try apply(), id = try pack["id"].text
        let doc = try JSON.read(cache.appendingPathComponent("Packs/\(id)/pack.json").path)
        #expect(try doc["songs"].items.count == 1)
        #expect(try doc["parts"].pairs.map(\.0).sorted() == ["costumes", "resources"])
        let files = cache.appendingPathComponent("ready/resources/\(id)/files")
        let light = "light_param/a.txt"
        #expect(!exists(files.appendingPathComponent(light))) // U11-NOCOPY，指回本包原件。
        let published = try appliedFile(f.mods, "rom_switch_dlc/dlc_patch/rom/" + light)
        #expect(published.path == raw.deletingLastPathComponent().appendingPathComponent(light).path)
        #expect(try Data(contentsOf: published) == Data(light.utf8))
    }

    @Test func handItemTablesKeepEachIndependentName() throws {
        // R06。后一根不能覆盖同名道具，前表也不能挡住后一根独有的道具。
        let input = try f.folder("hands")
        try Data("id='hands'\ninclude=['a','b']\n".utf8).write(to: input.appendingPathComponent("config.toml"))
        for (dir, title, unique) in [("a", "甲", "A"), ("b", "乙", "B")] {
            let table = "data.0.item_str=COMMON\ndata.0.tag=\(title)\ndata.1.item_str=\(unique)\n"
            try Data(table.utf8).writeFile(input.appendingPathComponent(dir + "/rom/mod_hand_item_data.txt"))
        }
        let answer = try f.library.importSource(input, available: .max, media: f.media, imported: imported)
        let pack = try #require(answer["packs"].items.first)
        #expect(try pack["scene"].boolean && pack["skipped"].items.isEmpty)
        let cache = try apply(), id = try pack["id"].text
        let rows = try JSON.read(cache.appendingPathComponent("ready/scenes/\(id)/rows.json").path)["assets"]
        #expect(try rows.pairs.map(\.0).sorted() == ["item:A", "item:B", "item:COMMON"])
        #expect(try rows["item:COMMON"]["row"]["tag"].text == "甲")
    }

    private func importBareEffect() throws -> JSON {
        let folder = try f.folder("effect")
        try Data(count: 16).writeFile(folder.appendingPathComponent("rom/2d/aet_gam_eff004.bin"))
        try f.addFiles(["2d/spr_gam_eff004.farc"], to: folder)
        let answer = try f.library.importSource(folder, available: .max, media: f.media, imported: imported)
        return try #require(answer["packs"].items.first)
    }
}
