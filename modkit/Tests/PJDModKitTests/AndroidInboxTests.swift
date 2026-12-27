import Foundation
import Testing
@testable import PJDModKit

final class AndroidInboxTests {
    private let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    deinit { try? FileManager.default.removeItem(at: root) }

    private func receive(_ f: DeviceFixture, _ input: URL, supplied: JSON? = nil) throws -> JSON {
        try f.library.importSource(input, available: .max, media: f.media, imported: "now", supplied: supplied)
    }

    // 保留原始文件名字节，能覆盖非法编码。
    private func zip(_ names: [Data], flags: Int = 0, contents: Data = Data("abc".utf8)) throws -> URL {
        let file = root.appendingPathComponent("input.zip")
        let files = names.map { ($0, contents) }
        try AndroidArchiveFixture.zip(files, flags: flags).writeFile(file)
        return file
    }

    @Test func formatParity() throws {
        // P01-FORMATS。五个空库使用同一组原始字节。期望由自制源直接取得。
        let source = try DeviceFixture()
        let folder = try source.pack("Demo", charts: [1], first: 820)
        let config = "name='Demo'\nauthor='Alice'\ninclude=['.']\n"
        try Data(config.utf8).write(to: folder.appendingPathComponent("config.toml"))
        let fixture = try AndroidArchiveFixture(folder)
        let inputs = [("demo.zip", fixture.zip), ("demo.7z", fixture.seven),
                      ("four.rar", fixture.rar4), ("five.rar", fixture.rar5)]
        var sources = [folder]
        for (name, archive) in inputs {
            let file = root.appendingPathComponent(name)
            try archive.writeFile(file)
            #expect(try androidArchiveSize(file) == fixture.bytes, "\(name)")
            let out = root.appendingPathComponent("inspect/" + name)
            try androidExtractArchive(file, to: out)
            #expect(try payloadFiles(out.path).matches(payloadFiles(folder.path)), "\(name)")
            sources.append(file)
        }
        for input in sources {
            let f = try DeviceFixture()
            let result = try receive(f, input)
            let reports = try result["packs"].items
            try #require(reports.count == 1)
            let id = "mods-demo-alice-8ce45ac7"
            #expect(try reports[0]["id"].text == id)
            #expect(try reports[0]["songs"].items.map { try $0["original"].integer } == [820])
            let pack = try JSON.read(f.mods.appendingPathComponent("Packs/\(id)/pack.json").path)
            let path = try "files/\(pack["input"].text)/data"
            let stored = f.mods.appendingPathComponent(path)
            for file in ["config.toml", "rom/mod_pv_db.txt", "rom/script/pv_820_easy.dsc"] {
                let original = try Data(contentsOf: folder.appendingPathComponent(file))
                #expect(try Data(contentsOf: stored.appendingPathComponent(file)) == original, "\(input.lastPathComponent)：\(file)")
            }
            #expect(try f.library.list()["packs"].items.count == 1)
        }
    }

    @Test func filenamePages() throws {
        // P02。未置位时按 932、936 顺序判定。C2 A9 同时又是合法的 UTF-8 字节。
        let cases: [([UInt8], String)] = [
            ([0x93, 0xfa], "日"), ([0xd6, 0xd0], "中"), ([0xf0, 0x40], "餈"),
            ([0xb1], "ｱ"), ([0xc2, 0xa9], "漏"), ([0x81, 0xad], "伃"),
        ]
        let file = try zip(cases.map { Data($0.0) + Data("/config.toml".utf8) })
        let input = try FileHandle(forReadingFrom: file)
        defer { try? input.close() }
        #expect(try zipNames(input) == cases.map { $0.1 + "/config.toml" })
        let out = root.appendingPathComponent("output")
        try androidExtractArchive(file, to: out)
        #expect(try inventory(out.path) == cases.map { $0.1 + "/config.toml" }.sorted())
        let config = Data("include=['.']\n".utf8)
        let marked = try zip([Data("歌/config.toml".utf8)], flags: 0x800, contents: config)
        try androidExtractArchive(marked, to: out)
        let song = out.appendingPathComponent("歌")
        #expect(try Data(contentsOf: song.appendingPathComponent("config.toml")) == config)
        #expect(try sources(song).1.map(\.path) == [song.path])
        let invalid = try zip([Data([0x93, 0xfa])], flags: 0x800)
        let error = #expect(throws: ModKitError.self) { try androidArchiveSize(invalid) }
        #expect(error?.message.contains("UTF-8") == true)
    }

    @Test func omittedFiles() throws {
        let skip = ["a/rom/osage_play_data/X", "a/photo_print/Y", "a/Logs/a", "a/test.DLL"]
        let keep = ["a/config.toml", "a/other/unknown.xyz", "a/mylogs/a", "a/test.dll.txt"]
        let file = try zip((skip + keep).map { Data($0.utf8) })
        let out = root.appendingPathComponent("out")
        #expect(try androidArchiveSize(file) == 12)
        var omitted = [String]()
        try androidExtractArchive(file, to: out, omitted: { omitted.append($0) })
        #expect(omitted == skip)
        #expect(try inventory(out.path) == keep.sorted())
    }

    @Test func nestedConfigs() throws {
        let source = root.appendingPathComponent("wrapper")
        for file in ["config.toml", "b/config.toml", "a/config.toml", "old/pack.json"] {
            try Data().writeFile(source.appendingPathComponent(file))
        }
        let found = try androidFolders(source, name: "demo.zip")
        #expect(found.map(\.lastPathComponent) == ["wrapper", "a", "b"])
        #expect(androidNested(source, among: found))
        #expect(!androidNested(source.appendingPathComponent("a"), among: found))

        // P06-NESTED。根下配置只有预览，里面的 Full 才有歌。
        let f = try DeviceFixture()
        let shell = try f.folder("Shell")
        try Data("preview".utf8).write(to: shell.appendingPathComponent("preview.png"))
        let full = try f.pack("Full", charts: [1], first: 820)
        try FileManager.default.moveItem(at: full, to: shell.appendingPathComponent("Full"))
        let zip = root.appendingPathComponent("shell.zip")
        try AndroidArchiveFixture(shell).zip.writeFile(zip)
        let result = try receive(f, zip)
        let packs = try result["packs"].items
        try #require(packs.count == 1)
        #expect(try packs[0]["folder"].text == "Full")
        #expect(try packs[0]["songs"].items.map { try $0["original"].integer } == [820])
        #expect(try result["notes"].strings.contains { $0.contains("里面") && $0.contains("外层") })
        #expect(try f.library.orderedPackages().count == 1)

        // P01-MULTI。第二份 TOML 不完整，前后两包仍可各自生效。
        let other = try DeviceFixture()
        let many = root.appendingPathComponent("many")
        try FileManager.default.createDirectory(at: many, withIntermediateDirectories: true)
        for (i, name) in ["01", "02", "03"].enumerated() {
            let folder = try other.pack(name, charts: [1], first: 820 + i)
            if i == 1 { try Data("name='broken".utf8).write(to: folder.appendingPathComponent("config.toml")) }
            try FileManager.default.moveItem(at: folder, to: many.appendingPathComponent(name))
        }
        let multiple = root.appendingPathComponent("multiple.zip")
        try AndroidArchiveFixture(many).zip.writeFile(multiple)
        let rows = try receive(other, multiple)["packs"].items
        try #require(rows.count == 3)
        #expect(try rows.map { try $0["folder"].text } == ["01", "02", "03"])
        #expect(try rows.map { try $0["result"].text } == ["imported", "rejected", "imported"])
        #expect(try rows[1]["reason"].text.contains("config.toml"))
        let retained = try other.library.orderedPackages()
        #expect(try retained.map { try $0["songs"].items[0]["original"].integer } == [820, 822])
    }

    @Test func emptyReports() throws {
        // P07-SKIP、P07-REJECT。未知文件与两首歌均无可用谱的原因分开报告。
        let f = try DeviceFixture()
        let skipped = try f.folder("unused")
        try f.addFiles(["demo.xyz"], to: skipped)
        let unused = try receive(f, skipped)["packs"].items
        try #require(unused.count == 1)
        #expect(try unused[0]["songs"].items.isEmpty)
        let reason = try #require(unused[0]["skipped"].items.first)
        #expect(try reason["paths"].strings == ["demo.xyz"])
        #expect(try !reason["reason"].text.isEmpty)
        let folder = try f.pack("empty", charts: [1, 2], first: 820)
        let blank = Data.words([0x14050921, 1, 0, 25, 1, 100000, 32, 0])
        for number in [820, 821] {
            try blank.write(to: folder.appendingPathComponent("rom/script/pv_\(number)_easy.dsc"))
        }
        let reports = try receive(f, folder)["packs"].items
        try #require(reports.count == 1)
        let rows = try reports[0]["songs"].items
        #expect(try rows.map { try $0["original"].integer } == [820, 821])
        #expect(try rows.map { try $0["status"].text } == ["rejected", "rejected"])
        #expect(try rows.allSatisfy { try $0["reason"].text.contains("没有音符") })
        #expect(try reports[0]["reason"].text != unused[0]["reason"].text)
    }

    @Test func rootNames() throws {
        let top = root.appendingPathComponent("临时名.2")
        let child = top.appendingPathComponent("Poke\u{301}mon")
        let label = "Demo_123.suffix.zip"
        #expect(androidPackageName(top, root: top, name: label, archive: true) == "Demo_123.suffix")
        #expect(androidPackageName(top, root: top, name: label, archive: false) == "临时名.2")
        let name = androidPackageName(child, root: top, name: label, archive: true)
        #expect(name.utf8.elementsEqual("Pokémon".utf8))

        // U03。配置直接放在归档根上时改名会产生新身份，放在同名子目录时只会更新。
        let f = try DeviceFixture()
        let folder = try f.pack("Pokémon", charts: [1], first: 820)
        try Data("include=['.']\n".utf8).write(to: folder.appendingPathComponent("config.toml"))
        let direct = try AndroidArchiveFixture(folder).zip
        try FileManager.default.createDirectory(at: top, withIntermediateDirectories: true)
        try FileManager.default.moveItem(at: folder, to: child)
        let wrapped = try AndroidArchiveFixture(top).zip
        let ids = ["mods-demo-123-site8-9cf0cf3c", "mods-other-5e0d2241", "mods-pok-mon-749896ed"]
        for (i, filename) in ["Demo_123_site8.zip", "Other.zip", "A.zip", "B.zip"].enumerated() {
            let zip = root.appendingPathComponent(filename)
            try (i < 2 ? direct : wrapped).writeFile(zip)
            let packs = try receive(f, zip)["packs"].items
            try #require(packs.count == 1)
            #expect(try packs[0]["id"].text == ids[min(i, 2)])
            #expect(try packs[0]["result"].text == (i == 3 ? "updated" : "imported"))
            #expect(try packs[0]["notes"].strings.contains { $0.contains("没有写名字") && $0.contains("另一个包") })
        }
        #expect(try f.library.list()["packs"].items.map { try $0["id"].text } == ids)
    }

    @Test func cliRoots() throws {
        let folder = root.appendingPathComponent("temporary")
        let wrapper = root.appendingPathComponent("Outer")
        try Data("name='空壳'\n".utf8).writeFile(wrapper.appendingPathComponent("config.toml"))
        for dir in [folder, wrapper.appendingPathComponent("Pokémon")] {
            try Data("include=['.']\n".utf8).writeFile(dir.appendingPathComponent("config.toml"))
            try Data("pv_820.song_name=甲\n".utf8).writeFile(dir.appendingPathComponent("rom/mod_pv_db.txt"))
        }
        let songs = try discoverPackages([("Demo_123_site8.zip", folder), ("Outer", wrapper)])
        #expect(try songs.map { try $0["pid"].text } ==
                ["mods-demo-123-site8-9cf0cf3c-820", "mods-pok-mon-749896ed-820"])
        #expect(try songs.map { try $0["label"].text } == ["Demo_123_site8.zip", "Outer/Pokémon"])
    }

    @Test func cliRejectsOldPack() throws {
        // P04-OLD。内部转换可正常产出的完整 A1 单曲也不能反过来充当外部包。
        let f = try DeviceFixture()
        let source = try f.pack("Demo", charts: [1], first: 1369)
        let config = "name='Demo'\nauthor='Eden Project Team'\ninclude=['.']\n"
        try Data(config.utf8).write(to: source.appendingPathComponent("config.toml"))
        let item = try #require(discoverSongs(source).first)
        #expect(item.pid == "edenclubmixpack-1369")
        let folder = root.appendingPathComponent("inbox/Old")
        let job = try SongConversion(item, slot: .int(900), root: f.root, bindings: [:])
        _ = try job.convert(media: f.media, movies: f.root.appendingPathComponent("movies"), out: folder)
        let error = #expect(throws: ModKitError.self) {
            try discoverInbox(folder.deletingLastPathComponent(), scratch: self.root)
        }
        #expect(error?.message.contains("找不到 config.toml") == true)
        let zip = root.appendingPathComponent("Old.zip")
        try AndroidArchiveFixture(folder).zip.writeFile(zip)
        let extracted = root.appendingPathComponent("extracted")
        try androidExtractArchive(zip, to: extracted)
        let missing = #expect(throws: ModKitError.self) { try discoverPackages([("Old.zip", extracted)]) }
        #expect(missing?.message.contains("找不到 config.toml") == true)
        for input in [folder, zip] {
            let result = try receive(f, input)
            #expect(try result["rejected"].text.contains("找不到 config.toml"))
            #expect(try result["packs"].items.isEmpty)
            #expect(try f.library.list()["packs"].items.isEmpty)
        }
    }

    @Test func noticeOrMissingConfig() throws {
        // P04、P05。即使只有一个小文件，旧预制入口、补丁与孤谱也不是下载说明。
        let cases: [([String], Int, Bool)] = [
            (["readme.TXT"], 100, true), (["page.URL", "page.html"], 4096, true), (["intro.md"], 2, true),
            (["readme.txt"], 4097, false), (["a.txt", "b.txt", "c.txt"], 10, false),
            (["notes.txt", "rom/script/a.dsc"], 88, false), (["rom/mod_pv_db.txt"], 80, false),
            (["rom/script/a.dsc"], 88, false),
            (["pack.json", "songs.json", "files.json"], 25, false),
        ]
        for (i, item) in cases.enumerated() {
            let (names, size, notice) = item
            let folder = root.appendingPathComponent(String(i))
            for name in names { try Data(count: size).writeFile(folder.appendingPathComponent(name)) }
            let error = #expect(throws: ModKitError.self) { try androidFolders(folder, name: "示例.zip") }
            let text = notice ? "作者把 MOD 放在别处" : "找不到 config.toml"
            #expect(error?.message.contains(text) == true)
        }
    }

    @Test func originAndPreview() throws {
        let file = root.appendingPathComponent("mod.json")
        try Data("PNG".utf8).writeFile(root.appendingPathComponent("preview.png"))
        for (site, type, date) in [("gamebanana", "mods", "1970-01-01T08:00:05+08:00"),
                                   ("gamebanana", "sounds", "1970-01-01T00:00:05"),
                                   ("gamebanana", "wips", "1970-01-01T00:00:05.100Z"),
                                   ("divamodarchive", "posts", "1969-12-31T23:00:05-01:00")] {
            let json: JSON = ["homepage": .string("https://\(site).com/\(type)/17/"),
                              "lastupdate": .string(date), "uploader": .string("not used"), "avatar": .string("ignore")]
            try json.save(file.path)
            let expected: JSON = ["source": ["site": .string(site), "type": .string(type), "id": .int(17),
                                             "updated": .int(5)], "preview": .string("preview.png")]
            #expect(try androidMetadata(root, supplied: nil).matches(expected))
        }
        let supplied: JSON = ["site": .string("gamebanana"), "id": .int(18), "type": .string("mods")]
        #expect(try androidMetadata(root, supplied: supplied)["source"].matches(supplied))
        let unknown: JSON = ["homepage": .string("https://gamebanana.com.example.invalid/mods/18")]
        try unknown.save(file.path)
        #expect(try androidMetadata(root, supplied: nil).get("source") == nil)
        let badDate: JSON = ["homepage": .string("https://gamebanana.com/mods/18"), "lastupdate": .string("x")]
        try badDate.save(file.path)
        #expect(try androidMetadata(root, supplied: nil)["source"].get("updated") == nil)

        // P11-META、P04-UNKNOWN。自制 1×1 灰度 PNG，像素值分别为 17 和 18。
        let icons = [
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAAAAAA6fptVAAAACklEQVR4nGMQBAAAEwASpgy+1QAAAABJRU5ErkJggg==",
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAAAAAA6fptVAAAACklEQVR4nGMQAgAAFAATAh172wAAAABJRU5ErkJggg==",
        ]
        let f = try DeviceFixture()
        let folder = try f.pack("Demo", charts: [1], first: 820)
        let id = "mods-demo-alice-8ce45ac7"
        for (i, base64) in icons.enumerated() {
            let config = "name='Demo'\nauthor='Alice'\ninclude=['.']\n" + (i == 1 ? "custom_demo=7\n" : "")
            try Data(config.utf8).write(to: folder.appendingPathComponent("config.toml"))
            let metadata: JSON = ["homepage": .string("https://gamebanana.com/mods/\(i + 17)")]
            try metadata.save(folder.appendingPathComponent("mod.json").path)
            let png = try #require(Data(base64Encoded: base64))
            try png.write(to: folder.appendingPathComponent("preview.png"))
            let reports = try receive(f, folder)["packs"].items
            try #require(reports.count == 1)
            #expect(try reports[0]["result"].text == (i == 0 ? "imported" : "updated"))
            #expect(try reports[0]["id"].text == id)
            #expect(try reports[0]["songs"].items.map { try $0["original"].integer } == [820])
            let row = try JSON.read(f.mods.appendingPathComponent("Packs/\(id)/pack.json").path)
            #expect(try row["source"]["id"].integer == i + 17)
            let summary = try DeviceManagement(f.library.list()).packs[0]
            #expect(summary.info.contains("来源　gamebanana/mods/\(i + 17)"))
            #expect(try row["preview"].text == "preview.png")
            let path = try "files/\(row["input"].text)/data/preview.png"
            #expect(try Data(contentsOf: f.mods.appendingPathComponent(path)) == png)
        }
        #expect(try f.library.list()["packs"].items.count == 1)
    }

    @Test func omittedBelongsToNearestPack() throws {
        // P06、R08。外包和内包都生效，略过项及插件提醒只归实际所在包。
        let f = try DeviceFixture()
        let outer = try f.folder("outside"), inner = try f.folder("inside")
        try f.addFiles(["light_param/a.txt"], to: outer)
        try f.addFiles(["light_param/B.txt"], to: inner)
        try Data().writeFile(inner.appendingPathComponent("demo.dll"))
        try Data([1, 2]).writeFile(inner.appendingPathComponent("photo_print/test.bin"))
        try FileManager.default.moveItem(at: inner, to: outer.appendingPathComponent("Full"))
        let zip = root.appendingPathComponent("both.zip")
        try AndroidArchiveFixture(outer).zip.writeFile(zip)
        for input in [outer, zip] {
            let packs = try receive(f, input)["packs"].items
            try #require(packs.count == 2)
            #expect(try packs.map { try $0["folder"].text } == [".", "Full"])
            #expect(try packs[0]["omitted"].strings.isEmpty)
            #expect(try !packs[0]["notes"].strings.contains { $0.contains("demo.dll") })
            #expect(try packs[1]["omitted"].strings.sorted() == ["demo.dll", "photo_print/test.bin"])
            #expect(try packs[1]["notes"].strings.filter { $0.contains("demo.dll") }.count == 1)
            #expect(try packs.map { try $0["resources"].items.count } == [1, 1])
        }
    }

    @Test func configCase() throws {
        // R04。目录和内层 ZIP 都能发现大小写不同的配置，留库时仍保留原名字节。
        let f = try DeviceFixture()
        let pack = try f.pack("case", charts: [1], first: 820)
        let config = pack.appendingPathComponent("config.toml")
        try FileManager.default.moveItem(at: config, to: pack.appendingPathComponent("CONFIG.TOML"))
        let first = try receive(f, pack)
        let row = try #require(first["packs"].items.first)
        #expect(try row["id"].text == identityPrefix("case"))
        let saved = try f.mods.appendingPathComponent("files/\(row["input"].text)/data/CONFIG.TOML")
        #expect(exists(saved))
        let outer = root.appendingPathComponent("nested")
        try FileManager.default.createDirectory(at: outer, withIntermediateDirectories: true)
        try FileManager.default.moveItem(at: pack, to: outer.appendingPathComponent("Demo"))
        let zip = root.appendingPathComponent("mixed-case.zip")
        try AndroidArchiveFixture(outer).zip.write(to: zip)
        let second = try receive(f, zip)["packs"].items
        #expect(try second[0]["result"].text == "updated")
        #expect(try second[0]["folder"].text == "Demo")
        try f.library.apply(mounted: [])
        let roster = try appliedFolder(f.mods).appendingPathComponent("tables/roster.tsv")
        #expect(try String(contentsOf: roster, encoding: .utf8).contains("-820/pv-820"))
    }

    @Test func rejectsBadHeaders() throws {
        let normal = try zip([Data("x".utf8)])
        let raw = try Data(contentsOf: normal)
        let encrypted = try Data(contentsOf: zip([Data("x".utf8)], flags: 1))
        let firstVolume = Data([80, 75, 7, 8]) + raw.dropLast(18)
        var split = raw
        split[split.count - 18] = 1
        let locator = Data.words([0x07064b50, 0, 0, 0, 2])
        let zip64 = raw.dropLast(22) + locator + raw.suffix(22)
        let rar4 = Data([82,97,114,33,26,7,0,0,0,0x73])
        let rar5 = Data([82,97,114,33,26,7,1,0,0,0,0,0,3])
        let cases: [(Data, String)] = [
            (raw.dropLast(18), "损坏"), (encrypted, "加密"),
            (firstVolume, "分卷"), (split, "分卷"), (zip64, "分卷"),
            (rar4 + Data([1]), "分卷"), (rar5 + Data([1, 0, 1]), "分卷"),
            (rar4 + Data([128]), "加密"), (rar5 + Data([4]), "加密"),
        ]
        let f = try DeviceFixture()
        for (i, item) in cases.enumerated() {
            let (bytes, reason) = item
            let file = root.appendingPathComponent("bad\(i)." + (bytes.first == 82 ? "rar" : "zip"))
            try bytes.write(to: file)
            let error = #expect(throws: ModKitError.self) { try androidArchiveSize(file) }
            #expect(error?.message.contains(reason) == true)
            if reason == "分卷" { #expect(error?.message.contains("解压") == true) }
            if reason == "损坏" { #expect(error?.message.contains("分卷") == false) }
            let result = try receive(f, file)
            #expect(try result["source"].text == file.lastPathComponent)
            #expect(try result["rejected"].text.contains(reason))
            #expect(try result["packs"].items.isEmpty)
        }
        #if !canImport(Darwin)
        // Python zipfile 将自制 config.toml 以 BZIP2 写入。此方法在安卓、Linux 均不可解。
        let bzip = Data(base64Encoded:
            "UEsDBC4AAAAMAAAAIQAx2PDFOQAAAA4AAAALAAAAY29uZmlnLnRvbWxCWmg5MUFZJlNZXU0mrAAABVuAABAAgQACAAoO" +
            "JQIAIAAiA0ACAaAHcCoXey83vF3JFOFCQXU0mrBQSwECLgAuAAAADAAAACEAMdjwxTkAAAAOAAAACwAAAAAAAAAAAAAA" +
            "gAEAAAAAY29uZmlnLnRvbWxQSwUGAAAAAAEAAQA5AAAAYgAAAAAA")!
        try bzip.write(to: normal)
        let result = try receive(f, normal)
        #expect(try result["source"].text == normal.lastPathComponent)
        #expect(try result["rejected"].text.contains("压缩方式不支持"))
        #expect(try result["packs"].items.isEmpty)
        #endif
        #expect(try f.library.list()["packs"].items.isEmpty)
    }

    @Test func outsideSentinel() throws {
        // P02-ESCAPE。链接、相对越界和绝对路径都在解包前拒绝。
        let outside = root.appendingPathComponent("outside"), out = root.appendingPathComponent("out")
        let original = Data("仍是原件".utf8)
        try original.writeFile(outside)
        for name in ["link", "../outside", outside.path] {
            let file = try zip([Data(name.utf8)], contents: Data("../outside".utf8))
            if name == "link" {
                var data = try Data(contentsOf: file)
                let central = try #require(data.range(of: Data.words([0x02014b50]))?.lowerBound)
                data.put(central + 38, [0o120777 << 16])
                try data.write(to: file)
            }
            let error = #expect(throws: ModKitError.self) { try androidArchiveSize(file) }
            #expect(error?.message.contains(name) == true)
            #expect(throws: ModKitError.self) { try androidExtractArchive(file, to: out) }
            #expect(!exists(out))
            #expect(try Data(contentsOf: outside) == original)
        }
    }
}
