import Foundation
@testable import PJDModKit

final class DeviceFixture {
    let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    let mods: URL, media: URL, library: DeviceLibrary
    private static let slots = [1, 2]

    init(paths: [String] = ["light_param/B.txt", "light_param/a.txt"], images: String = "fixture", includeRin: Bool = false,
         atlas: Data? = nil) throws {
        mods = root.appendingPathComponent("Mods")
        media = root.appendingPathComponent("media")
        for dir in [mods, media] { try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true) }
        let source = root.appendingPathComponent("source")
        let fixed = try Self.originals.get()
        for (path, data) in fixed.files { try data.writeFile(source.appendingPathComponent(path)) }
        if let atlas { try atlas.writeFile(source.appendingPathComponent("jp/spr_sel_pvtmb.bin")) }
        let sprites = SharedSprites(databaseHash: fixed.spriteHash, archiveHash: "", atlasHash: atlas.map(sha256) ?? "")
        let font = try ChineseFont(fixed.font)
        if includeRin {
            let body = try farcPack("rinitm_tbl.txt", Data("cos.0.id=0\n".utf8))
            try body.writeFile(source.appendingPathComponent("rom/rom_ps4_patch/rom/chritm_prop.farc"))
        }
        let romfs = try inventory(source.appendingPathComponent("rom").path)
        let roles = deviceRoles.map { role -> (String, JSON) in
            let miku = role.table == "mikitm"
            let standard = miku || (includeRin && role.table == "rinitm")
            return (role.table, ["cos": .array(standard ? [.int(0)] : []), "items": .array(miku ? [.int(1)] : [])])
        }
        let assets: JSON = [
            "format": .string("pjdios-device-assets/1"), "modules": .array([.int(1)]), "customs": .array([]),
            "roles": .object(roles), "sets": [:], "textures": .array([]), "categories": .array([]),
            "files": .strings(paths), "chinese": .array([]), "archives": [:],
        ]
        try assets.save(source.appendingPathComponent("assets.json").path)
        let files = try inventory(source.path).map { ($0, try Data(contentsOf: source.appendingPathComponent($0))) }
        let folder = root.appendingPathComponent("DeviceBase")
        try DeviceBase.write(folder, sources: files, occupied: Set(Self.slots), romfs: romfs, kit: "fixture", images: images, songMax: 24575)
        let base = try DeviceBase(folder)
        let catalog = try DeviceCatalog(base, font: font, sprites: sprites)
        library = DeviceLibrary(root: mods, base: base, catalog: catalog)
    }

    deinit { try? FileManager.default.removeItem(at: root) }

    func pack(_ name: String, charts: [Int], badAudio: Int? = nil, fields: [String] = [],
              first: Int = 101) throws -> URL {
        let folder = root.appendingPathComponent(name)
        if FileManager.default.fileExists(atPath: folder.path) { try FileManager.default.removeItem(at: folder) }
        // R01。自制包必须显式选择自己的内容根。
        try Data("id = \"\(name)\"\nname = \"\(name)\"\ninclude = [\".\"]\n".utf8).writeFile(folder.appendingPathComponent("config.toml"))
        let rom = folder.appendingPathComponent("rom"), ids = charts.indices.map { String(format: "%03d", first + $0) }
        var db = ""
        for (id, variant) in zip(ids, charts) {
            db += """
            pv_\(id).difficulty.easy.0.edition=0
            pv_\(id).difficulty.easy.0.level=PV_LV_01_0
            pv_\(id).difficulty.easy.0.script_file_name=rom/script/pv_\(id)_easy.dsc
            pv_\(id).difficulty.easy.0.script_format=0x14050921
            pv_\(id).difficulty.easy.0.version=1
            pv_\(id).difficulty.easy.length=1
            pv_\(id).movie_file_name=rom/movie/pv_\(id).usm
            pv_\(id).song_file_name=rom/sound/song/pv_\(id).ogg
            pv_\(id).song_name=甲

            """
            // S03。所有完整的自制歌都明确声明五个必需键。
            for value in ["song_name_reading=A", "bpm=120", "date=20261201"] {
                let prefix = value.prefix { $0 != "=" } + "="
                if !fields.contains(where: { $0.hasPrefix(prefix) }) { db += "pv_\(id).\(value)\n" }
            }
            for field in fields { db += "pv_\(id).\(field)\n" }
            let chart = Data.words([0x14050921,1,0,25,67,1,68,1,58,1200,6,1,120000+variant,86000,0,220000,500,0,1,100000,32,0])
            try chart.writeFile(rom.appendingPathComponent("script/pv_\(id)_easy.dsc"))
            try (Int(id) == badAudio ? Data("bad".utf8) : sine).writeFile(rom.appendingPathComponent("sound/song/pv_\(id).ogg"))
            try Self.cover(id).writeFile(rom.appendingPathComponent("2d/spr_sel_pv\(id).farc"))
        }
        try Data(db.utf8).writeFile(rom.appendingPathComponent("mod_pv_db.txt"))
        try Self.thumbnails(ids).writeFile(rom.appendingPathComponent("2d/spr_sel_pvtmb.farc"))
        return folder
    }

    func folder(_ name: String) throws -> URL {
        let folder = root.appendingPathComponent(name)
        if FileManager.default.fileExists(atPath: folder.path) { try FileManager.default.removeItem(at: folder) }
        try Data("id = \"\(name)\"\ninclude = [\".\"]\n".utf8).writeFile(folder.appendingPathComponent("config.toml"))
        return folder
    }

    func addCostumes(_ suits: [(source: Int, cos: Int)], to folder: URL, item: Int = 1) throws {
        let rom = folder.appendingPathComponent("rom")
        let modules = suits.map { ["id": String($0.source), "chara": "MIKU", "cos": "COS_\($0.cos)"] }
        let cos = suits.map { ["id": String($0.cos - 1), "item.length": "1", "item.0": String(item)] }
        let menu = propertyTable([("module", "data_list.length", modules)])
        let roles = propertyTable([("cos", "length", cos), ("item", "length", [])])
        try writeArchive([("gm_module_id.bin", [menu])], to: rom.appendingPathComponent("mod_gm_module_tbl.farc"),
                         compressed: true)
        try writeArchive([("mikitm_tbl.txt", [roles])], to: rom.appendingPathComponent("mod_chritm_prop.farc"),
                         compressed: true)
    }

    func addFiles(_ paths: [String], to folder: URL) throws {
        for path in paths { try Data(path.utf8).writeFile(folder.appendingPathComponent("rom/" + path)) }
    }

    // 只共用不变的字节。每个用例独立写文件、建底和修改自己的副本。
    private static let originals = Result {
        let sprites = try art()
        let raw = font()
        var files = [("game.tsv", Data("fixture".utf8))]
        for path in [spritePath, "rom_switch_cn/rom/2d/spr_db.bin", spriteSource] {
            files.append(("rom/" + path, sprites))
        }
        files.append(("rom/" + String(fontPath.dropFirst(6)), try farcPack("fontmap.bin", raw)))
        let costumes = try farcPack("mik_itm_tbl.txt", Data("cos.0.id=0\n".utf8))
        for path in ["rom/" + switchRoot + "chritm_prop.farc", "rom/rom_ps4_patch/rom/chritm_prop.farc",
                     "rom/rom_ps4_dlc/rom/mdata_chritm_prop.farc"] {
            files.append((path, costumes))
        }
        let db = slots.map { "pv_\(String(format: "%03d", $0)).song_name=乙\n" }.joined()
        let menu = slots.enumerated().map { "pv_list.\($0.offset).id=\($0.element)\n" }.sorted().joined()
        let gm = try packList(Data((menu + "pv_list.data_list.length=\(slots.count)\n").utf8))
        files.append(("rom/" + databasePath, Data(db.utf8)))
        files.append(("rom/" + listPath, gm))
        return (files: files, font: raw, spriteHash: sha256(sprites))
    }

    private static func font() -> Data {
        var raw = Data(count: 1024)
        raw.put(0, [0x33484d46,0,20,32])
        for i in 0..<20 {
            let header = 128 + 32*i, offset = 768 + 8*i
            raw.put(32 + 4*i, [header])
            raw.put(header, [i,0,0,0,0,1,offset])
            raw.put(offset, [0x10041,18 << 24])
        }
        raw.put(128 + 32*18 + 20, [2,960])
        for (i, char) in "甲乙".unicodeScalars.enumerated() {
            raw.put(960 + 8*i, [Int(char.value), i | (1 << 16) | (34 << 24)])
        }
        return raw
    }

    private static func cover(_ id: String) throws -> Data {
        let tex = texture(4,4,2,Data.words(Array(repeating: 0xff0000ff, count: 16)))
        let rect = rectangle(0,0,0,4,4,4,4)
        let raw = spriteData([("MERGE_D5COMP_0",tex), ("MERGE_D5COMP_1",tex)],
                             ["BG","JK","LOGO"].map { ("SONG_\($0)\(id)",rect) })
        return try farcPack("spr_sel_pv\(id).bin", raw)
    }

    private static func thumbnails(_ ids: [String]) throws -> Data {
        let rect = rectangle(0,2,2,128,64,132,68)
        let raw = spriteData([("TEX",texture(132,68,9,Data(count: 132*68)))], ids.map { ($0,rect) })
        return try farcPack("spr_sel_pvtmb.bin", raw)
    }

    private static func art() throws -> Data {
        var groups = (0..<3926).map { SpriteGroup($0, "G\($0)", "g\($0).bin", $0) }
        groups[3915] = SpriteGroup(3915, "SPR_SEL_PVTMB", "spr_sel_pvtmb.bin", 3915)
        let db = SpriteDB(groups, [SpriteRow(0, "S0", 0)])
        return try db.serialized()
    }
}
