import Foundation
import Testing
@testable import PJDModKit

// 表和档案均为自制。在自制底上逐项列出日版占用的号、路径和成员。
struct ModuleFixture {
    let f: DeviceFixture
    let library: DeviceLibrary

    init(paths: [String] = [], archives: [String: [String]] = [:], sprites: [String: [String]] = [:],
         models: [String] = [], scarce: Bool = false, images: String = "fixture", sameRoot: URL? = nil,
         includeRin: Bool = false) throws {
        let f = try DeviceFixture(paths: paths, images: images, includeRin: includeRin)
        self.f = f
        let catalog = f.library.catalog, base = try catalog.facts()
        let groups = Dictionary(uniqueKeysWithValues: models.map {
            ($0.uppercased(), DeviceModelGroup(archive: "\($0).farc", object: "o.bin", texture: "t.bin",
                                               meshes: [(7, "MESH")]))
        })
        let facts = DeviceFacts(modules: scarce ? Set(1...1021) : base.modules,
                                customs: scarce ? Set(0...1533) : base.customs,
                                cos: base.cos, items: base.items, groups: groups, textures: base.textures,
                                categories: base.categories, paths: base.paths, chinese: base.chinese,
                                archives: archives, sprites: sprites)
        let custom = DeviceCatalog(inputs: catalog.inputs, manifest: catalog.manifest, product: catalog.product,
                                   romfs: catalog.romfs, facts: { facts }, font: catalog.font, sprites: catalog.sprites,
                                   hasAtlas: catalog.hasAtlas, coreVoices: catalog.coreVoices)
        library = DeviceLibrary(root: sameRoot ?? f.mods, base: f.library.base, catalog: custom)
    }

    func receive(_ folder: URL) throws -> String {
        let report = try library.importSource(folder, available: .max, media: f.media, imported: "测试")
        let row = try #require(report["packs"].items.first)
        try #require(row["result"].text == "imported", "\(row.pythonString)")
        return try row["id"].text
    }

    func row(_ id: String) throws -> JSON {
        try #require(library.list()["packs"].items.first { try $0["id"].text == id })
    }

    func files() throws -> [String] {
        let layer = try appliedFolder(library.root)
        let path = layer.appendingPathComponent("files.map")
        if !exists(path) { return [] }
        let map = try String(contentsOf: path, encoding: .utf8)
        let prefix = "/" + moduleLayer
        return map.split(separator: "\n").compactMap { line in
            guard line.hasPrefix(prefix) else { return nil }
            return String(line.dropFirst(prefix.count).prefix { $0 != "\t" })
        }.sorted()
    }

    func data(_ name: String) throws -> Data {
        try Data(contentsOf: appliedFile(library.root, moduleLayer + name))
    }

    func labels() throws -> [String] {
        let path = try appliedFolder(library.root).appendingPathComponent("tables/names.tsv")
        return try String(contentsOf: path, encoding: .utf8).split(separator: "\n").map(String.init)
    }

    func names(_ text: String, in folder: URL) throws {
        try Data(text.utf8).writeFile(folder.appendingPathComponent("rom/lang2/mod_str_array.toml"))
    }

    func accessories(_ rows: [(Int, String)], in folder: URL, item: Int = 1, bind: Int? = nil, label: String = "原名") throws {
        let items = rows.map { id, part in
            ["id": String(id), "chara": "MIKU", "parts": part, "obj_id": String(item),
             "name": "\(label)\(id)", "bind_module": String(bind ?? -1)]
        }
        let data = propertyTable([("cstm_item", "data_list.length", items)])
        try moduleArchive(folder, "mod_gm_customize_item_tbl.farc", [("gm_customize_item_id.bin", data)])
    }

    func suit(_ folder: URL, byte: UInt8, cos: Int = 1954, distinct: Bool = false, hair: Bool = false) throws {
        let suffix = distinct ? String(byte) : ""
        let name = "OWN" + suffix, meshName = "MESH" + suffix, file = name.lowercased() + ".farc"
        let module = ["id": "31", "chara": "MIKU", "cos": "COS_\(cos)", "name": "新装\(byte)"]
        let role = ["id": String(cos - 1), "item.length": "1", "item.0": "8"]
        let item = ["no": "8", "objset.length": "1", "objset.0": name, "data.tex.0.chg": "OWN_TEX",
                    "data.obj.length": "1", "data.obj.0.uid": meshName]
        let menu = propertyTable([("module", "data_list.length", [module])])
        let parts = propertyTable([("cos", "length", [role]), ("item", "length", [item])])
        try moduleArchive(folder, "mod_gm_module_tbl.farc", [("gm_module_id.bin", menu)])
        try moduleArchive(folder, "mod_chritm_prop.farc", [("mikitm_tbl.txt", parts)])
        let rom = folder.appendingPathComponent("rom")
        let set = ObjectSet(id: 4, name: name, object: "o.bin", texture: "t.bin", archive: file)
        let mesh = ObjectMesh(id: 7, set: 4, name: meshName)
        try ObjectDB([set], [mesh]).serialized().writeFile(rom.appendingPathComponent("objset/mod_obj_db.bin"))
        try textureDB([TextureRow(id: 500, name: "OWN_TEX")]).writeFile(rom.appendingPathComponent("objset/mod_tex_db.bin"))
        let model = modelData([(meshName, 7, [[500]])], textures: [500])
        let images = textureSet([texture(4, 4, 9, Data(repeating: byte, count: 16))])
        try moduleArchive(folder, "objset/" + file, [("o.bin", model), ("t.bin", images)])
        try Data([byte]).writeFile(rom.appendingPathComponent("skin_param/ext_skp_\(meshName.lowercased()).txt"))
        func thumb(_ value: UInt8, _ path: String) throws {
            var texture = threeLevelTexture
            texture.replaceSubrange(48..<112, with: Data(repeating: value, count: 64))
            texture.replaceSubrange(136..<152, with: Data(repeating: value + 20, count: 16))
            let image = spriteData([("T", texture)], [("A", rectangle(0, 0, 0, 8, 8, 8, 8))])
            try moduleArchive(folder, "2d/" + path + ".farc", [("old.bin", image)])
        }
        try thumb(byte, "spr_sel_md031cmn")
        if hair {
            try accessories([(41, "KAMI")], in: folder, item: 8, bind: 31, label: "发型\(byte)-")
            try thumb(byte + 10, "spr_cmnitm_thmb041")
        }
    }
}

let moduleLayer = "rom_switch_dlc/dlc_patch/rom/"

func moduleArchive(_ folder: URL, _ path: String, _ members: [(String, Data)]) throws {
    try writeArchive(members.map { ($0.0, [$0.1]) }, to: folder.appendingPathComponent("rom/" + path), compressed: true)
}
