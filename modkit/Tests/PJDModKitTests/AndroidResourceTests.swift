import Foundation
import Testing
@testable import PJDModKit

struct AndroidResourceTests {
    private let sheet = ["A", "B", "C"]

    private func atlas(_ order: [Int]) -> Data {
        let textures = order.map { ("T\($0)", texture(4, 4, 9, Data(repeating: UInt8($0), count: 16))) }
        let rows = order.enumerated().map { (sheet[$0.element - 1], rectangle($0.offset, 0, 0, 4, 4, 4, 4)) }
        return spriteData(textures, rows)
    }

    private func reasons(_ pack: JSON) throws -> [String: String] {
        var result = [String: String]()
        for group in try pack["skipped"].items {
            for path in try group["paths"].strings { result[path.lowercased()] = try group["reason"].text }
        }
        return result
    }

    @discardableResult
    private func check(_ t: ModuleFixture, _ dir: URL, _ paths: [String], generated: [String] = []) throws -> [String: String] {
        let id = try t.receive(dir), before = try t.row(id)
        #expect(try before["resources"].items.map { try $0["path"].text }.sorted() == paths.sorted())
        try t.library.apply(mounted: [])
        let actual = try t.files()
        #expect(actual == (paths + generated).sorted())
        let after = try reasons(t.row(id))
        #expect(try after == reasons(before))
        return after
    }

    @Test func sound() throws {
        let wanted = ["sound/SE.farc", "sound/bgm/Menu.ogg", "sound/UI.farc"]
        let dirs = ["sound/se.farc": ["SE_A"], "sound/ui.farc": ["OK"], "sound/bad.farc": ["NO"]]
        let t = try ModuleFixture(paths: wanted + ["sound/Bad.farc", "sound/bgm/Bad.ogg"], archives: dirs)
        let dir = try t.f.folder("声音")
        try moduleArchive(dir, "SOUND/se.farc", [("SE_A", Data([1]))])
        try moduleArchive(dir, "sound/ui.farc", [("OK", Data([2]))])
        try moduleArchive(dir, "sound/bad.farc", [("OK", Data([3]))])
        try sine.writeFile(dir.appendingPathComponent("rom/sound/bgm/menu.ogg"))
        try Data([0]).writeFile(dir.appendingPathComponent("rom/sound/bgm/bad.ogg"))
        let rejected = try check(t, dir, wanted)
        #expect(rejected["sound/bad.farc"]?.contains("NO") == true)
        #expect(rejected["sound/bgm/bad.ogg"]?.contains("Vorbis") == true)
        #expect(try DeviceArchive(t.data(wanted[0])).member("SE_A") == Data([1]))
        #expect(try t.data(wanted[1]) == sine)
        #expect(try DeviceArchive(t.data(wanted[2])).member("OK") == Data([2]))
    }

    @Test func parameters() throws {
        let wanted = ["light_param/L.txt", "ibl/I.ibl", "stage_param/S.txt", "add_param/A.adp", "pv_param/P/x.txt"]
        let paths = wanted + ["particle/None.farc"]
        let t = try ModuleFixture(paths: paths), dir = try t.f.folder("参数")
        try t.f.addFiles(paths.map { $0.lowercased() }, to: dir)
        let rejected = try check(t, dir, wanted)
        #expect(rejected["particle/none.farc"] != nil)
        for name in wanted { #expect(try t.data(name) == Data(name.lowercased().utf8)) }
    }

    @Test func archives() throws {
        let wanted = ["objset/Own.farc", "auth_3d/FX.farc", "2d/spr_box.farc"]
        let paths = wanted + ["objset/Missing.farc", "objset/Other.farc", "auth_3d/bad.farc", "2d/spr_cut.farc"]
        let t = try ModuleFixture(paths: paths, archives: ["auth_3d/fx.farc": ["turn"], "auth_3d/bad.farc": ["turn"]],
                                  sprites: ["spr_box.bin": sheet, "spr_cut.bin": sheet], models: ["Own", "Missing", "Other"])
        let dir = try t.f.folder("归档")
        for (path, id, name) in [("own", 7, "MESH"), ("missing", 7, "MISS"), ("other", 9, "MESH")] {
            let model = modelData([(name, id, [[450]])], textures: [450])
            try moduleArchive(dir, "objset/\(path).farc", [("o.bin", model), ("t.bin", textureSet([threeLevelTexture]))])
        }
        try moduleArchive(dir, "auth_3d/fx.farc", [("turn", Data([9]))])
        try moduleArchive(dir, "auth_3d/bad.farc", [("other", Data([9]))])
        try moduleArchive(dir, "2d/spr_box.farc", [("spr_box.bin", atlas([1, 2, 3]))])
        try moduleArchive(dir, "2d/spr_cut.farc", [("spr_cut.bin", atlas([1, 3]))])
        let rejected = try check(t, dir, wanted)
        #expect(rejected["objset/missing.farc"]?.contains("MESH") == true)
        #expect(rejected["objset/other.farc"]?.contains("MESH") == true)
        #expect(rejected["auth_3d/bad.farc"]?.contains("turn") == true)
        #expect(rejected["2d/spr_cut.farc"]?.contains("B") == true)
        #expect(try DeviceArchive(t.data(wanted[1])).member("turn") == Data([9]))
    }

    @Test func atlas() throws {
        let paths = ["2d/spr_menu.farc", "2d/spr_other.farc", "2d/spr_pair.farc"]
        let t = try ModuleFixture(paths: paths, sprites: ["spr_menu.bin": sheet, "spr_other.bin": sheet,
                                                          "spr_pair.bin": ["A", "B"]])
        let dir = try t.f.folder("图集")
        try moduleArchive(dir, paths[0], [("SPR_MENU.BIN", atlas([2, 3, 1]))])
        try moduleArchive(dir, paths[1], [("spr_other.bin", atlas([2, 1]))])
        let blocks = Data(repeating: 1, count: 16) + Data(repeating: 2, count: 16)
        let left = rectangle(0, 0, 0, 4, 4, 8, 4), right = rectangle(0, 4, 0, 4, 4, 8, 4)
        let pair = spriteData([("T", texture(8, 4, 9, blocks))], [("B", right), ("A", left)])
        try moduleArchive(dir, paths[2], [("spr_pair.bin", pair)])
        let rejected = try check(t, dir, [paths[0], paths[2]])
        #expect(rejected[paths[1]]?.contains("C") == true)
        let raw = try t.data(paths[0])
        let table = try DeviceSprites(DeviceArchive(raw).member("spr_menu.bin"))
        #expect(table.names == sheet)
        for (i, row) in table.rows.enumerated() {
            let index = try row.word(0)
            #expect(table.images.items[index].mips[0].pixels == Data(repeating: UInt8(i + 1), count: 16))
        }
        let rawPair = try t.data(paths[2])
        let shared = try DeviceSprites(DeviceArchive(rawPair).member("spr_pair.bin"))
        #expect(shared.names == ["A", "B"])
        #expect(shared.rows == [left, right])
        #expect(shared.images.items.count == 1)
        #expect(shared.images.items[0].mips[0].pixels == blocks)
        if let root = ProcessInfo.processInfo.environment["PJD_RESOURCE_CASE"] {
            try rawPair.writeFile(URL(fileURLWithPath: root).appendingPathComponent("pair.farc"))
            try raw.writeFile(URL(fileURLWithPath: root).appendingPathComponent("atlas.farc"))
        }
    }

    @Test func managed() throws {
        let names = ["pv_db.txt", "objset/obj_db.bin", "2d/spr_db.bin", "auth_3d/auth_3d_db.bin", "pv_field.txt",
                     "fontmap.farc", "stage_data.bin", "rob/mot_db.farc"]
        let lamp = "light_param/keep.txt"
        let t = try ModuleFixture(paths: names + [lamp]), dir = try t.f.folder("统一生成")
        try t.f.addFiles(names + [lamp], to: dir)
        let rejected = try check(t, dir, [lamp])
        for name in names { #expect(rejected[name] == "由应用统一生成，不能替换", "\(name)") }
    }

    @Test func music() throws {
        let names = ["script/pv_001_easy.dsc", "sound/song/pv_001.ogg"]
        let lamp = "light_param/keep.txt"
        let t = try ModuleFixture(paths: names + [lamp]), dir = try t.f.folder("原版歌曲")
        try t.f.addFiles(names + [lamp], to: dir)
        let rejected = try check(t, dir, [lamp])
        for name in names { #expect(rejected[name] == "不改原版歌曲", "\(name)") }
    }

    @Test func absent() throws {
        let same = "light_param/missing.txt", other = "light_param/other.txt"
        let t = try ModuleFixture(), a = try t.f.folder("甲"), b = try t.f.folder("乙")
        try t.f.addFiles([same], to: a)
        try t.f.addFiles([same, other], to: b)
        let first = try t.receive(a), second = try t.receive(b)
        let notes = try reasons(t.row(second))
        #expect(notes[same] == "这是给《甲》打的补丁，现在用不了")
        #expect(notes[other] == "游戏里没有这个文件，可能要先装对应的 DLC")
        try t.library.setEnabled(first, enabled: false)
        #expect(try reasons(t.row(second))[same] == notes[other])
        let added = try ModuleFixture(paths: [same, other], images: "other", sameRoot: t.f.mods)
        try added.library.apply(mounted: [])
        #expect(try added.files() == [same, other])
        #expect(try added.data(same) == Data(same.utf8))

        let model = "objset/own1.farc", suit = try t.f.folder("衣装"), patch = try t.f.folder("补丁")
        try t.suit(suit, byte: 1, distinct: true)
        try t.f.addFiles([model], to: patch)
        let owner = try t.receive(suit), requester = try t.receive(patch)
        #expect(try !reasons(t.row(owner)).keys.contains(model))
        #expect(try reasons(t.row(requester))[model] == "这是给《衣装》打的补丁，现在用不了")
        try t.library.setEnabled(owner, enabled: false)
        #expect(try reasons(t.row(requester))[model] == notes[other])
    }

    @Test func limits() throws {
        let paths = ["2d/spr_large.farc", "2d/spr_bad.farc", "2d/spr_ok.farc", "light_param/keep.txt"]
        let t = try ModuleFixture(paths: paths, sprites: ["spr_large.bin": sheet, "spr_bad.bin": sheet, "spr_ok.bin": sheet])
        let dir = try t.f.folder("限额")
        let member = "spr_large.bin"
        var data = try farcData("FArC", [(member, Data([1]))], gzip: true)
        let size = 12 + member.utf8.count + 1 + 8
        data.replaceSubrange(size..<size + 4, with: [0x0c, 0, 0, 1])
        try data.writeFile(dir.appendingPathComponent("rom/" + paths[0]))
        try farcData("FARC", [], gzip: false, flags: 4).writeFile(dir.appendingPathComponent("rom/" + paths[1]))
        try moduleArchive(dir, paths[2], [("spr_ok.bin", atlas([2, 3, 1]))])
        try t.f.addFiles([paths[3]], to: dir)
        let rejected = try check(t, dir, Array(paths.suffix(2)))
        #expect(rejected[paths[0]]?.contains("图集太大") == true)
        #expect(rejected[paths[1]]?.contains("加密") == true)
        var changed = t.library
        changed.sceneLimits = try SceneLimits(["atlasBytes": .int(1)])
        let pack = try changed.list()["packs"].items[0]
        #expect(try reasons(pack)[paths[2]]?.contains("图集太大") == true)
        try changed.apply(mounted: [])
        #expect(try t.files() == [paths[3]])
        try t.library.apply(mounted: [])
        #expect(try t.files() == Array(paths.suffix(2)))

        // 从低限额收包，先升到恰好等于解包长度，再降一字节，始终只读第一份原件。
        let exact = try ModuleFixture(paths: Array(paths.suffix(2)), sprites: ["spr_ok.bin": sheet])
        let second = try exact.f.folder("边界")
        let valid = atlas([1, 2, 3])
        try moduleArchive(second, paths[2], [("spr_ok.bin", valid)])
        try exact.f.addFiles([paths[3]], to: second)
        let compressed = try Data(contentsOf: second.appendingPathComponent("rom/" + paths[2]))
        #expect(compressed.count < valid.count)
        var limit = exact.library
        limit.sceneLimits = try SceneLimits(["atlasBytes": .int(valid.count - 1)])
        let imported = try limit.importSource(second, available: .max, media: exact.f.media, imported: "首次")
        let original = try imported["packs"].items[0]
        #expect(try reasons(original)[paths[2]]?.contains("图集太大") == true)
        for bytes in [valid.count - 1, valid.count, valid.count - 1] {
            limit.sceneLimits = try SceneLimits(["atlasBytes": .int(bytes)])
            let row = try limit.list()["packs"].items[0]
            #expect(try row["input"].matches(original["input"]))
            let accepted = bytes == valid.count
            let expected = accepted ? Array(paths.suffix(2)) : [paths[3]]
            #expect(try row["resources"].items.map { try $0["path"].text } == expected)
            #expect(try (reasons(row)[paths[2]] == nil) == accepted)
            try limit.apply(mounted: [])
            #expect(try exact.files() == expected)
            if accepted { #expect(try exact.data(paths[2]) == compressed) }
        }
    }

    @Test func songOwned() throws {
        let paths = ["light_param/pv701_l.txt", "stage_param/PV_701.txt", "light_param/pv7010_l.txt"]
        let t = try ModuleFixture(paths: paths), dir = try t.f.pack("歌曲", charts: [1], first: 701)
        try t.f.addFiles(paths, to: dir)
        // 歌曲层另写公共宽表。普通替换只能有 pv7010，宽表只新增换号后的封面和独立小图组。
        try check(t, dir, [paths[2]], generated: ["2d/spr_db.bin"])
        let groups = try SpriteDB(t.data("2d/spr_db.bin"), wide: true).groups
        let song = try t.library.list()["packs"].items[0]["songs"].items[0]
        let slot = try song["slot"].integer
        #expect(slot != 701)
        let added = groups.filter { $0.name.hasPrefix("SPR_SEL_PV") && $0.name != "SPR_SEL_PVTMB" }
        #expect(added.map(\.name) == [String(format: "SPR_SEL_PV%03d", slot), "SPR_SEL_PVTMB_MOD"])
        #expect(try t.data(paths[2]) == Data(paths[2].utf8))
    }

    @Test func order() throws {
        let paths = ["light_param/L.txt", "sound/SE.farc"]
        let t = try ModuleFixture(paths: paths, archives: ["sound/se.farc": ["ok"]])
        var ids = [String]()
        for (i, name) in ["甲", "乙"].enumerated() {
            let dir = try t.f.folder(name)
            try Data([UInt8(i)]).writeFile(dir.appendingPathComponent("rom/light_param/l.txt"))
            try moduleArchive(dir, "sound/se.farc", [(i == 0 ? "bad" : "ok", Data([8]))])
            ids.append(try t.receive(dir))
        }
        for i in [0, 1] {
            try t.library.setOrder([ids[i], ids[1-i]])
            let covered = try t.row(ids[1-i])["resources"].items[0]
            #expect(try covered["winner"].text == ids[i])
            #expect(try covered["reason"].text == (i == 0 ? "被《甲》盖住" : "被《乙》盖住"))
            try t.library.apply(mounted: [])
            #expect(try t.data(paths[0]) == Data([UInt8(i)]))
            #expect(try DeviceArchive(t.data(paths[1])).member("ok") == Data([8]))
        }
        try t.library.setEnabled(ids[1], enabled: false)
        try t.library.apply(mounted: [])
        #expect(try t.files() == [paths[0]])
    }
}
