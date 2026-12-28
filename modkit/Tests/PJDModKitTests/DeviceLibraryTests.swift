import Foundation
import Testing
@testable import PJDModKit

@Suite(.serialized)
struct DeviceLibraryTests {
    private let f: DeviceFixture
    private let fm = FileManager.default
    private let imported = "2026-12-20T00:00:00Z"

    init() throws {
        f = try DeviceFixture()
    }

    @Test func partialImport() throws {
        let pack = try importPack("partial", charts: [1, 2, 3], badAudio: 102)
        let songs = try pack["songs"].items
        try #require(songs.count == 3)
        #expect(try songs.map { try $0["status"].text } == ["ok", "rejected", "ok"])
        #expect(try !songs[1]["reason"].text.isEmpty)
        let id = try pack["id"].text
        let stored = try JSON.read(f.mods.appendingPathComponent("Packs/\(id)/pack.json").path)
        for key in ["id", "name", "author", "version"] {
            #expect(try stored[key].matches(pack[key]))
        }
        // T15 运行号只保存在单独登记里。其余歌曲字段须与导入报告全部一致。
        let rows = try stored["songs"].items
        try #require(rows.count == songs.count)
        let ledger = try JSON.read(f.mods.appendingPathComponent("ledger.json").path)["songs"].items
        #expect(ledger.count == 2)
        for (row, report) in zip(rows, songs) {
            #expect(row.get("slot") == nil)
            let registration = try ledger.first { try $0["id"].text == row["id"].text }
            if try row["status"].text == "ok" {
                #expect(try registration?["slot"].integer == report["slot"].integer)
            } else {
                #expect(registration == nil)
            }
            #expect(try row.merging(["slot": report["slot"]]).matches(report))
        }
        let base = try JSON.read(f.root.appendingPathComponent("DeviceBase/base.json").path)
        #expect(try stored["kit"].matches(base["kit"]))
    }

    @Test func keepsDLLPack() throws {
        let folder = try f.pack("addon", charts: [1])
        try Data().write(to: folder.appendingPathComponent("addon.dll"))
        let report = try receive(folder)
        #expect(try report["rejected"].matches(.null))
        let pack = try #require(report["packs"].items.first)
        #expect(try pack["result"].text == "imported")
        // D17。用实际文件名提示，不执行插件。
        #expect(try pack["notes"].strings == ["PC 插件 addon.dll 不会运行，依赖它的效果会缺失"])
    }

    @Test func mixedArchive() throws {
        let archive = f.root.appendingPathComponent("mixed.zip")
        try androidMixedArchive.write(to: archive)

        let packs = try receive(archive)["packs"].items
        #expect(try packs.map { try $0["name"].text } == ["bad", "good"])
        // P07、R08。坏歌包保留原件和原因，不生成可用歌曲。
        #expect(try packs.map { try $0["result"].text } == ["imported", "imported"])
        #expect(try packs[0]["reason"].text == "没有合格的歌曲")
        #expect(try packs[0]["songs"].items.first?["status"].text == "rejected")
        let stored = try f.library.list()["packs"].items
        #expect(try stored.map { try $0["name"].text } == ["bad", "good"])
    }

    @Test func updateReplacesSong() throws {
        let first = try importSong("update", chart: 1)
        // U02、R08。按包查看当前原件，旧版本的实际回收由 K13 负责。
        let prior = try originals("update")
        let chart = "rom/script/pv_101_easy.dsc"
        let before = try digest(prior.appendingPathComponent(chart).path)
        let updated = try importSong("update", chart: 2, result: "updated")
        let folder = try originals("update")
        #expect(try updated["slot"].integer == first["slot"].integer)
        #expect(prior != folder)
        #expect(try digest(folder.appendingPathComponent(chart).path) != before)
        #expect(!exists(f.mods.appendingPathComponent("ready")))
    }

    @Test func duplicateAcrossPacks() throws {
        let first = try importSong("first", chart: 1)
        let songs = try importPack("second", charts: [1, 2])["songs"].items
        try #require(songs.count == 2)
        // S06，同号同谱也保留两个身份。只有先导入的歌和第二个包的独有歌占号。
        #expect(try songs.map { try $0["status"].text } == ["covered", "ok"])
        #expect(try songs[0]["id"].text != first["id"].text)
        #expect(try songs[0]["slot"].matches(.null))
        #expect(try songs[0]["winner"].text == identityPrefix("first"))
        #expect(try songs[1]["slot"].integer != first["slot"].integer)
        #expect(try songs[0]["revision"].text == first["revision"].text)
    }

    @Test func insufficientSpace() throws {
        let folder = try f.pack("space", charts: [1])
        let unit = 1 << 20
        try Data(count: unit).write(to: folder.appendingPathComponent("padding"))
        // P03。按实际文件长度逐项相加，不再乘三。
        let paths = fm.enumerator(at: folder, includingPropertiesForKeys: [.fileSizeKey])!
        let needed = try paths.compactMap { $0 as? URL }.filter { !$0.hasDirectoryPath }
            .reduce(0) { try $0 + $1.resourceValues(forKeys: [.fileSizeKey]).fileSize! }
        let report = try receive(folder, available: unit)
        #expect(try report["rejected"].text == "剩余空间不足，需要 \(needed) 字节，可用 \(unit) 字节")
        try expectEmptyLibrary()
    }

    @Test func cancelBetweenSongs() throws {
        let folder = try f.pack("cancel", charts: [1, 2])
        var stop = false
        do {
            _ = try f.library.importSource(folder, available: .max, media: f.media, imported: imported,
                                           progress: { stage, done, total, _ in
                if stage == "转制" && done == 1 && total == 2 { stop = true }
            }, cancelled: { stop })
            Issue.record("取消后仍完成导入")
        } catch let error as ModKitError {
            #expect(error.message == "已取消")
        }
        try expectEmptyLibrary()
    }

    @Test func deletedSlotsStayReserved() throws {
        let first = try importSong("first", chart: 1)
        try f.library.delete(identityPrefix("first"))
        let second = try importSong("second", chart: 2, first: 102)
        let restored = try importSong("first", chart: 1)
        #expect(try second["slot"].integer != first["slot"].integer)
        #expect(try restored["slot"].integer == first["slot"].integer)
    }

    @Test func applyEnabledSongs() throws {
        let first = try importSong("first", chart: 1)
        let second = try receive(f.pack("second", charts: [2], first: 102))["packs"].items[0]["songs"].items[0]
        // R08。应用时才生成 lock 和成品，使用上游合表器独立核对整层。
        try f.library.apply(mounted: [])
        let cache = try cacheRoot()
        let choices: [JSON] = try [first, second].map { song in
            let id = try song["id"].text
            let folder = cache.appendingPathComponent("ready/songs/" + id)
            let docs = try JSON.object(["pack.json", "songs.json", "files.json"].map {
                ($0, try JSON.read(folder.appendingPathComponent($0).path))
            })
            return try ["id": song["id"], "slot": song["slot"], "lock": .string(fingerprint(docs))]
        }
        let labels = try [first["id"].text: "first", second["id"].text: "second"]
        let reference = f.root.appendingPathComponent("reference")
        let sources = try AndroidPreview(f.library).sources()
        let raw = try [first["id"].text: sources[identityPrefix("first")]!, second["id"].text: sources[identityPrefix("second")]!]
        _ = try f.library.catalog.compose(cache, out: reference, choices: choices, bindings: [:], labels: labels, originals: raw)
        let actual = try appliedFolder(f.mods)
        let paths = try inventory(reference.appendingPathComponent("romfs").path)
        let map = try String(contentsOf: actual.appendingPathComponent("files.map"), encoding: .utf8)
        #expect(map.split(separator: "\n").count == paths.count)
        for path in paths {
            let expected = reference.appendingPathComponent("romfs/" + path)
            #expect(try digest(appliedFile(f.mods, path).path) == digest(expected.path))
        }
        for table in ["tables/roster.tsv", "tables/font.tsv"] {
            #expect(try digest(actual.appendingPathComponent(table).path) == digest(reference.appendingPathComponent(table).path))
        }
        for name in ["first", "second"] { try f.library.setEnabled(identityPrefix(name), enabled: false) }
        try f.library.apply(mounted: [actual.lastPathComponent])
        // U11。空方案另发完整结果，三表均空，原来挂载的文件仍在。
        let empty = try appliedFolder(f.mods)
        #expect(empty != actual && exists(actual) && !exists(empty.appendingPathComponent("files.map")))
        for name in ["roster", "names", "font"] {
            #expect(try Data(contentsOf: empty.appendingPathComponent("tables/" + name + ".tsv")).isEmpty)
        }
    }

    @Test func failedComposeKeepsLayer() throws {
        _ = try importSong("broken", chart: 1)
        try f.library.apply(mounted: [])
        let current = f.mods.appendingPathComponent("current"), layers = f.mods.appendingPathComponent("applied")
        let before = try Data(contentsOf: current), files = try payloadFiles(layers.path)
        _ = try importSong("other", chart: 2, first: 102)
        let audio = try originals("broken").appendingPathComponent("rom/sound/song/pv_101.ogg")
        try fm.removeItem(at: audio)
        #expect(throws: ModKitError.self) { try f.library.apply(mounted: ["1"]) }
        #expect(try Data(contentsOf: current) == before)
        #expect(try payloadFiles(layers.path).matches(files))
    }

    @Test func keepsMountedAndLatestLayers() throws {
        _ = try importSong("first", chart: 1)
        try f.library.apply(mounted: [])
        let mounted = try appliedFolder(f.mods).lastPathComponent
        _ = try importSong("second", chart: 2, first: 102)
        try f.library.apply(mounted: [mounted])
        try f.library.setEnabled(identityPrefix("first"), enabled: false)
        try f.library.apply(mounted: [mounted])
        let layers = try fm.contentsOfDirectory(atPath: f.mods.appendingPathComponent("applied").path)
        #expect(layers.sorted() == ["1", "3"])
    }

    @Test func startupKeepsMountedAndCurrentLayers() throws {
        let layers = try makeLayers()
        try JSON.object([("result", .string("applied/3/result.json"))]).save(f.mods.appendingPathComponent("current").path)
        try DeviceLibrary.removeUnusedLayers(mods: f.mods, mounted: ["1"])
        #expect(try fm.contentsOfDirectory(atPath: layers.path).sorted() == ["1", "3"])
    }

    @Test func startupSkipsCleanupAfterBootError() throws {
        let layers = try makeLayers()
        try Data("bad".utf8).write(to: f.mods.appendingPathComponent("current"))
        try Data("error".utf8).write(to: f.mods.appendingPathComponent("boot-error.txt"))
        try DeviceLibrary.removeUnusedLayers(mods: f.mods, mounted: ["1"])
        #expect(try fm.contentsOfDirectory(atPath: layers.path).sorted() == ["1", "2", "3"])
    }

    @Test func startupClearsUnusedLayers() throws {
        let layers = try makeLayers()
        try DeviceLibrary.removeUnusedLayers(mods: f.mods, mounted: [])
        #expect(try fm.contentsOfDirectory(atPath: layers.path).isEmpty)
    }

    @Test func startupWithoutLayers() throws {
        try DeviceLibrary.removeUnusedLayers(mods: f.mods, mounted: [])
    }

    @Test func songPackIsUnchanged() throws {
        let folder = try f.pack("music", charts: [1, 2])
        let (pack, progress) = try progressReport(folder)
        let doc = try JSON.read(f.mods.appendingPathComponent("Packs/\(pack["id"].text)/pack.json").path)
        // R08、U01。导入清单记录原件和进度，试合并挪到应用时。
        // K12，inputs 记本批各份的有序摘要和收下的序号。
        let keys = ["author", "base", "bytes", "costumes", "folder", "format", "id", "imported", "input", "inputs", "items", "kit",
                    "name", "notes", "omitted", "resources", "scene", "skipped", "songs", "source", "version"]
        #expect(try doc.pairs.map(\.0).sorted() == (keys + ["sha256"]).sorted())
        #expect(try pack.pairs.map(\.0).sorted() == (keys + ["enabled", "result"]).sorted())
        let inputs: JSON = ["hashes": .array([try doc["input"]]), "accepted": .int(1)]
        #expect(try doc["inputs"].matches(inputs))
        #expect(try pack["inputs"].matches(inputs))
        #expect(progress.filter { $0.hasPrefix("转制") } == ["转制 0/2", "转制 1/2"])
        #expect(!progress.contains { $0.hasPrefix("试合并") })
        #expect(progress.last == "入库 1/1")
        #expect(!exists(f.mods.appendingPathComponent("costumes.json")))
        #expect(try f.library.order() == [identityPrefix("music")])
    }

    @Test func importsCostumePack() throws {
        let folder = try f.folder("suit")
        try f.addCostumes([(31, 12)], to: folder)
        let (pack, progress) = try progressReport(folder)
        let id = try pack["id"].text
        let doc = try JSON.read(f.mods.appendingPathComponent("Packs/\(id)/pack.json").path)
        for row in [pack, doc] {
            #expect(try row["name"].text == "suit")
            #expect(try row["songs"].items.isEmpty)
            let costume = try #require(row["costumes"].items.first)
            // R08。清单只留原号，应用后检查确定的运行号和成品摘要。
            #expect(try costume["sourceCos"].integer == 12)
            #expect(costume.get("id") == nil && costume.get("cos") == nil)
        }
        try f.library.apply(mounted: [])
        let cache = try cacheRoot()
        let converted = try JSON.read(cache.appendingPathComponent("Packs/\(id)/pack.json").path)
        let costume = try #require(converted["costumes"].items.first)
        #expect(try costume["id"].integer == 2)
        #expect(try costume["cos"].integer == 2)
        let hash = try digest(cache.appendingPathComponent("ready/costumes/\(id)/part.json").path)
        #expect(try converted["parts"].matches(["costumes": .string(hash)]))
        #expect(!progress.contains("检查 0/0"))
        #expect(!progress.contains { $0.hasPrefix("转制") || $0.hasPrefix("试合并") })
        #expect(progress.last == "入库 1/1")
    }

    @Test func songsAndCostumes() throws {
        let folder = try f.pack("both", charts: [1], badAudio: 101)
        try f.addCostumes([(31, 12)], to: folder)
        let (pack, progress) = try progressReport(folder)
        #expect(try pack["result"].text == "imported")
        #expect(try pack["songs"].items[0]["status"].text == "rejected")
        #expect(!progress.contains { $0.hasPrefix("试合并") })
    }

    @Test func emptyPacksAreRejected() throws {
        let bad = try f.folder("bad")
        try f.addCostumes([(31, 12)], to: bad, item: 99)
        let suit = try receive(bad)["packs"].items[0]
        #expect(try suit["reason"].text == "没有合格的衣装")
        #expect(try suit["costumes"].items.count == 1)
        let unknown = try f.folder("unknown")
        try f.addFiles(["light_param/unknown.txt"], to: unknown)
        let files = try receive(unknown)["packs"].items[0]
        #expect(try files["reason"].text == "没有可以使用的文件")
        #expect(try files["skipped"].items.count == 1)
        // P07、R08。没有有效项也保留说明，原件不挂载。
        #expect(try listedIDs() == [identityPrefix("bad"), identityPrefix("unknown")])
        try f.library.apply(mounted: [])
        #expect(try JSON.read(f.mods.appendingPathComponent("current").path).get("layer") == nil)
    }

    @Test func cancelDuringCostumes() throws {
        let folder = try f.folder("cancel")
        try f.addCostumes([(31, 12)], to: folder)
        var stop = false
        let error = #expect(throws: ModKitError.self) {
            _ = try f.library.importSource(folder, available: .max, media: f.media, imported: imported,
                                           progress: { stage, _, _, _ in
                // R08。导入只读衣装清单，不再写出衣装文件。
                if stage == "检查" { stop = true }
            }, cancelled: { stop })
        }
        #expect(error?.message == "已取消")
        try expectEmptyLibrary()
    }

    @Test func updateReplacesParts() throws {
        let id = identityPrefix("change")
        // R08、U02。新旧成品不共用目录，换包后应用本版的内容。
        try importCostume("change")
        try f.library.apply(mounted: [])
        let before = try cacheRoot()
        #expect(exists(before.appendingPathComponent("ready/costumes/" + id)))
        // U02。完整替换包含自己的登记表。原来只有资源的输入按 U05 在下一个用例验证。
        let full = try f.folder("change")
        try f.addFiles(["light_param/a.txt"], to: full)
        try Data().writeFile(full.appendingPathComponent("rom/mod_hand_item_data.txt"))
        _ = try receive(full)
        try f.library.apply(mounted: [])
        let newer = try cacheRoot()
        #expect(!exists(newer.appendingPathComponent("ready/costumes/" + id)))
        #expect(exists(newer.appendingPathComponent("ready/resources/" + id)))
        #expect(try f.library.order() == [id])
        try importCostume("change")
        try f.library.apply(mounted: [])
        let restored = try cacheRoot()
        #expect(restored == before)
        #expect(!exists(restored.appendingPathComponent("ready/resources/" + id)))
        #expect(exists(restored.appendingPathComponent("ready/costumes/" + id)))
        #expect(try f.library.order() == [id])
    }

    @Test func updatePreservesPartsWithoutTable() throws {
        // U05。与 updateReplacesParts 的旧输入相同，回到完整包以后也要撤销补丁资源。
        let id = identityPrefix("change")
        try importCostume("change")
        try f.library.apply(mounted: [])
        let before = try cacheRoot()
        try importResource("change")
        try f.library.apply(mounted: [])
        let merged = try cacheRoot()
        #expect(merged != before)
        #expect(exists(merged.appendingPathComponent("ready/costumes/" + id)))
        #expect(exists(merged.appendingPathComponent("ready/resources/" + id)))
        #expect(try f.library.list()["packs"].items[0]["updateRule"].text == "U05")
        try importCostume("change")
        try f.library.apply(mounted: [])
        let restored = try cacheRoot()
        #expect(restored == before)
        #expect(!exists(restored.appendingPathComponent("ready/resources/" + id)))
        #expect(try f.library.order() == [id])
    }

    @Test func storeOrder() throws {
        let (old, doc, work) = try storeFixture()
        try f.library.edit { update in
            try AndroidLedger().save(to: &update)
            try f.library.store(doc, replacing: old, costumes: [:], work: work, update: &update)
            let paths = update.changes.map { source, target in
                let file = source.path.hasPrefix(update.work.path) ? target : source
                return String(file.path.dropFirst(f.mods.path.count + 1))
            }
            #expect(paths == [
                "ledger.json", "costumes.json", "ready/songs/track", "ready/costumes/all", "ready/resources/all",
                "Packs/all", "Packs/all", "ready/songs/track", "ready/costumes/all", "ready/resources/all", // U10，缓存不写方案。
            ])
        }
    }

    @Test func failedStoreRollsBack() throws {
        let (old, doc, work) = try storeFixture()
        try fm.removeItem(at: work.appendingPathComponent("resources"))
        let before = try payloadFiles(f.mods.path)
        #expect(throws: (any Error).self) {
            try f.library.edit { update in
                try AndroidLedger().save(to: &update)
                try f.library.store(doc, replacing: old, costumes: [:], work: work, update: &update)
            }
        }
        #expect(try payloadFiles(f.mods.path).matches(before))
    }

    @Test func interruptedImportStillLists() throws {
        let id = identityPrefix("first")
        let ready = f.mods.appendingPathComponent("files") // R08，库中保留原件。
        let mods = f.mods.appendingPathComponent("mods.json")
        try importResource("first")
        try fm.removeItem(at: ready)
        try fm.removeItem(at: mods)
        #expect(try listedIDs() == [id])
        #expect(throws: (any Error).self) { try f.library.apply(mounted: []) }
        try importResource("first")
        try f.library.apply(mounted: [])
        try fm.removeItem(at: ready)
        try fm.removeItem(at: mods)
        try f.library.delete(id)
        #expect(!exists(ready))
    }

    @Test func missingScenePartStillLists() throws {
        try f.addSceneFacts()
        let folder = try f.pack("scene", charts: [1], fields: ["field.0.stage=STG_A"])
        try sceneChart.write(to: folder.appendingPathComponent("rom/script/pv_101_easy.dsc"))
        let id = try receive(folder)["packs"].items[0]["id"].text
        try f.library.apply(mounted: []) // R08，应用时才转换。
        let ready = try cacheRoot().appendingPathComponent("ready")
        try #require(exists(ready.appendingPathComponent("scenes/\(id)/part.json")))
        try fm.removeItem(at: ready)
        #expect(try listedIDs() == [identityPrefix("scene")])
    }

    @Test func resourceOrder() throws {
        let first = identityPrefix("first"), second = identityPrefix("second")
        try importResource("first")
        try importResource("second")
        // U01、U02，所有新包排在最后，整包替换和开关都保留位置。
        #expect(try f.library.order() == [first, second])
        try importResource("first")
        #expect(try f.library.order() == [first, second])
        for enabled in [false, true] {
            try f.library.setEnabled(first, enabled: enabled)
            #expect(try f.library.order() == [first, second])
            #expect(try listedIDs() == [first, second])
        }
        try f.library.delete(first)
        #expect(try f.library.order() == [second])
    }

    @Test func listsBackgrounds() throws {
        let song: JSON = ["id": .string("new-1"), "original": .int(1), "slot": .int(983), "title": .string("甲"),
                          "status": .string("ok"), "lock": .string("0"), "charts": [:], "bindings": [:],
                          "pv": ["base": .string("cover"), "charts": .strings(["easy：谱面里没有音符"]),
                                 "movie": .strings(["影片放不了：不是 USM 或 MP4"])]]
        let old: JSON = ["id": .string("old-1"), "original": .int(2), "slot": .int(984), "title": .string("乙"),
                         "status": .string("ok"), "lock": .string("0"), "charts": [:], "bindings": [:]]
        for (id, row) in [("new", song), ("old", old)] {
            try place(["id": .string(id), "name": .string(id), "author": .string(""), "version": .string(""),
                       "songs": .array([row]), "input": .string(sha256(Data(id.utf8)))])
        }
        #expect(try f.library.list()["pv"].matches(["new-1": [
            "shown": .string("cover"), "notes": .strings(["easy：谱面里没有音符", "影片放不了：不是 USM 或 MP4"]),
        ]]))
        try f.library.setEnabled("new", enabled: false)
        #expect(try f.library.list()["pv"].matches([:]))
    }

    @Test func setOrderTakesEveryResourcePack() throws {
        let first = identityPrefix("first"), second = identityPrefix("second"), suit = identityPrefix("suit")
        try importResource("first")
        try importResource("second")
        try importCostume("suit")
        let mods = f.mods.appendingPathComponent("mods.json")
        let disabled: JSON = ["disabled": .strings([second])]
        try disabled.save(mods.path)
        // U01，排序必须包括停用的包和非资源包。
        try f.library.setOrder([second, first, suit])
        #expect(try f.library.order() == [second, first, suit])
        #expect(try listedIDs() == [second, first, suit])
        let before = try Data(contentsOf: mods)
        for ids in [[first], [second, first], [second, first, first], [second, first, "absent"]] {
            let error = #expect(throws: ModKitError.self) { try f.library.setOrder(ids) }
            #expect(error?.message == "排序要正好包含全部包")
            #expect(try Data(contentsOf: mods) == before)
        }
        try disabled.merging(["order": .strings([second, "absent", first])]).save(mods.path)
        #expect(try listedIDs() == [second, first, suit])
    }

    @Test func rebuildsOnlyChangedLayers() throws {
        _ = try importSong("music", chart: 1)
        try importCostume("suit")
        try f.library.apply(mounted: [])
        // U11。完整结果一起换，停用无关衣装不改变歌曲内容。回到相同输入仍命中旧转换。
        let first = try appliedFolder(f.mods)
        let database = try digest(appliedFile(f.mods, databasePath).path)
        let cache = try cacheRoot()
        let marker = cache.appendingPathComponent("marker")
        try Data().write(to: marker)
        try f.library.setEnabled(identityPrefix("suit"), enabled: false)
        try f.library.apply(mounted: [])
        #expect(try digest(appliedFile(f.mods, databasePath).path) == database)
        #expect(!exists(first) && exists(marker))
        let disabled = try appliedFolder(f.mods)
        #expect(try Data(contentsOf: disabled.appendingPathComponent("tables/names.tsv")).isEmpty)
        try f.library.setEnabled(identityPrefix("suit"), enabled: true)
        try f.library.apply(mounted: [])
        #expect(try cacheRoot() == cache)
        #expect(exists(marker))
    }

    @Test func failedOverlayRollsBack() throws {
        try applyThree()
        let current = f.mods.appendingPathComponent("current"), layers = f.mods.appendingPathComponent("applied")
        let before = try Data(contentsOf: current), files = try payloadFiles(layers.path)
        _ = try importSong("second", chart: 2, first: 102)
        try importCostume("other")
        try importResource("extra", path: "light_param/B.txt")
        // R08、U13，原件丢失也不能破坏上次成功的结果。
        try fm.removeItem(at: originals("extra").appendingPathComponent("rom/light_param/B.txt"))
        #expect(throws: (any Error).self) { try f.library.apply(mounted: []) }
        #expect(try Data(contentsOf: current) == before)
        #expect(try payloadFiles(layers.path).matches(files))
    }

    @Test func noScenesKeepsLayerNumbers() throws {
        try applyThree()
        // U11。歌、衣装和资源共用一个编号。
        let folder = try appliedFolder(f.mods)
        #expect(folder.lastPathComponent == "1")
        let doc = try JSON.read(folder.appendingPathComponent("result.json").path)
        #expect(try doc["packs"].strings == ["music", "suit", "light"].map(identityPrefix))
        #expect(try doc["map"].text == "files.map")
        #expect(try !Data(contentsOf: folder.appendingPathComponent("tables/roster.tsv")).isEmpty)
        _ = try appliedFile(f.mods, "rom_switch_dlc/dlc_patch/rom/light_param/a.txt")
    }

    @Test func bootErrorRebuildsAll() throws {
        try applyThree()
        let current = f.mods.appendingPathComponent("current")
        let error = f.mods.appendingPathComponent("boot-error.txt")
        try Data("bad".utf8).write(to: current)
        try Data("error".utf8).write(to: error)
        _ = try f.library.list()
        try f.library.apply(mounted: [])
        // U11。不能复用损坏的 current。
        #expect(try JSON.read(current.path)["result"].text == "applied/2/result.json")
        _ = try appliedFile(f.mods, databasePath)
        _ = try appliedFile(f.mods, "rom_switch_dlc/dlc_patch/rom/light_param/a.txt")
        #expect(!exists(error))
    }

    @Test func cleanupKeepsEveryLayer() throws {
        let layers = try makeLayers()
        for name in ["4", "5", "6"] {
            try fm.createDirectory(at: layers.appendingPathComponent(name), withIntermediateDirectories: true)
        }
        let current = f.mods.appendingPathComponent("current")
        // U11。当前只有一个结果，所有挂载中的旧编号也要保留。
        try JSON.object([("result", .string("applied/4/result.json"))]).save(current.path)
        try DeviceLibrary.removeUnusedLayers(mods: f.mods, mounted: ["1", "2", "3", "5", "6"])
        #expect(try fm.contentsOfDirectory(atPath: layers.path).sorted() == ["1", "2", "3", "4", "5", "6"])
        try JSON.object([("result", .string("applied/5/result.json"))]).save(current.path)
        try DeviceLibrary.removeUnusedLayers(mods: f.mods, mounted: ["6"])
        #expect(try fm.contentsOfDirectory(atPath: layers.path).sorted() == ["5", "6"])
        try DeviceLibrary.removeUnusedLayers(mods: f.mods, mounted: [])
        #expect(try fm.contentsOfDirectory(atPath: layers.path) == ["5"])
    }

    // U08、U09、A04。别的歌用着的包也能停用或删除，预览不改正在用的歌表。
    @Test func costumesInUse() throws {
        try importCostume("suit", cos: 1954)
        let song = try receive(songWithCostume())["packs"].items[0]["songs"].items[0]
        let suit = identityPrefix("suit")
        try f.library.apply(mounted: [])
        #expect(try layerCostume(song) == "2")
        for enabled in [false, true] {
            let before = try Data(contentsOf: f.mods.appendingPathComponent("current"))
            try f.library.setEnabled(suit, enabled: enabled)
            let projection = try f.library.list()
            #expect(try projection["pending"].boolean)
            let ref = try projection["packs"].items[1]["songs"].items[0]["recommended"]["performer.0.pv_costume"]
            if enabled { #expect(try ref["package"].text == suit) }
            else {
                #expect(try ref["costume"].integer == 1)
                #expect(ref.get("package") == nil)
            }
            #expect(try Data(contentsOf: f.mods.appendingPathComponent("current")) == before)
            #expect(try layerCostume(song) == (enabled ? "1" : "2"))
            try f.library.apply(mounted: [])
            #expect(try layerCostume(song) == (enabled ? "2" : "1"))
        }
        try f.library.delete(suit)
        #expect(try listedIDs() == [identityPrefix("music")])
        let songPreview = try f.library.list()["packs"].items[0]["songs"].items[0]
        #expect(try songPreview["recommended"]["performer.0.pv_costume"]["costume"].integer == 1)
        #expect(try layerCostume(song) == "2")
        try f.library.apply(mounted: [])
        #expect(try layerCostume(song) == "1")
        let notes = try f.library.list()["packs"].items[0]["notes"].strings
        #expect(notes.contains { $0.contains("默认衣装") })
    }

    @Test func songUsesOwnPackCostume() throws {
        let folder = try songWithCostume()
        try f.addCostumes([(31, 1954)], to: folder)
        let pack = try receive(folder)["packs"].items[0]
        let song = try pack["songs"].items[0]
        let id = try pack["id"].text
        #expect(try song["status"].text == "ok")
        #expect(song.get("bindings") == nil) // R08，导入不写死分配结果。
        try f.library.apply(mounted: [])
        #expect(try appliedBindings()["performer.0.pv_costume"]["package"].text == id)
        #expect(try layerCostume(song) == "2")
        try f.library.setEnabled(id, enabled: false)
        try f.library.setEnabled(id, enabled: true)
    }

    @Test func songUsesAnotherPack() throws {
        let song = try receive(songWithCostume())["packs"].items[0]["songs"].items[0]
        #expect(try song["status"].text == "ok") // A04，衣装缺失不拒歌。
        try f.library.apply(mounted: [])
        #expect(try layerCostume(song) == "1")
        try importCostume("suit", cos: 1954)
        try f.library.apply(mounted: [])
        #expect(try appliedBindings()["performer.0.pv_costume"]["package"].text == identityPrefix("suit"))
        #expect(try layerCostume(song) == "2")
    }

    @Test func ambiguousAndDisabledPacks() throws {
        try importCostume("second", cos: 1954)
        try importCostume("first", cos: 1954)
        let song = try receive(songWithCostume())["packs"].items[0]["songs"].items[0]
        let first = identityPrefix("first"), second = identityPrefix("second")
        // U01、A04。首次收包次序与字典序相反，改序后无需重导。
        try f.library.apply(mounted: [])
        #expect(try appliedBindings()["performer.0.pv_costume"]["package"].text == second)
        try f.library.setOrder([first, second, identityPrefix("music")])
        try f.library.apply(mounted: [])
        #expect(try appliedBindings()["performer.0.pv_costume"]["package"].text == first)
        try f.library.setEnabled(first, enabled: false)
        try f.library.apply(mounted: [])
        #expect(try appliedBindings()["performer.0.pv_costume"]["package"].text == second)
        try f.library.setEnabled(second, enabled: false)
        try f.library.apply(mounted: [])
        #expect(try layerCostume(song) == "1")
    }

    @Test func lowJPCostumeWins() throws {
        let folder = try f.folder("suit")
        try f.addCostumes([(31, 1)], to: folder)
        let suit = try receive(folder)["packs"].items[0]
        try #require(suit["costumes"].items[0]["status"].text == "ok")
        let song = try receive(songWithCostume(1))["packs"].items[0]["songs"].items[0]
        #expect(try song["status"].text == "ok")
        try f.library.apply(mounted: []) // R08，日版自带的衣装仍不用绑定。
        #expect(try appliedBindings().matches([:]))
        #expect(try layerCostume(song) == "1")
    }

    @Test func reimportedCostumeKeepsBinding() throws {
        try importCostume("suit", cos: 1954)
        let song = try receive(songWithCostume())["packs"].items[0]["songs"].items[0]
        try f.library.apply(mounted: []) // R08、A04，应用后才有绑定。
        #expect(try appliedBindings()["performer.0.pv_costume"]["costume"].integer == 2)
        try f.library.setEnabled(identityPrefix("music"), enabled: false)
        try f.library.delete(identityPrefix("suit"))
        try importCostume("suit", cos: 1954)
        try f.library.setEnabled(identityPrefix("music"), enabled: true)
        try f.library.apply(mounted: [])
        #expect(try layerCostume(song) == "2")
    }

    private func appliedBindings() throws -> JSON {
        let doc = try cacheRoot().appendingPathComponent("Packs/\(identityPrefix("music"))/pack.json")
        return try JSON.read(doc.path)["songs"].items[0]["bindings"]
    }

    private func originals(_ name: String) throws -> URL {
        let doc = try JSON.read(f.mods.appendingPathComponent("Packs/\(identityPrefix(name))/pack.json").path)
        return try f.mods.appendingPathComponent("files/\(doc["input"].text)/data")
    }

    private func cacheRoot() throws -> URL {
        let doc = try JSON.read(f.mods.appendingPathComponent("current").path)
        return try f.mods.appendingPathComponent("cache/" + doc["cache"].text)
    }

    private func songWithCostume(_ cos: Int = 1954) throws -> URL {
        try f.pack("music", charts: [1], fields: ["performer.0.chara=MIK", "performer.0.pv_costume=\(cos)"])
    }

    private func layerCostume(_ song: JSON) throws -> String? {
        let path = try appliedFile(f.mods, databasePath)
        let slot = try song["slot"].integer
        return try parsePV(Data(contentsOf: path), path.path, only: slot).songs[slot]?["performer.0.pv_costume"]
    }

    private func progressReport(_ folder: URL) throws -> (JSON, [String]) {
        var steps = [String]()
        let report = try f.library.importSource(folder, available: .max, media: f.media, imported: imported,
                                                progress: { stage, done, total, _ in
            steps.append("\(stage) \(done)/\(total)")
        })
        return try (report["packs"].items[0], steps)
    }

    private func importCostume(_ name: String, cos: Int = 12) throws {
        let folder = try f.folder(name)
        try f.addCostumes([(31, cos)], to: folder)
        _ = try receive(folder)
    }

    private func importResource(_ name: String, path: String = "light_param/a.txt") throws {
        let folder = try f.folder(name)
        try f.addFiles([path], to: folder)
        _ = try receive(folder)
    }

    private func listedIDs() throws -> [String] {
        try f.library.list()["packs"].items.map { try $0["id"].text }
    }

    private func applyThree() throws {
        _ = try importSong("music", chart: 1)
        try importCostume("suit")
        try importResource("light")
        try f.library.apply(mounted: [])
    }

    private func place(_ pack: JSON) throws {
        let id = try pack["id"].text
        try pack.save(f.mods.appendingPathComponent("Packs/\(id)/pack.json").path)
        for song in try pack["songs"].items {
            try Data("old".utf8).writeFile(f.mods.appendingPathComponent("ready/songs/\(song["id"].text)/song"))
        }
        for (key, value) in try pack.get("parts")?.pairs ?? [] {
            try value.save(f.mods.appendingPathComponent("ready/\(key)/\(id)/part.json").path)
        }
    }

    private func storeFixture() throws -> (JSON, JSON, URL) {
        let song: JSON = ["id": .string("track"), "status": .string("ok")]
        let old: JSON = ["id": .string("all"), "songs": .array([song]),
                         "parts": ["costumes": .string("old"), "resources": .string("old")]]
        let doc = try old.merging(["parts": ["costumes": .string("new"), "resources": .string("new")]])
        try place(old)
        for name in ["ledger.json", "costumes.json", "mods.json"] {
            let previous: JSON = ["disabled": .strings(["all"])]
            try previous.save(f.mods.appendingPathComponent(name).path)
        }
        let work = f.root.appendingPathComponent("work")
        for file in ["ready/songs/track/song", "costumes/part.json", "resources/part.json"] {
            try Data("new".utf8).writeFile(work.appendingPathComponent(file))
        }
        return (old, doc, work)
    }

    private func makeLayers() throws -> URL {
        let layers = f.mods.appendingPathComponent("applied")
        for name in ["1", "2", "3"] {
            try fm.createDirectory(at: layers.appendingPathComponent(name), withIntermediateDirectories: true)
        }
        return layers
    }

    private func receive(_ source: URL, available: Int = .max) throws -> JSON {
        try f.library.importSource(source, available: available, media: f.media, imported: imported)
    }

    private func importPack(_ name: String, charts: [Int], badAudio: Int? = nil, result: String = "imported") throws -> JSON {
        let report = try receive(f.pack(name, charts: charts, badAudio: badAudio))
        let pack = try #require(report["packs"].items.first)
        let actual = try pack["result"].text
        try #require(actual == result, "\(pack.pythonString)")
        return pack
    }

    // S06。验独立歌的保号和撤回时明确给第二首不同原号。
    private func importSong(_ name: String, chart: Int, result: String = "imported", first: Int = 101) throws -> JSON {
        let pack = try receive(f.pack(name, charts: [chart], first: first))["packs"].items[0]
        try #require(pack["result"].text == result)
        let song = try #require(pack["songs"].items.first)
        let status = try song["status"].text
        try #require(status == "ok", "\(song.pythonString)")
        return song
    }

    private func expectEmptyLibrary() throws {
        let paths = try fm.subpathsOfDirectory(atPath: f.mods.path)
        #expect(paths.filter { $0 != "tmp" }.isEmpty)
    }
}
