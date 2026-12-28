import Foundation
import Testing
@testable import PJDModKit

struct AndroidCostumeTests {
    private let key = "performer.0.pv_costume"
    private let fallback = "没找到指定衣装，已用默认衣装"

    // 每行重新建库，先装歌和最后装歌各一次。日版 1 来自 DeviceFixture 的角色部件 0。
    @Test func own() throws { try binding("own") }
    @Test func unique() throws { try binding("unique") }
    @Test func several() throws { try binding("several") }
    @Test func official() throws {
        try binding("official")
        let t = try ModuleFixture(), forced = "performer.0.costume"
        let song = try t.receive(t.f.pack("原版强制", charts: [1], fields: [
            "performer.0.chara=MIK", "\(key)=1", "\(forced)=1",
        ]))
        let row = try t.row(song)["songs"].items[0]
        let slot = try row["slot"].integer
        try t.library.apply(mounted: [])
        let path = try appliedFile(t.f.mods, databasePath)
        let db = try parsePV(Data(contentsOf: path), path.path, only: slot)
        #expect(db.songs[slot]?[key] == "1" && db.songs[slot]?[forced] == "1")
        #expect(try row["recommended"].get(key) == nil)
        #expect(try row["recommended"][forced].get("package") == nil)
    }

    @Test func missing() throws {
        try binding("missing")
        // 两个强制字段在旧预制包中有固定映射。普通包要按本次启用的衣装重选。
        let t = try ModuleFixture(), forced = "performer.0.costume"
        let song = try t.receive(t.f.pack("强制衣装", charts: [1], fields: [
            "performer.0.chara=MIK", "\(key)=9886", "\(forced)=9886",
        ]))
        for value in [1, 2] {
            if value == 2 {
                let suit = try t.f.folder("另装")
                try t.suit(suit, byte: 1, cos: 9886)
                _ = try t.receive(suit)
            }
            let pack = try t.row(song), row = try pack["songs"].items[0]
            #expect(try pack["notes"].strings.contains(fallback) == (value == 1))
            let slot = try row["slot"].integer
            try t.library.apply(mounted: [])
            let path = try appliedFile(t.f.mods, databasePath)
            let db = try parsePV(Data(contentsOf: path), path.path, only: slot)
            for field in [key, forced] {
                let binding = try row["recommended"][field]
                #expect(try binding["source"].integer == 9886)
                #expect(try binding["costume"].integer == value)
                #expect(binding.get("originalModule") == nil)
                #expect((binding.get("module") == nil) == (value == 1))
                #expect(db.songs[slot]?[field] == String(value))
            }
        }
    }

    private func binding(_ name: String) throws {
        for reverse in [false, true] {
            let t = try ModuleFixture(includeRin: name == "missing"), f = t.f
            let character = name == "missing" ? "RIN" : "MIK", cos = name == "official" ? 1 : 1954
            let song = try f.pack("曲包", charts: [1], fields: ["performer.0.chara=\(character)", "\(key)=\(cos)"])
            if name == "own" { try t.suit(song, byte: 3, cos: cos, distinct: true) }
            var folders = [try f.folder("甲")]
            if name == "several" { folders.append(try f.folder("乙")) }
            for (i, folder) in folders.enumerated() { try t.suit(folder, byte: UInt8(i + 1), cos: cos, distinct: true) }
            folders.append(song)
            var ids = try (reverse ? Array(folders.reversed()) : folders).map(t.receive)
            if reverse { ids.reverse() }
            let songID = ids.last!
            try t.library.setOrder(ids)

            func check(_ owner: String?, note: String? = nil) throws {
                let before = try t.row(songID), row = try before["songs"].items[0]
                let expected = owner == nil ? 1 : name == "own" ? 3 : 2
                try t.library.apply(mounted: [])
                let path = try appliedFile(f.mods, databasePath), slot = try row["slot"].integer
                let db = try parsePV(Data(contentsOf: path), path.path, only: slot)
                #expect(db.songs[slot]?[key] == String(expected))
                #expect(db.songs[slot]?["performer.0.chara"] == character)
                for pack in [before, try t.row(songID)] {
                    let notes = try pack["notes"].strings.filter { $0.contains("衣装") }
                    if let note { #expect(notes == [note]) }
                    else { #expect(notes.isEmpty) }
                }
                if let owner {
                    let byte = UInt8(owner == songID ? 3 : owner == ids[0] ? 1 : 2)
                    let menu = try properties(DeviceArchive(t.data("end_gm_module_tbl.farc")).member("gm_module_id.bin"))
                    let index = try #require(propertyRows(menu, "module", "name").first { $0.1 == "新装\(byte)" }?.0)
                    let suit = Dictionary(uniqueKeysWithValues: propertyRecord(menu, "module", index))
                    #expect(suit["chara"] == "MIKU")
                    #expect(suit["cos"] == String(format: "COS_%03d", expected))
                    let data = try properties(DeviceArchive(t.data("end_chritm_prop.farc")).member("mikitm_tbl.txt"))
                    let role = try #require(propertyRows(data, "cos", "id").first { $0.1 == String(expected - 1) }?.0)
                    let cosData = Dictionary(uniqueKeysWithValues: propertyRecord(data, "cos", role))
                    let item = try #require(propertyRows(data, "item", "no").first { $0.1 == cosData["item.0"] }?.0)
                    let parts = Dictionary(uniqueKeysWithValues: propertyRecord(data, "item", item))
                    #expect(parts["objset.0"] == "OWN\(byte)")
                    let groups = try ObjectDB(t.data("objset/end_obj_db.bin"))
                    let group = try #require(groups.sets.first { $0.name == parts["objset.0"] })
                    let bundle = try DeviceArchive(t.data("objset/" + group.archive))
                    let mesh = try DeviceModel(bundle.member(group.object))
                    #expect(mesh.meshes.first?.name == "MESH\(byte)")
                    let image = try DeviceTextures(bundle.member(group.texture))
                    #expect(image.items[0].mips[0].pixels == Data(repeating: byte, count: 16))
                    let recommended = try row["recommended"][key]
                    #expect(try recommended["package"].text == owner)
                    #expect(try recommended["costume"].integer == expected)
                    #expect(try String(recommended["module"].integer) == suit["id"])
                    let module = try t.row(owner)["costumes"].items[0]
                    #expect(try module["cos"].integer == expected)
                    #expect(try String(module["id"].integer) == suit["id"])
                } else {
                    #expect(row.get("recommended")?.get(key)?.get("package") == nil)
                }
            }
            switch name {
            case "own": try check(songID)
            case "unique":
                try check(ids[0])
                try t.library.setEnabled(ids[0], enabled: false)
                try check(nil, note: fallback)
                try t.library.setEnabled(ids[0], enabled: true)
                try check(ids[0])
            case "several":
                try check(ids[0], note: "使用《甲》的衣装")
                try t.library.setOrder([ids[1], ids[0], songID])
                try check(ids[1], note: "使用《乙》的衣装")
                try t.library.delete(ids[1])
                try check(ids[0])
            case "official": try check(nil)
            default: try check(nil, note: fallback)
            }
        }
    }

    @Test func numbers() throws {
        let t = try ModuleFixture(scarce: true), f = t.f
        var ids = [String]()
        for (index, name) in ["甲", "乙", "丙"].enumerated() {
            let dir = try f.folder(name)
            try f.addCostumes(index == 2 ? [(34, 1504), (33, 1503)] : [(31, 1300 + index)], to: dir)
            if index == 2 { try t.accessories([(84, "BACK"), (81, "KAMI"), (83, "FACE")], in: dir) }
            ids.append(try t.receive(dir))
        }
        let song = try t.receive(f.pack("曲包", charts: [1], fields: ["performer.0.chara=MIK", "\(key)=1504"]))
        try t.library.apply(mounted: [])
        let path = try appliedFile(f.mods, databasePath), slot = try t.row(song)["songs"].items[0]["slot"].integer
        let db = try parsePV(Data(contentsOf: path), path.path, only: slot)
        #expect(db.songs[slot]?[key] == "1")
        let low = try t.row(ids[2]), clothes = try low["costumes"].items, items = try low["items"].items
        #expect(try clothes.allSatisfy { try $0["status"].text == "deferred" })
        #expect(try clothes.allSatisfy { try $0["reason"].text == "衣装号用完了，停用其他衣装就能放进来" })
        let extra = try #require(items.first { try $0["source"].integer == 84 })
        #expect(try extra["reason"].text == "发型和配饰号用完了，停用其他发型或配饰就能放进来")
        #expect(try t.row(song)["notes"].strings.contains(fallback))
        #expect(try t.labels().count == 4)
        try t.library.setOrder([ids[2], ids[0], ids[1], song])
        try t.library.apply(mounted: [])
        let ledger = try JSON.read(f.mods.appendingPathComponent("ledger.json").path)
        let modules = try ledger["modules"].items
        #expect(try Set(modules.map { try $0["original"].integer }) == [33, 34])
        #expect(try Set(modules.map { try $0["slot"].integer }) == [1022, 1023])
        #expect(try modules.allSatisfy { try $0["pack"].text == ids[2] })
        #expect(try Set(ledger["items"].items.map { try $0["kind"].text }) == ["hair", "accessory"])
        #expect(try Set(ledger["items"].items.map { try $0["slot"].integer }) == [1534, 1535])
        #expect(try t.row(song)["songs"].items[0]["recommended"][key]["package"].text == ids[2])
        let reopened = DeviceLibrary(root: f.mods, base: t.library.base, catalog: t.library.catalog)
        #expect(try !reopened.list()["pending"].boolean)
        try reopened.setEnabled(ids[2], enabled: false)
        try reopened.apply(mounted: [])
        #expect(try t.labels().count == 2)
        try reopened.setEnabled(ids[2], enabled: true)
        try reopened.apply(mounted: [])
        #expect(try t.labels().count == 4)
        #expect(try !inventory(f.mods.path).contains { $0.hasSuffix("costumes.json") })
    }

    @Test func names() throws {
        let t = try ModuleFixture(), f = t.f
        let a = try f.folder("字甲"), b = try f.folder("字乙"), own = try f.folder("衣")
        try t.names("""
        306 = '旧衣名'
        309 = '旧名'
        977 = '旧发型'
        cn.309 = '中文旧名'
        module.32 = '通用甲'
        en.module.33 = '英文甲'
        cn.customize.42 = '领先'
        cn.cstm_item.42 = '别名'
        module.35 = 123
        """, in: a)
        try t.names("""
        cn.module.31 = '分组乙'
        cn.module.32 = '中文乙'
        cn.module.33 = '简中乙'
        cn.module.35 = '正确'
        """, in: b)
        let entries = (31...36).map { ["id": String($0), "chara": "MIKU", "cos": "COS_1954", "name": "登记\($0)"] }
        try f.addCostumes([(31, 1954)], to: own)
        try moduleArchive(own, "mod_gm_module_tbl.farc",
                          [("gm_module_id.bin", propertyTable([("module", "data_list.length", entries)]))])
        try t.accessories([(41, "KAMI"), (42, "FACE")], in: own)
        let first = try t.receive(a), second = try t.receive(b), owner = try t.receive(own)
        try #require(t.row(first).get("reason") == nil)
        try #require(t.row(second).get("reason") == nil)
        func check(_ names: [String]) throws {
            try t.library.apply(mounted: [])
            let rows = try t.row(owner), lines = try t.labels()
            let all = try rows["costumes"].items + rows["items"].items
            #expect(try all.map { try $0["title"].text } == names)
            #expect(lines.count == names.count)
            let modules = try properties(DeviceArchive(t.data("end_gm_module_tbl.farc")).member("gm_module_id.bin"))
            let items = try properties(DeviceArchive(t.data("end_gm_customize_item_tbl.farc")).member("gm_customize_item_id.bin"))
            var menu = [String]()
            for (kind, table, prefix) in [(1, modules, "module"), (2, items, "cstm_item")] {
                for (index, number) in propertyRows(table, prefix, "id") {
                    let fields = Dictionary(uniqueKeysWithValues: propertyRecord(table, prefix, index))
                    let label = try #require(fields["name"])
                    menu.append("\(kind)\t\(number)\t\(label)")
                }
            }
            #expect(menu.sorted() == lines.sorted())
            for (i, row) in all.enumerated() {
                let line = try "\(i < 6 ? 1 : 2)\t\(row["id"].integer)\t\(names[i])"
                #expect(lines.contains(line))
            }
        }
        try check(["分组乙", "通用甲", "英文甲", "中文旧名", "正确", "登记36", "旧发型", "领先"])
        try t.library.setOrder([second, first, owner])
        try check(["分组乙", "中文乙", "简中乙", "中文旧名", "正确", "登记36", "旧发型", "领先"])
        try t.library.setEnabled(second, enabled: false)
        try check(["旧衣名", "通用甲", "英文甲", "中文旧名", "登记35", "登记36", "旧发型", "领先"])
    }

    @Test func mixed() throws {
        let scene = try SceneFixture("混合")
        let f = scene.f
        try scene.motions()
        scene.songs(["motion.01=PV101_TURN"])
        scene.field(["field.01.stage=STG_OFFICIAL"])
        try f.addCostumes([(31, 1954)], to: scene.folder)
        try scene.put("mod_gm_customize_item_tbl.farc", Data([0]))
        try scene.put("lang2/mod_str_array.toml", Data("cn.module.31=无引号".utf8))
        try scene.put("Light_Param/A.txt", Data([7]))
        try scene.put("osage_play_data/a.farc", Data([1]))
        try scene.put("osage_play_data/mod_opd_db.txt", Data([2]))
        let pack = try scene.receive()
        try scene.verify(f.library, "3d")
        #expect(try pack["costumes"].items[0]["status"].text == "ok")
        let notes = try pack["notes"].strings
        #expect(notes.contains { $0.contains("mod_gm_customize_item_tbl.farc") })
        #expect(notes.contains { $0.contains("文字表格式有误") })
        #expect(notes.contains { $0.contains("OPD") && $0.contains("2") })
        #expect(try Data(contentsOf: appliedFile(f.mods, moduleLayer + "light_param/a.txt")) == Data([7]))
        _ = try appliedFile(f.mods, moduleLayer + "end_gm_module_tbl.farc")
        #expect(try !inventory(f.mods.path).contains { $0.lowercased().contains("osage_play_data/") })
    }

    @Test func collision() throws {
        let t = try ModuleFixture(paths: ["objset/own.farc"], models: ["own"])
        for (i, name) in ["甲", "乙"].enumerated() {
            let dir = try t.f.folder(name)
            try t.suit(dir, byte: UInt8(i + 1), hair: true)
            _ = try t.receive(dir)
        }
        try t.library.apply(mounted: [])
        let objects = try ObjectDB(t.data("objset/end_obj_db.bin"))
        try #require(objects.sets.count == 2)
        #expect(Set(objects.sets.map { $0.name.uppercased() } + ["OWN"]).count == 3)
        #expect(Set(objects.sets.map { $0.archive.lowercased() } + ["own.farc"]).count == 3)
        let roles = try properties(DeviceArchive(t.data("end_chritm_prop.farc")).member("mikitm_tbl.txt"))
        let modules = try properties(DeviceArchive(t.data("end_gm_module_tbl.farc")).member("gm_module_id.bin"))
        let hair = try properties(DeviceArchive(t.data("end_gm_customize_item_tbl.farc")).member("gm_customize_item_id.bin"))
        let labels = try t.labels()
        #expect(labels.count == 4 && Set(labels).count == 4)
        let rows = propertyRows(roles, "item", "objset.0").map(\.1)
        #expect(rows == objects.sets.map(\.name))
        var pixels = [UInt8](), textures = Set<Int>()
        for (i, set) in objects.sets.enumerated() {
            let part = try DeviceArchive(t.data("objset/" + set.archive))
            let model = try DeviceModel(part.member(set.object))
            let expected = 90000 + i
            #expect(model.textures == [expected])
            let record = Dictionary(uniqueKeysWithValues: propertyRecord(roles, "item", i))
            #expect(record["data.tex.0.chg"] == "PJD_\(expected)")
            #expect(record["data.obj.0.uid"] == model.meshes[0].name)
            textures.formUnion(model.textures)
            let image = try DeviceTextures(part.member(set.texture))
            pixels.append(image.items[0].mips[0].pixels.first!)
            let mesh = try #require(objects.meshes.first { $0.set == set.id })
            let physics = try t.data("skin_param/ext_skp_" + mesh.name.lowercased() + ".txt")
            #expect(physics.first == pixels.last)
            #expect(model.meshes.contains { $0.1.uppercased() == mesh.name.uppercased() })
            let b = UInt8(i + 1)
            let module = Dictionary(uniqueKeysWithValues: propertyRecord(modules, "module", i))
            let item = Dictionary(uniqueKeysWithValues: propertyRecord(hair, "cstm_item", i))
            let id = try #require(module["id"].flatMap(Int.init))
            let aid = try #require(item["id"].flatMap(Int.init))
            #expect(item["bind_module"] == String(id))
            #expect(item["obj_id"] == record["no"])
            #expect(labels.contains("1\t\(id)\t新装\(b)"))
            #expect(labels.contains("2\t\(aid)\t发型\(b)-41"))
            for (path, value) in [(String(format: "spr_sel_md%03dcmn", id), b),
                                  (String(format: "spr_cmnitm_thmb%03d", aid), b + 10)] {
                let data = try DeviceArchive(t.data("2d/" + path + ".farc")).member(path + ".bin")
                let levels = try DeviceSprites(data).images.items[0].mips
                try #require(levels.count == 2)
                #expect(levels[0].pixels == Data(repeating: value, count: 64))
                #expect(levels[1].pixels == Data(repeating: value + 20, count: 16))
            }
        }
        #expect(pixels == [1, 2])
        #expect(textures == [90000, 90001])
        let thumbs = try t.files().filter { $0.hasPrefix("2d/spr_sel_md") }
        #expect(thumbs.count == 2)
        for path in thumbs {
            let data = try DeviceArchive(t.data(path)).data(0)
            #expect(try DeviceSprites(data).images.items[0].mips.count == 2)
        }
    }

    @Test func skin() throws {
        let t = try ModuleFixture()
        let dir = try t.f.folder("物理")
        try t.suit(dir, byte: 1)
        try moduleArchive(dir, "skin_param/own.farc", [("a.txt", Data([75]))])
        var lines = ["farc_list.length=2", "farc_list.0=own.farc", "farc_list.1=missing.farc",
                     "motion.length=4", "pv.length=0", "motion.3.name=BAD", "motion.3.skp.length=2"]
        for i in 0..<3 {
            lines += ["motion.\(i).name=TURN", "motion.\(i).skp.length=1", "motion.\(i).skp.0.obj=MESH",
                      "motion.\(i).skp.0.farc=\(i == 2 ? 1 : 0)"]
        }
        try Data((lines.joined(separator: "\n") + "\n").utf8)
            .writeFile(dir.appendingPathComponent("rom/skin_param/mod_sp_skp_db.txt"))
        let id = try t.receive(dir)
        try t.library.apply(mounted: [])
        let notes = try t.row(id)["notes"].strings
        #expect(notes.contains { $0.contains("缺少皮肤参数文件") })
        #expect(notes.contains { $0.contains("motion.3") })
        let index = try Dictionary(uniqueKeysWithValues: properties(t.data("skin_param/end_sp_skp_db.txt")))
        #expect(index["motion.length"] == "2")
        #expect(index["farc_list.length"] == "1")
        #expect(index["motion.0.name"] == "TURN" && index["motion.1.name"] == "TURN")
        #expect(index["motion.0.skp.0.obj"] == "MESH" && index["motion.1.skp.0.obj"] == "MESH")
        let file = try #require(index["farc_list.0"])
        #expect(try DeviceArchive(t.data("skin_param/" + file)).member("a.txt") == Data([75]))
    }

    @Test func disabled() throws {
        let t = try ModuleFixture(paths: ["light_param/A.txt"])
        let dir = try t.f.folder("停用")
        try t.f.addCostumes([(31, 1954)], to: dir)
        try t.accessories([(41, "KAMI"), (42, "FACE")], in: dir, bind: 31)
        try t.f.addFiles(["light_param/a.txt"], to: dir)
        let before = try payloadFiles(t.library.base.files.path)
        let id = try t.receive(dir)
        try t.library.apply(mounted: [])
        #expect(try t.labels().count == 3)
        let ledger = t.f.mods.appendingPathComponent("ledger.json")
        let numbers = try Data(contentsOf: ledger)
        try t.library.setEnabled(id, enabled: false)
        try t.library.apply(mounted: [])
        #expect(try t.files().isEmpty)
        let path = try appliedFolder(t.f.mods).appendingPathComponent("tables/names.tsv")
        #expect(try Data(contentsOf: path).isEmpty)
        #expect(try Data(contentsOf: ledger) == numbers)
        #expect(try before.matches(payloadFiles(t.library.base.files.path)))
    }
}
