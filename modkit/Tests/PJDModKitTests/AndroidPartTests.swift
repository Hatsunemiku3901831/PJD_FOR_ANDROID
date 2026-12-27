import Foundation
import Testing
@testable import PJDModKit

struct AndroidPartTests {
    private let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    private var first: URL { root.appendingPathComponent("a/rom") }
    private var second: URL { root.appendingPathComponent("b/rom") }
    private var pack: DevicePackFiles {
        get throws {
            try DevicePackFiles(root, config: ["name": .string("自制")],
                                roots: ["a", "b"].map { root.appendingPathComponent($0) })
        }
    }

    private let base = DeviceFacts(
        modules: [1], customs: [0], cos: ["mikitm": [0]], items: ["mikitm": [1]], groups: [:],
        textures: [], categories: [], paths: ["light_param/a.txt": "Light_Param/A.txt",
            "sound/bgm/wrong.ogg": "sound/bgm/wrong.ogg", "sound/a.farc": "sound/a.farc"],
        chinese: ["light_param/a.txt"], archives: ["sound/a.farc": ["a"]], sprites: [:])

    private func module(_ id: Int, _ name: String, _ cos: Int) -> SongFields {
        ["id": String(id), "name": name, "chara": "MIKU", "cos": "COS_\(cos)"]
    }

    private func tables(_ rom: URL, _ modules: [SongFields], cos: [(Int, Int)], items: [SongFields] = [],
                        extras: [SongFields] = []) throws {
        let menu = propertyTable([("module", "data_list.length", modules)])
        try writeArchive([("gm_module_id.bin", [menu])], to: rom.appendingPathComponent("mod_gm_module_tbl.farc"), compressed: true)
        let codes = cos.map { ["id": String($0.0 - 1), "item.length": "1", "item.0": String($0.1)] }
        let roles = propertyTable([("cos", "length", codes), ("item", "length", items)])
        try writeArchive([("mikitm_tbl.txt", [roles])], to: rom.appendingPathComponent("mod_chritm_prop.farc"), compressed: true)
        if !extras.isEmpty {
            let data = propertyTable([("cstm_item", "data_list.length", extras)])
            try writeArchive([("gm_customize_item_id.bin", [data])],
                             to: rom.appendingPathComponent("mod_gm_customize_item_tbl.farc"), compressed: true)
        }
    }

    private func applied() throws -> (answer: JSON, part: JSON?) {
        let taken: JSON = ["items": .array([]), "sets": .array([]), "textures": .array([])]
        return try convertCostumes(pack, facts: base, glyphs: Glyphs("甲乙丙丁头饰 0123456789".unicodeScalars),
                                   out: root.appendingPathComponent("out"), ledger: .null, live: [],
                                   taken: taken, others: [:])
    }

    @Test func r06OtherMergesTablesInRootOrder() throws {
        defer { try? FileManager.default.removeItem(at: root) }
        try tables(first, [module(1, "甲", 12), module(2, "丙", 13)], cos: [(12, 1), (13, 1)])
        try tables(second, [module(1, "乙", 14), module(3, "丁", 14)], cos: [(12, 99), (14, 1)])
        try tables(second.appendingPathComponent("sub"), [module(4, "无效", 15)], cos: [(15, 1)])
        #expect(try pack.registrations["mod_gm_module_tbl.farc"]?.count == 2)
        let result = try applied()
        let rows = try result.answer["costumes"].items
        #expect(try rows.map { try $0["source"].integer } == [1, 2, 3])
        #expect(try rows.map { try $0["title"].text } == ["甲", "丙", "丁"])
        #expect(try rows.map { try $0["status"].text } == ["ok", "ok", "ok"])
        #expect(try result.part?["modules"].items.count == 3)
    }

    @Test func firstValidCostumeAndAccessoryWin() throws {
        defer { try? FileManager.default.removeItem(at: root) }
        let broken = ["id": "4", "chara": "MIKU", "parts": "BAD", "obj_id": "1"]
        let hair = ["id": "4", "chara": "MIKU", "parts": "KAMI", "obj_id": "9", "bind_module": "1"]
        let other = ["id": "5", "chara": "MIKU", "parts": "NECK", "obj_id": "1"]
        try tables(first, [module(1, "错误", 8), module(2, "乙", 12)],
                   cos: [(12, 1)], extras: [broken, other])
        try tables(second, [module(1, "甲", 13)], cos: [(13, 9)], items: [["no": "9"]], extras: [hair])
        try Data("cn.module.2 = '丙'\n".utf8).writeFile(first.appendingPathComponent("lang2/mod_str_array.toml"))
        try Data("cn.module.2 = '丁'\ncn.customize.4 = '头饰'\n".utf8)
            .writeFile(second.appendingPathComponent("lang2/mod_str_array.toml"))
        let result = try applied()
        let rows = try result.answer["costumes"].items, items = try result.answer["items"].items
        #expect(try rows.map { try $0["title"].text } == ["甲", "丙"])
        #expect(try items.map { try $0["source"].integer } == [4, 5])
        #expect(try items.first?["title"].text == "头饰")
        #expect(try items.allSatisfy { try $0["status"].text == "ok" })
        let part = try #require(result.part)
        #expect(try part["customs"].items.first?["bind_module"].text == part["modules"].items.first?["id"].text)
    }

    @Test func previewOnlyReadsRowsAndLeavesFilesAndNumbersUntouched() throws {
        defer { try? FileManager.default.removeItem(at: root) }
        let hair = ["id": "9", "name": "头饰", "chara": "MIKU", "parts": "KAMI", "obj_id": "1", "bind_module": "1"]
        try tables(first, [module(1, "甲", 12), module(2, "乙", 17)], cos: [(12, 1)], extras: [hair])
        try Data([1]).writeFile(first.appendingPathComponent("light_param/a.txt"))
        try Data([2]).writeFile(second.appendingPathComponent("Light_Param/A.txt"))
        try Data([0]).writeFile(second.appendingPathComponent("sound/bgm/wrong.ogg"))
        try writeArchive([("a", [Data([3])])], to: second.appendingPathComponent("sound/a.farc"), compressed: true)
        let before = try payloadFiles(root.path)
        var written = [Int]()
        let preview = try previewParts(pack, facts: base, resources: true) { _, _, _, bytes in written.append(bytes) }
        #expect(!written.isEmpty && written.allSatisfy { $0 == 0 })
        #expect(try before.matches(payloadFiles(root.path)))
        let rows = try preview["costumes"].items, items = try preview["items"].items
        #expect(try rows.map { try $0["status"].text } == ["ok", "rejected"])
        #expect(try rows.first?["sourceCos"].integer == 12)
        #expect(try rows.last?["reason"].text == "缺少衣装数据 COS_17")
        #expect(try items.first?["parts"].text == "KAMI")
        #expect(try items.first?["status"].text == "ok")
        #expect(try items.first?["title"].text == "头饰")
        #expect(rows.first?.get("cos") == nil && rows.first?.get("id") == nil)
        #expect(items.first?.get("id") == nil && preview.get("ledger") == nil)
        #expect(try preview["resources"].items.map { try $0["path"].text } == ["Light_Param/A.txt", "sound/a.farc"])
        #expect(try preview["notes"].strings == ["界面里的中文图片会换成包里的图片"])
        #expect(try preview["skipped"].items.first?["reason"].text == "不是 Ogg Vorbis")
        let out = root.appendingPathComponent("resources")
        let converted = try convertResources(pack, facts: base, out: out, taken: .array([]), costumes: true)
        for key in ["resources", "skipped", "notes"] {
            #expect(try preview[key].matches(converted.answer[key]))
        }
        #expect(try Data(contentsOf: out.appendingPathComponent("files/Light_Param/A.txt")) == Data([1]))

        // 中央目录完整但压缩成员损坏，导入和应用必须给出相同的跳过原因。
        let sound = second.appendingPathComponent("sound/a.farc")
        var damaged = try Data(contentsOf: sound)
        damaged.put(26, [0])
        try damaged.write(to: sound)
        let invalid = try previewParts(pack, facts: base, resources: true)
        let result = try convertResources(pack, facts: base, out: root.appendingPathComponent("bad"),
                                          taken: .array([]), costumes: true)
        #expect(try invalid["skipped"].matches(result.answer["skipped"]))
        #expect(try invalid["resources"].items.map { try $0["path"].text } == ["Light_Param/A.txt"])
        #expect(try invalid["skipped"].items.contains { try $0["reason"].text == "归档不完整" })
    }

    @Test func disabledResourceScanProducesAnEmptyListAndCanCancel() throws {
        defer { try? FileManager.default.removeItem(at: root) }
        try Data([1]).writeFile(first.appendingPathComponent("light_param/a.txt"))
        try FileManager.default.createDirectory(at: second, withIntermediateDirectories: true)
        let summary = try previewParts(pack, facts: base, resources: false)
        for key in ["costumes", "items", "resources", "skipped", "notes"] {
            #expect(try summary[key].items.isEmpty)
        }
        let error = #expect(throws: ModKitError.self) {
            try previewParts(pack, facts: base, resources: true) { _, _, _, _ in throw ModKitError("已取消") }
        }
        #expect(error?.message == "已取消")
    }

    @Test func invalidPartRowsYieldToLaterRegistrations() throws {
        defer { try? FileManager.default.removeItem(at: root) }
        let broken = ["no": "8", "objset.length": "1", "objset.0": "missing"]
        try tables(first, [module(1, "甲", 12), module(2, "乙", 13)], cos: [(12, 999), (13, 8)], items: [broken])
        try tables(second, [], cos: [(12, 1)], items: [["no": "8"]])
        let preview = try previewParts(pack, facts: base, resources: false)
        #expect(try preview["costumes"].items.map { try $0["status"].text } == ["ok", "ok"])
        let part = try #require(applied().part)
        let rows = try part["cos"]["mikitm"].items
        #expect(try rows.map { try $0["item.0"].text } == ["1", "20000"])
        #expect(try part["items"]["mikitm"].items.count == 1)
    }

    @Test func independentModelTablesKeepTheirOwnMeshAndTextureRows() throws {
        defer { try? FileManager.default.removeItem(at: root) }
        let textureData = textureSet([texture(4, 4, 6, Data(count: 8))])
        for (index, dir, title, group) in [(1, first, "甲", "A"), (2, second, "乙", "B")] {
            let item = ["no": String(index + 7), "objset.length": "1", "objset.0": group, "data.tex.0.chg": group]
            try tables(dir, [module(index, title, index + 11)], cos: [(index + 11, index + 7)], items: [item])
            let name = "mesh" + group
            let set = ObjectSet(id: 7, name: group, object: "o", texture: "t", archive: group + ".farc")
            let mesh = ObjectMesh(id: 3, set: 7, name: name)
            let missing = ObjectSet(id: 8, name: "B", object: "o", texture: "t", archive: "missing.farc")
            let sets = index == 1 ? [set, missing] : [set]
            try ObjectDB(sets, [mesh]).serialized().writeFile(dir.appendingPathComponent("objset/mod_obj_db.bin"))
            try textureDB([TextureRow(id: 100 + index, name: group)])
                .writeFile(dir.appendingPathComponent("objset/mod_tex_db.bin"))
            let model = modelData([(name, 3, [[100 + index]])], textures: [100 + index])
            try writeArchive([("o", [model]), ("t", [textureData])],
                             to: dir.appendingPathComponent("objset/" + set.archive), compressed: true)
            let osage = propertyTable([("cat", "length", [["name": group]]),
                                       ("obj", "length", [["name": name, "cat": group]])])
            try osage.writeFile(dir.appendingPathComponent("skin_param/mod_osage_setting.txt"))
        }
        let before = try payloadFiles(root.path)
        let preview = try previewParts(pack, facts: base, resources: false)
        #expect(try preview["costumes"].items.map { try $0["status"].text } == ["ok", "ok"])
        #expect(try before.matches(payloadFiles(root.path)))
        let part = try #require(applied().part)
        #expect(try part["meshes"].items.map { try $0.items[2].text } == ["meshA", "meshB"])
        #expect(try part["meshes"].items.map { try $0.items[1].integer } == [4000, 4001])
        let items = try part["items"]["mikitm"].items
        #expect(try items.map { try $0["data.tex.0.chg"].text } == ["PJD_90000", "PJD_90001"])
        #expect(try part["osage"].items.map { try $0["cat"].text } == ["A_4000", "B_4000"])
    }

    @Test func badKeysDoNotDiscardOtherRowsOfTheSameTable() throws {
        defer { try? FileManager.default.removeItem(at: root) }
        let broken = ["id": "not-a-number", "chara": "MIKU", "cos": "COS_012"]
        try tables(first, [broken, module(1, "甲", 12)], cos: [(12, 8)], items: [["no": "bad"], ["no": "8"]])
        try tables(second, [module(2, "乙", 13)], cos: [(13, 1)])
        let preview = try previewParts(pack, facts: base, resources: false)
        #expect(try preview["costumes"].items.map { try $0["title"].text } == ["甲", "乙"])
        #expect(try preview["costumes"].items.map { try $0["status"].text } == ["ok", "ok"])
        let notes = try preview["notes"].strings
        #expect(notes.contains { $0.contains("mod_gm_module_tbl.farc") && $0.contains("not-a-number") })
        #expect(notes.contains { $0.contains("mod_chritm_prop.farc") && $0.contains("bad") })
        #expect(try applied().part?["modules"].items.count == 2)
    }
}
