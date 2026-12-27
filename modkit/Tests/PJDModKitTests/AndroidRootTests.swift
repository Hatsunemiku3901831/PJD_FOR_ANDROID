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
}
