import Foundation
import Testing
@testable import PJDModKit

struct AndroidRootTests {
    let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)

    // LibraryCases.tsv R01-MISSING、R01-STRING、R01-EMPTY、R02-SKIP、R02-PRIORITY。
    @Test func includeItems() throws {
        defer { try? FileManager.default.removeItem(at: root) }
        try Data().writeFile(root.appendingPathComponent("file"))
        for dir in ["a", "b"] { try Data().writeFile(root.appendingPathComponent(dir + "/rom/art")) }
        for tomlText in ["name='no roots'", "include='.'", "include=[]"] {
            let config = try toml(Data(tomlText.utf8))
            let (_, folders) = try sources(root, config: config, device: true)
            #expect(folders.isEmpty)
        }
        let config = try toml(Data(#"include=['','../out','missing','file','a','a','b']"#.utf8))
        let (_, folders) = try sources(root, config: config, device: true)
        #expect(folders.map(\.lastPathComponent) == ["a", "b"])
        let mixed = try toml(Data(#"include=['a',7,'.']"#.utf8))
        let (_, picked) = try sources(root, config: mixed, device: true)
        #expect(picked.map(\.path) == [root.appendingPathComponent("a").path, root.path])
        let rejected = try AndroidRoots(root, config: config).notes
        for pos in 1...4 { #expect(rejected.contains { $0.contains("第 \(pos) 项") }) }
        #expect(try AndroidRoots(root, config: mixed).notes.first?.contains("第 2 项") == true)
        #expect(try AndroidRoots(root, config: ["include": .string(".")]).notes == ["include 不是数组，没有读取内容目录"])
    }

    // R03-CN、R04-CASE、R05-FIRST。包内先比 include，才比语言。
    @Test func rootPriority() throws {
        defer { try? FileManager.default.removeItem(at: root) }
        let expected = Data("abc".utf8)
        try expected.writeFile(root.appendingPathComponent("a/rom/2D/Test.bin"))
        try Data("12345".utf8).writeFile(root.appendingPathComponent("rom_steam_cn/rom/2d/test.bin"))
        let config = try toml(Data(#"include=['A','.']"#.utf8))
        let (_, roots) = try sources(root, config: config, device: true)
        let pack = try DevicePackFiles(root, config: config, roots: roots)
        #expect(try pack.read("2d/test.bin") == expected)
        #expect(pack.keys == ["2d/test.bin"])
    }

    @Test func languageViews() throws {
        defer { try? FileManager.default.removeItem(at: root) }
        let names = ["rom_steam_cn/", "rom_switch_cn/", "rom_steam/", "rom_switch/", "", "rom_steam_en/", "rom_ps4/"]
        for (i, name) in names.enumerated() {
            try Data([UInt8(i + 1)]).writeFile(root.appendingPathComponent(name + "rom/2d/name"))
        }
        try Data("语言目录".utf8).writeFile(root.appendingPathComponent("rom_steam_cn/rom/lang2/mod_str_array.toml"))
        try Data("普通目录".utf8).writeFile(root.appendingPathComponent("rom/lang2/mod_str_array.toml"))
        // R03、P30。简中和日语取不同的首根。语言目录中的文字表不能遮住普通根。
        for i in 0...5 {
            let cn = try DevicePackFiles(root, config: [:], roots: [root])
            let jp = try DevicePackFiles(root, config: [:], roots: [root], chinese: false)
            #expect(try cn.read("2D/Name") == (i == 5 ? Data() : Data([UInt8(i+1)])))
            #expect(try jp.read("2d/name") == (i == 5 ? Data() : Data([UInt8(max(3, i+1))])))
            #expect(try cn.read("lang2/mod_str_array.toml") == Data("普通目录".utf8))
            #expect(cn.notes == ["文字表请放在 rom/lang2 下"])
            if i < 5 { try FileManager.default.removeItem(at: root.appendingPathComponent(names[i] + "rom/2d/name")) }
        }
    }

    // R06-SONGS。两根同键取第一个，表内其他原号都保留。
    @Test func songRegistrations() throws {
        defer { try? FileManager.default.removeItem(at: root) }
        try Data(#"include=['a','b']"#.utf8).writeFile(root.appendingPathComponent("config.toml"))
        for (dir, fields) in [
            ("a/rom_steam_cn", "pv_820.song_name=甲\npv_821.song_name=独有一\n"),
            ("b", "pv_820.song_name=乙\npv_822.song_name=独有二\n"),
            ("b/rom/sub", "pv_823.song_name=不该出现\n"),
        ] {
            try Data(fields.utf8).writeFile(root.appendingPathComponent(dir + "/rom/mod_pv_db.txt"))
        }
        let songs = try discoverSongs(root, device: true)
        #expect(songs.map(\.pv).sorted() == [820, 821, 822])
        #expect(songs.first { $0.pv == 820 }?.song["song_name"] == "甲")
    }

    @Test func songFirstValid() throws {
        // R06。820 仅乙有效，821 均有效，822 均无音符。无效记录不占原号，也不拼档位。
        let f = try DeviceFixture(), folder = try f.folder("A")
        let config = "id='A'\nname='A'\ninclude=['a','b']\n"
        try Data(config.utf8).write(to: folder.appendingPathComponent("config.toml"))
        let blank = Data.words([0x14050921, 1, 0, 25, 1, 100000, 32, 0])
        for (name, variant) in [("a", 1), ("b", 2)] {
            let pack = try f.pack(name, charts: [variant, variant, variant], first: 820)
            let rom = folder.appendingPathComponent(name + "/rom")
            try FileManager.default.createDirectory(at: rom.deletingLastPathComponent(), withIntermediateDirectories: true)
            try FileManager.default.moveItem(at: pack.appendingPathComponent("rom"), to: rom)
            try blank.write(to: rom.appendingPathComponent("script/pv_822_easy.dsc"))
            if name == "a" {
                // R05。即使 820 的登记选乙，普通文件仍优先读甲的同路径 hard。
                let easy = rom.appendingPathComponent("script/pv_820_easy.dsc")
                try FileManager.default.copyItem(at: easy, to: rom.appendingPathComponent("script/pv_820_hard.dsc"))
                try blank.write(to: easy)
            } else {
                let db = rom.appendingPathComponent("mod_pv_db.txt")
                let text = try String(contentsOf: db, encoding: .utf8)
                    .replacingOccurrences(of: "easy", with: "hard")
                    .replacingOccurrences(of: "song_name=甲", with: "song_name=乙")
                try Data(text.utf8).write(to: db)
                for n in 820...822 {
                    let script = "script/pv_\(n)_"
                    try FileManager.default.moveItem(at: rom.appendingPathComponent(script + "easy.dsc"),
                                                    to: rom.appendingPathComponent(script + "hard.dsc"))
                }
            }
        }
        // identity.md 算法，Python 直接对夹具原谱求得，hard 也必须是第一根的 variant=1。
        let hard = "96ea992430d555c28073ca06feafd7fcc02ca4a9ec2261ff708ca6297913d44d"
        let easy = "e9f272ab37845220ee974babaa9e85006b429b8e1af51acafc7136782e2fa818"
        let report = try f.library.importSource(folder, available: .max, media: f.media, imported: "fixture")
        let pack = try #require(report["packs"].items.first)
        try #require(pack["result"].text == "imported")
        let preview = try #require(f.library.list()["packs"].items.first)
        for doc in [pack, preview] {
            let rows = try doc["songs"].items
            try #require(rows.map { try $0["original"].integer } == [820, 821, 822])
            #expect(try rows.map { try $0["status"].text } == ["ok", "ok", "rejected"])
            #expect(try rows.map { try $0["title"].text } == ["乙", "甲", "甲"])
            #expect(try rows[0].get("revision")?.text == hard)
            #expect(try rows[1]["revision"].text == easy)
            // S08、I13。各根均无可用谱面。
            #expect(try rows[2]["reason"].text == "没有可用谱面，简单第 1 槽：谱面里没有音符")
        }
        try f.library.apply(mounted: [])
        let db = try appliedFile(f.mods, databasePath)
        let songs = try parsePV(Data(contentsOf: db), db.path).songs
        #expect(songs[983]?["song_name"] == "乙")
        #expect(songs[983]?["difficulty.hard.0.script_file_name"] != nil)
        #expect(songs[983]?["difficulty.easy.0.script_file_name"] == nil)
        #expect(songs[984]?["song_name"] == "甲")
        #expect(songs[984]?["difficulty.easy.0.script_file_name"] != nil)
        #expect(songs[984]?["difficulty.hard.0.script_file_name"] == nil)
        let table = try appliedFolder(f.mods).appendingPathComponent("tables/roster.tsv")
        let actual = try String(contentsOf: table, encoding: .utf8)
        #expect(actual == "983\tmods-a-559aead0-820/pv-820\t\(hard)\t0\n"
                + "984\tmods-a-559aead0-821/pv-821\t\(easy)\t0\n")
        // R04。独立命令行列歌也按相同规则查配置、选登记，不依赖导入后的库。
        try FileManager.default.moveItem(at: folder.appendingPathComponent("config.toml"),
                                        to: folder.appendingPathComponent("CONFIG.TOML"))
        let scanned = try discoverSongs(folder)
        #expect(scanned.map { $0.song["song_name"] } == ["乙", "甲", "甲"])
    }
}
