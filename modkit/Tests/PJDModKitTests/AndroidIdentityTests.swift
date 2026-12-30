import Foundation
import Testing
@testable import PJDModKit

struct AndroidIdentityTests {
    // 固定期望逐字取自 identity.md。Swift 字符串相等会折叠等价 Unicode，这里直接对字节。
    @Test func rawNames() {
        let cases = [
            ("中文", "中文", "mods-pack-72726d88"),
            ("かな", "かな", "mods-pack-384231ea"),
            ("ＡＢＣ", "ａｂｃ", "mods-pack-7410406b"),
            ("É", "é", "mods-pack-a755f65d"),
            ("ß", "ß", "mods-pack-cd3a7e92"),
            ("İ", "i\u{0307}", "mods-i-a65018cf"),
            ("ΟΣ", "ος", "mods-pack-f286d82b"),
            ("DEMO_01/中文İΣ", "demo_01/中文i\u{0307}ς", "mods-demo-01-i-1f71f55b"),
            ("曲名\0作者", "曲名\0作者", "mods-pack-c61e00bb"),
        ]
        for (name, lower, identity) in cases {
            #expect(identityLowercase(name).utf8.elementsEqual(lower.utf8))
            #expect(identityPrefix(name) == identity)
        }
    }

    @Test func unnamedFolders() {
        for (name, expected) in [
            ("ガイドパック", "mods-pack-3c431d65"), ("Pokémon", "mods-pok-mon-749896ed"),
            ("한국", "mods-pack-5c28040a"), ("はなび", "mods-pack-84febc0d"), ("歌包", "mods-pack-5afe0fff"),
        ] {
            for form in [name.precomposedStringWithCanonicalMapping, name.decomposedStringWithCanonicalMapping] {
                let folder = URL(fileURLWithPath: "/" + form, isDirectory: true)
                #expect(packagePrefix(folder, config: [:]) == expected)
            }
        }
    }

    @Test func configBoundaries() throws {
        let folder = URL(fileURLWithPath: "/暂存", isDirectory: true)
        let cases: [(JSON, String)] = [
            (["id": .string("song")], "mods-song-63f75c89"),
            (["name": .string("song")], "mods-song-d2df46bb"),
            (["name": .string("Song")], "mods-song-5176eb41"),
            (["id": .string(String(repeating: "a", count: 31) + "!bb")], "mods-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa--258a2551"),
            (["name": .string("Pokémon"), "author": .string("Dev")], "mods-pok-mon-dev-ea564b56"),
            (["name": .string("Poke\u{0301}mon"), "author": .string("Dev")], "mods-poke-mon-dev-40bc2641"),
        ]
        for (config, expected) in cases {
            #expect(packagePrefix(folder, config: config) == expected)
        }
        // 自制 ZIP，根 config.toml 只写 include=["."]，另有 rom/light_param/a.txt。
        let fixture = try DeviceFixture()
        let archive = fixture.root.appendingPathComponent("Demo_123_site8.zip")
        let zip = """
        UEsDBBQAAAAAAAAAIQCqldsLDgAAAA4AAAALAAAAY29uZmlnLnRvbWxpbmNsdWRlPVsiLiJdClBLAwQUAAAAAAAA
        ACEAw3YL8QYAAAAGAAAAFQAAAHJvbS9saWdodF9wYXJhbS9hLnR4dHNhbXBsZVBLAQIUABQAAAAAAAAAIQCqldsL
        DgAAAA4AAAALAAAAAAAAAAAAAACAAQAAAABjb25maWcudG9tbFBLAQIUABQAAAAAAAAAIQDDdgvxBgAAAAYAAAAV
        AAAAAAAAAAAAAACAATcAAAByb20vbGlnaHRfcGFyYW0vYS50eHRQSwUGAAAAAAIAAgB8AAAAcAAAAAAA
        """
        try #require(Data(base64Encoded: zip, options: .ignoreUnknownCharacters)).write(to: archive)
        let pack = try receive(fixture, archive)
        #expect(try pack["id"].text == "mods-demo-123-site8-9cf0cf3c")
    }

    // 两组完整输入从 DML 原文走到成绩键，另将 Eden 改为 Other，只改作者。
    private let ordinary = ("mods-demo-alice-8ce45ac7", "mods-demo-alice-8ce45ac7-1369",
                            "mods-demo-alice-8ce45ac7-1369/pv-1369", 1369,
                            "e9f272ab37845220ee974babaa9e85006b429b8e1af51acafc7136782e2fa818", 0)
    private let eden = ("mods-eden-eden-project-team-6eca0274", "edenclubmixpack-1369",
                        "edenclubmixpack-1369/pv-1369", 1369,
                        "3dc6378925e12081874198e423285527c99be0adc98a35c3dd7b65a572d12ced", 2)
    private let other = ("mods-eden-other-6584c25f", "mods-eden-other-6584c25f-1369",
                         "mods-eden-other-6584c25f-1369/pv-1369", 1369,
                         "3dc6378925e12081874198e423285527c99be0adc98a35c3dd7b65a572d12ced", 2)

    @Test func endToEnd() throws {
        for (name, author, expected) in [("Demo", "Alice", ordinary), ("Eden", "Eden Project Team", eden),
                                         ("Eden", "Other", other)] {
            let (packID, id, key, slot, revision, mask) = expected
            let f = try DeviceFixture()
            let folder = try source(f, name: name, author: author, originals: [1369], pair: name == "Eden")
            let config = try toml(Data(contentsOf: folder.appendingPathComponent("config.toml")))
            #expect(packagePrefix(folder, config: config) == packID)
            let track = try #require(discoverSongs(folder, device: true).first)
            #expect(track.pid == id)
            let pack = try receive(f, folder)
            #expect(try pack["id"].text == packID)
            let row = try #require(pack["songs"].items.first)
            #expect(try row["id"].text == id)
            #expect(try row["original"].integer == 1369)
            #expect(try row["revision"].text == revision)
            let expectedRow = "\(slot)\t\(key)\t\(revision)\t\(mask)\n"
            let actual = try roster(f.library)
            #expect(actual == expectedRow)
            if id == eden.1 {
                // R08。内容锁在应用时核对，自制谱仍获固定身份，提示归到原包。
                let packs = try f.library.list()["packs"].items
                let applied = try #require(packs.first { try $0["id"].text == packID })
                #expect(try applied["notes"].strings.contains { $0.contains(id) && $0.contains("lock") })
            }
        }
    }

    @Test func exactAuthorAndOriginal() throws {
        let f = try DeviceFixture()
        for author in ["Eden Project Team", "Eden Project Team ", "eden project team"] {
            let folder = try source(f, name: "改了名", author: author, originals: [1369, 701])
            let songs = try discoverSongs(folder, device: true)
            try #require(songs.count == 2)
            let prefix = packagePrefix(folder, config: songs[0].config)
            #expect(songs[0].pid == "\(prefix)-701")
            #expect(songs[1].pid == (author == "Eden Project Team" ? "edenclubmixpack-1369" : "\(prefix)-1369"))
        }
    }

    @Test func mixedNumbers() throws {
        let f = try DeviceFixture()
        let folder = try source(f, name: "Demo", author: "Alice", originals: [2147483647, 701, 1])
        let db = folder.appendingPathComponent("rom/mod_pv_db.txt")
        let bad = "pv_000.song_name=甲\npv_-1.song_name=甲\npv_2147483648.song_name=甲\n"
        try (Data(bad.utf8) + Data(contentsOf: db)).write(to: db)
        let pack = try receive(f, folder)
        let songs = try pack["songs"].items
        #expect(songs.count == 6)
        for pv in [0, -1, 2147483648] {
            let row = try #require(songs.first { try $0["original"].integer == pv })
            #expect(try row["status"].text == "rejected")
            #expect(try row["reason"].text == "曲号 \(pv) 用不了")
        }
        // 同谱三首都收。自制底只有 1、2 号官方曲。按运行号数值排序，成绩键不补零。
        let table = try roster(f.library)
        let expected = [(701, 701), (24574, 2147483647), (24575, 1)].map { slot, pv in
            "\(slot)\tmods-demo-alice-8ce45ac7-\(pv)/pv-\(pv)\t\(ordinary.4)\t0\n"
        }.joined()
        #expect(table == expected)
        // U11。按发布的路径表读游戏实际使用的合表，保留官方号和新增号的歌名检查。
        let file = try appliedFile(f.mods, databasePath)
        let merged = try parsePV(Data(contentsOf: file), "pv_db").songs
        #expect(merged[1]?["song_name"] == "乙")
        #expect(merged[24575]?["song_name"] == "甲")
    }

    @Test func ledgerAlone() throws {
        let f = try DeviceFixture()
        let a = try source(f, name: "Demo", author: "Alice", originals: [1369])
        let b = try source(f, name: "Eden", author: "Other", originals: [1])
        for folder in [a, b] { _ = try receive(f, folder) }
        let expected = "1369\tmods-demo-alice-8ce45ac7-1369/pv-1369\t\(ordinary.4)\t0\n"
            + "24575\tmods-eden-other-6584c25f-1/pv-1\t\(ordinary.4)\t0\n"
        #expect(try roster(f.library) == expected)
        // 只在本用例的临时库操作，原输入和自制底都在库外。
        let fm = FileManager.default
        let files = try fm.contentsOfDirectory(at: f.mods, includingPropertiesForKeys: nil)
        try #require(files.contains { $0.lastPathComponent == "ledger.json" })
        for file in files where file.lastPathComponent != "ledger.json" { try fm.removeItem(at: file) }
        #expect(try fm.contentsOfDirectory(atPath: f.mods.path) == ["ledger.json"])
        for folder in [b, a] { _ = try receive(f, folder) }
        #expect(try roster(f.library) == expected)
    }

    @Test func assignmentRoutes() throws {
        // T13、T14 第一包的 2、10 先占两席，第二包的 1 延后，坏号不挤掉任何一首。
        let f = try DeviceFixture(), base = try smallLibrary(f).base
        let rows: [(String, Int)] = [("z", 10), ("a", 1), ("z", 0), ("z", 2)]
        let songs: [JSON] = rows.map { pack, pv in
            ["id": .string("\(pack)-\(pv)"), "pack": .string(pack), "original": .int(pv)]
        }
        let allocation = try base.allocate(ledger: [], songs: songs)
        #expect(try allocation["songs"].items.map { try $0["id"].text } == ["z-10", "z-2"])
        #expect(try allocation["deferred"].strings == ["a-1"])
        #expect(try allocation["invalid"]["z-0"].text == "曲号 0 用不了")
        let pending: [(String, JSON)] = rows.map { pack, pv in
            ("\(pack)-\(pv)", ["label": .string(pack), "pack": .string(pack), "pv": .int(pv), "song": [:]])
        }
        let plan = try songPlan(pending, previous: [], preset: "jp", occupied: [1, 2, 83, 701],
                                artSpace: 2, songMax: 24575)
        #expect(try plan.plan["songs"].items.map { try $0["id"].text } == ["z-10", "z-2"])
        #expect(try plan.plan["deferred"].strings == ["a-1"])
        #expect(plan.notices.contains { $0.contains("曲号 0 用不了") })
    }

    @Test func reassignedScore() throws {
        let f = try DeviceFixture(), library = f.library
        let a = try source(f, name: "Demo", author: "Alice", originals: [1])
        let b = try source(f, name: "Eden", author: "Other", originals: [24575])
        let key = "mods-demo-alice-8ce45ac7-1/pv-1\t\(ordinary.4)\t0\n"
        _ = try receive(f, a)
        #expect(try roster(library) == "24575\t" + key)
        try library.setEnabled(ordinary.0, enabled: false)
        _ = try receive(f, b)
        let direct = "24575\t\(other.0)-24575/pv-24575\t\(ordinary.4)\t0\n"
        #expect(try roster(library) == direct)
        // 原号 24575 优先，甲再次启用时另发 24574，成绩键、修订与掩码不变。
        try library.setEnabled(ordinary.0, enabled: true)
        let ledger = f.mods.appendingPathComponent("ledger.json")
        let before = try Data(contentsOf: ledger)
        let preview = try library.list()["packs"].items.flatMap { try $0["songs"].items }
        let returned = try #require(preview.first { try $0["id"].text == "\(ordinary.0)-1" })
        #expect(try returned["slot"].integer == 24574)
        #expect(try Data(contentsOf: ledger) == before)
        #expect(try roster(library) == "24574\t" + key + direct)
    }

    @Test func overflowWaits() throws {
        let f = try DeviceFixture(), library = try smallLibrary(f)
        // U01、T13。甲先入库，包内曲号按数值排，输入顺序及字典序都与期望相反。
        let a = try source(f, name: "Demo", author: "Alice", originals: [10, 2])
        let b = try source(f, name: "Eden", author: "Other", originals: [701])
        for folder in [a, b] { _ = try receive(f, folder, in: library) }
        let blocked = "mods-eden-other-6584c25f-701"
        let list = try library.list()
        #expect(try list["shortage"].integer == 1)
        #expect(try list["deferred"].strings == [blocked])
        let rows = try list["packs"].items.flatMap { try $0["songs"].items }
        try #require(rows.count == 3)
        let pending = try #require(rows.first { try $0["id"].text == blocked })
        #expect(try pending["status"].text == "deferred")
        #expect(try pending["reason"].text == "封面图集满了，停用别的包就能放进来")
        let overview = try library.list(available: 321)
        #expect(try overview["warning"].text.hasPrefix("封面图集满了"))
        #expect(try overview["remaining"]["songs"].integer == 0)
        let first = try roster(library)
        #expect(first == "10\tmods-demo-alice-8ce45ac7-10/pv-10\t\(ordinary.4)\t0\n"
                + "24575\tmods-demo-alice-8ce45ac7-2/pv-2\t\(ordinary.4)\t0\n")
        try library.setEnabled("mods-demo-alice-8ce45ac7", enabled: false)
        let after = try library.list()
        #expect(try after["shortage"].integer == 0)
        #expect(try after["deferred"].strings.isEmpty)
        let second = try roster(library)
        #expect(second == "24574\t\(blocked)/pv-701\t\(ordinary.4)\t0\n")
    }

    @Test func batchFinalSlots() throws {
        // U01。空库中 01 先到，02 即使包名排在前面也不能挤掉 01。
        let empty = try DeviceFixture(), fresh = try smallLibrary(empty)
        let a = try source(empty, name: "Eden", author: "Other", originals: [701])
        let b = try source(empty, name: "Demo", author: "Alice", originals: [2, 10])
        try checkBatch(empty, fresh, [a, b], [
            ("mods-eden-other-6584c25f", 701, 24575),
            ("mods-demo-alice-8ce45ac7", 2, 24574),
            ("mods-demo-alice-8ce45ac7", 10, nil),
        ])

        // U02、T14、T16。先装过的 Demo 在 02 更新，保持早于 01 的次序。
        let f = try DeviceFixture(), library = try smallLibrary(f)
        try installDemoResource(f, library)
        let first = try source(f, name: "Eden", author: "Other", originals: [701])
        let second = try source(f, name: "Demo", author: "Alice", originals: [2, 10])
        try checkBatch(f, library, [first, second], [
            ("mods-eden-other-6584c25f", 701, nil),
            ("mods-demo-alice-8ce45ac7", 2, 24574),
            ("mods-demo-alice-8ce45ac7", 10, 10),
        ], results: ["imported", "updated"])
    }

    @Test func batchRetainsNotice() throws {
        // 两个包五首歌，覆盖的歌不给号。排序与开关只改变 1000 的胜者。
        let f = try DeviceFixture(), library = try smallLibrary(f, artSpace: 5)
        let a = try source(f, name: "Demo", author: "Alice", originals: [83, 1000, 15061, 24576])
        let b = try source(f, name: "Eden", author: "Other", originals: [1000])
        for folder in [a, b] { _ = try receive(f, folder, in: library) }
        let first = ordinary.0, second = other.0
        func check(_ winner: String) throws {
            let rows = try library.list()["packs"].items.flatMap { try $0["songs"].items }
            let active = try rows.compactMap { row -> (String, Int)? in
                guard case .int(let slot) = try row["slot"] else { return nil }
                return try (row["id"].text, slot)
            }
            #expect(Dictionary(uniqueKeysWithValues: active) == [
                "\(first)-83": 24575, "\(winner)-1000": 1000, "\(first)-15061": 15061, "\(first)-24576": 24574,
            ])
        }
        try check(first)
        try library.setOrder([second, first])
        try check(second)
        try library.setEnabled(second, enabled: false)
        try check(first)
        try library.setEnabled(second, enabled: true)
        try check(second)
        let records = try AndroidLedger.load(f.mods).songs
        #expect(try Set(records.map { try $0["original"].integer }) == [83, 24576])
    }

    private func checkBatch(_ f: DeviceFixture, _ library: DeviceLibrary, _ folders: [URL],
                            _ expected: [(pack: String, pv: Int, slot: Int?)],
                            results: [String] = ["imported", "imported"]) throws {
        let folder = f.root.appendingPathComponent("batch"), fm = FileManager.default
        try fm.createDirectory(at: folder, withIntermediateDirectories: false)
        for (index, pack) in folders.enumerated() {
            try fm.moveItem(at: pack, to: folder.appendingPathComponent("0\(index + 1)"))
        }
        let report = try library.importSource(folder, available: .max, media: f.media, imported: "fixture")
        let packs = try report["packs"].items
        #expect(try packs.map { try $0["result"].text } == results)
        let rows = try packs.flatMap { try $0["songs"].items }
        let slots = try rows.filter { try $0["status"].text == "ok" }.map { try $0["slot"].integer }
        #expect(slots.sorted() == expected.compactMap(\.slot).sorted())
        let list = try library.list()
        let active = try list["packs"].items.filter { try $0["enabled"].boolean }
        let listed = try active.flatMap { try $0["songs"].items }
        let deferred = expected.filter { $0.slot == nil }.map { "\($0.pack)-\($0.pv)" }
        #expect(try list["deferred"].strings == deferred)
        #expect(try list["shortage"].integer == deferred.count)
        #expect(rows.count == expected.count)
        #expect(listed.count == expected.count)
        // 701 在首包到达时已另发。末包更新后即使延后，仍保留该登记。
        var issued = [JSON]()
        for (pack, pv, slot) in expected {
            let id = "\(pack)-\(pv)"
            let reply = try #require(rows.first { try $0["id"].text == id })
            let item = try #require(listed.first { try $0["id"].text == id })
            for row in [reply, item] {
                let status = try row["status"].text, actual = try row["slot"]
                #expect(status == (slot == nil ? "deferred" : "ok"), "\(id)")
                #expect(try actual.matches(slot.map(JSON.int) ?? .null), "\(id) 得到 \(actual.pythonString)")
                if slot == nil { #expect(try row.get("reason")?.text == "封面图集满了，停用别的包就能放进来") }
            }
            if pv == 701 || pv == 2 {
                let registered = pv == 701 ? 24575 : 24574
                issued.append(["id": .string(id), "pack": .string(pack), "original": .int(pv), "slot": .int(registered)])
            }
        }
        let ledger = try JSON.read(f.mods.appendingPathComponent("ledger.json").path)["songs"]
        #expect(try ledger.matches(.array(issued)))
    }

    @Test func deferredScene() throws {
        // R08、T14。自制底提供一个可用舞台，从原歌表和场景字段实际转换，再验证退号。
        let f = try DeviceFixture()
        try f.addSceneFacts()
        let facts = f.library.base.files.appendingPathComponent("scenes.json")
        try JSON.read(facts.path).merging(["stages": .strings(["STG_DEMO"])]).save(facts.path)
        let library = try smallLibrary(f)
        try installDemoResource(f, library)
        let later = try source(f, name: "Song", author: "", originals: [33])
        try sceneChart.write(to: later.appendingPathComponent("rom/script/pv_033_easy.dsc"))
        try Data("pv_033.field.0.stage=STG_DEMO\n".utf8).writeFile(later.appendingPathComponent("rom/mod_pv_field.txt"))
        let prior = try receive(f, later, in: library)
        let id = try prior["songs"].items[0]["id"].text
        #expect(id == "mods-song-5176eb41-33")
        #expect(try roster(library) == "33\t\(id)/pv-33\t\(sceneRevision)\t0\n")
        try #require(library.list()["pv"][id]["shown"].text == "3d")
        // U11。改查真实挂载的舞台字段表，退号后同一路径也须从本次应用结果消失。
        let path = "rom_switch_dlc/dlc_patch/rom/dlc_patch_pv_field.txt"
        let field = try String(contentsOf: appliedFile(f.mods, path), encoding: .utf8)
        #expect(field.contains("pv_033.field.0.stage=STG_DEMO"))
        // U01、U02。先到的资源包更新后排在 Song 之前，原有 3D 歌让出封面名额。
        let first = try source(f, name: "Demo", author: "Alice", originals: [10, 2])
        let report = try library.importSource(first, available: .max, media: f.media, imported: "fixture")
        #expect(try report["packs"].items.first?["result"].text == "updated")
        #expect(try library.list()["deferred"].strings == [id])
        let table = try roster(library)
        #expect(table.split(separator: "\n").count == 2)
        #expect(!table.contains(id))
        let map = try String(contentsOf: appliedFolder(f.mods).appendingPathComponent("files.map"), encoding: .utf8)
        #expect(!map.split(separator: "\n").contains { $0.hasPrefix("/" + path + "\t") })
        #expect(try library.list()["pv"].get(id) == nil)
    }

    private func installDemoResource(_ f: DeviceFixture, _ library: DeviceLibrary) throws {
        let folder = try f.folder("Demo")
        try Data("name='Demo'\nauthor='Alice'\ninclude=['.']\n".utf8).write(to: folder.appendingPathComponent("config.toml"))
        try f.addFiles(["light_param/a.txt"], to: folder)
        let prior = try receive(f, folder, in: library)
        try #require(prior["id"].text == ordinary.0)
        try #require(prior["songs"].items.isEmpty)
        try #require(prior["resources"].items.count == 1)
    }

    private func smallLibrary(_ f: DeviceFixture, artSpace: Int = 2) throws -> DeviceLibrary {
        // 仅缩小自制底的封面空间，复用测试用的原表、字体和精灵，版本配置保持原样。
        let folder = f.root.appendingPathComponent("two")
        let files = f.library.base.files
        let sources = try inventory(files.path).map { ($0, try Data(contentsOf: files.appendingPathComponent($0))) }
        try DeviceBase.write(folder, sources: sources, occupied: [1, 2, 83, 701],
                             romfs: f.library.base.doc["romfs"].strings, kit: "fixture", images: "fixture", songMax: 24575)
        let file = folder.appendingPathComponent("base.json")
        try JSON.read(file.path).merging(["artSpace": .int(artSpace)]).save(file.path)
        let base = try DeviceBase(folder)
        let catalog = try DeviceCatalog(base, font: f.library.catalog.font, sprites: f.library.catalog.sprites)
        return DeviceLibrary(root: f.mods, base: base, catalog: catalog)
    }

    private func receive(_ f: DeviceFixture, _ folder: URL, in library: DeviceLibrary? = nil) throws -> JSON {
        let report = try (library ?? f.library).importSource(folder, available: .max, media: f.media, imported: "fixture")
        let pack = try #require(report["packs"].items.first, "\(report.pythonString)")
        try #require(pack["result"].text == "imported", "\(pack.pythonString)")
        return pack
    }

    private func roster(_ library: DeviceLibrary) throws -> String {
        try library.apply(mounted: [])
        // U11。歌单归一次完整应用结果，U01 的先后次序与 T13–T16 的逐行期望不变。
        let file = try appliedFolder(library.root).appendingPathComponent("tables/roster.tsv")
        return try String(contentsOf: file, encoding: .utf8)
    }

    private func source(_ f: DeviceFixture, name: String, author: String, originals: [Int], pair: Bool = false) throws -> URL {
        let folder = try f.pack(name, charts: [1])
        let config = "name=\"\(name)\"\nauthor=\"\(author)\"\ninclude=[\".\"]\n"
        try Data(config.utf8).write(to: folder.appendingPathComponent("config.toml"))
        let cover = try Data(contentsOf: folder.appendingPathComponent("rom/2d/spr_sel_pv101.farc"))
        let charts = pair ? [("hard", 0, 120001), ("extreme", 1, 120002)] : [("easy", 0, 120001)]
        var db = ""
        for original in originals {
            let code = String(format: "%03d", original), pv = "pv_" + code
            try cover.writeFile(folder.appendingPathComponent("rom/2d/spr_sel_pv\(code).farc"))
            let audio = "rom/sound/song/\(pv).ogg"
            try sine.writeFile(folder.appendingPathComponent(audio))
            // S03。独立生成的大包同样提供五个必需键。
            db += "\(pv).song_name_reading=A\n\(pv).bpm=120\n\(pv).date=1\n"
            db += "\(pv).song_name=甲\n\(pv).song_file_name=\(audio)\n\(pv).movie_file_name=rom/movie/\(pv).usm\n"
            for (level, edition, variant) in charts {
                let chart = Data.words([0x14050921,1,0,25,67,1,68,1,58,1200,6,1,variant,86000,0,220000,500,0,1,100000,32,0])
                let path = "rom/script/\(pv)_\(level).dsc"
                try chart.writeFile(folder.appendingPathComponent(path))
                let prefix = "\(pv).difficulty.\(level)."
                db += prefix + "length=1\n"
                for field in ["edition=\(edition)", "level=PV_LV_01_0", "script_file_name=\(path)",
                              "script_format=0x14050921", "version=1"] {
                    db += prefix + "0.\(field)\n"
                }
            }
        }
        try Data(db.utf8).write(to: folder.appendingPathComponent("rom/mod_pv_db.txt"))
        return folder
    }
}
