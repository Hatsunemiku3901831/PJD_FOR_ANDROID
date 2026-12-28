import Foundation
import Testing
@testable import PJDModKit

struct AndroidUpdateTests {
    private let db = "rom/mod_pv_db.txt", chart = "rom/script/pv_040_easy.dsc"
    private let audio = "rom/sound/song/pv_040.ogg", movie = "rom/movie/pv_040.usm"

    private func config(_ folder: URL, _ roots: [String] = ["."], version: String = "fix", author: String = "A") throws {
        let list = roots.map { "'\($0)'" }.joined(separator: ",")
        let text = "name='甲'\nauthor='\(author)'\ninclude=[\(list)]\nversion='\(version)'\nenabled=true\n"
        try Data(text.utf8).writeFile(folder.appendingPathComponent("config.toml"))
    }

    private func source(_ f: DeviceFixture, _ name: String, first: Int = 40, charts: [Int] = [1]) throws -> URL {
        let folder = try f.pack(name, charts: charts, first: first)
        try config(folder)
        return folder
    }

    private func put(_ folder: URL, _ path: String, _ value: String) throws {
        try Data(value.utf8).writeFile(folder.appendingPathComponent(path))
    }

    private func send(_ f: DeviceFixture, _ folder: URL, time: String = "0") throws -> JSON {
        let result = try f.library.importSource(folder, available: .max, media: f.media, imported: time)
        let packs = try result["packs"].items
        try #require(packs.count == 1)
        try #require(packs[0]["result"].text != "rejected", "\(packs[0].pythonString)")
        return packs[0]
    }

    private func numbers(_ pack: JSON) throws -> [Int] {
        try pack["songs"].items.map { try $0["original"].integer }
    }

    private func repeatImport(_ f: DeviceFixture, _ folder: URL) throws {
        let before = try payloadFiles(f.mods.path)
        _ = try send(f, folder, time: "2")
        #expect(try payloadFiles(f.mods.path).matches(before))
    }

    @Test func full() throws {
        // FULL、FEWER、RENUMBER。两份方案开关不同，更新后不能因配置 enabled=true 重置。
        let f = try DeviceFixture(), old = try source(f, "old", charts: [1, 2, 3])
        try config(old, version: "v3")
        try put(old, "extra", "extra")
        let id = try send(f, old)["id"].text
        try f.library.editPlans { try $0.copy("关") }
        try f.library.setEnabled(id, enabled: false)
        let plans = try f.library.plans().doc
        let ledger = try JSON.read(f.mods.appendingPathComponent("ledger.json").path)
        let folder = try source(f, "new", first: 42)
        let replaced = try send(f, folder)
        #expect(try numbers(replaced) == [42])
        #expect(replaced.get("updateRule") == nil)
        #expect(try replaced["version"].text == "fix")
        #expect(try replaced["notes"].strings.contains("已更新，仍为停用"))
        #expect(try replaced["notes"].strings.contains("更新后少了 2 首，40、41"))
        #expect(try f.library.plans().doc.matches(plans))
        #expect(try JSON.read(f.mods.appendingPathComponent("ledger.json").path).matches(ledger))
        let saved = try AndroidStorage(f.library).load(replaced["input"].text)
        #expect(try saved.files.keys.sorted() == inventory(folder.path))
        #expect(saved.inherited.isEmpty)
        let only = try source(f, "only", first: 12)
        _ = try send(f, only)
        try f.library.setEnabled(id, enabled: true)
        _ = try send(f, only)
        let renumbered = try send(f, source(f, "renumbered", first: 13))
        #expect(try renumbered["notes"].strings.contains("更新后少了 12，旧成绩仍保留"))
        let rows = try JSON.read(f.mods.appendingPathComponent("ledger.json").path)["songs"].items
        #expect(try rows.map { try $0["original"].integer }.suffix(2) == [12, 13])
    }

    @Test func otherAndPlain() throws {
        // OTHER、NO-PAIR。不同作者与相同身份、均无登记的两种情况。
        let f = try DeviceFixture(), a = try f.folder("old"), b = try f.folder("new")
        try config(a)
        try f.addFiles(["light_param/a.txt"], to: a)
        try config(b, author: "B")
        try f.addFiles(["light_param/B.txt"], to: b)
        let one = try send(f, a)
        let other = try send(f, b)
        #expect(try one["id"].text != other["id"].text)
        #expect(try f.library.list()["packs"].items.count == 2)
        try config(b)
        let next = try send(f, b)
        #expect(try next["id"].text == one["id"].text)
        #expect(next.get("updateRule") == nil)
        #expect(try next["resources"].items.map { try $0["path"].text } == ["light_param/B.txt"])
    }

    @Test func references() throws {
        // REFERENCE、NO-TABLE、REPEAT。正式应用后能直接读到旧包的主音轨、新包的谱和图。
        let f = try DeviceFixture(), old = try source(f, "old"), patch = try source(f, "patch", charts: [1, 2])
        let first = try send(f, old)
        let firstKey = try first["input"].text
        try f.library.apply(mounted: [])
        let before = try payloadFiles(f.mods.appendingPathComponent("applied").path)
        let pointer = try Data(contentsOf: f.mods.appendingPathComponent("current"))
        let audioURL = try appliedFile(f.mods, "rom_switch/rom/sound/song/pv_983.ogg")
        for name in [chart, audio] { try FileManager.default.removeItem(at: patch.appendingPathComponent(name)) }
        let merged = try send(f, patch, time: "1")
        #expect(try merged["updateRule"].text == "U04")
        #expect(try merged["notes"].strings.contains("这是更新包，已合到《甲》上"))
        #expect(try numbers(merged) == [40, 41])
        #expect(try merged["songs"].items.allSatisfy { try $0["status"].text == "ok" })
        #expect(try f.library.list()["pending"].boolean)
        #expect(try payloadFiles(f.mods.appendingPathComponent("applied").path).matches(before))
        #expect(try Data(contentsOf: f.mods.appendingPathComponent("current")) == pointer)
        try repeatImport(f, patch)
        let view = try AndroidStorage(f.library).load(merged["input"].text)
        #expect(view.files[audio]?.from == firstKey)
        #expect(view.files[chart]?.from == firstKey)
        #expect(try view.files[db]?.from == merged["input"].text)
        try f.library.apply(mounted: [])
        #expect(try appliedFile(f.mods, "rom_switch/rom/sound/song/pv_983.ogg") == audioURL)
        let next = try source(f, "next", charts: [2])
        let script = try f.folder("script")
        try config(script)
        try Data(contentsOf: next.appendingPathComponent(chart)).writeFile(script.appendingPathComponent(chart))
        let update = try send(f, script)
        #expect(try update["updateRule"].text == "U05")
        #expect(try update["notes"].strings.contains("这是更新包，已合到《甲》上"))
        #expect(try numbers(update) == [40, 41])
        #expect(try update["songs"].items[0]["revision"].text != merged["songs"].items[0]["revision"].text)
        try repeatImport(f, script)
        try f.library.apply(mounted: [])
        #expect(try appliedFile(f.mods, "rom_switch/rom/sound/song/pv_983.ogg") == audioURL)
        #expect(try !f.library.list()["pending"].boolean)
    }

    @Test func emptyAndMissing() throws {
        // EMPTY、MISSING。一直未选中的旧 c 不会补缺件。空根重导后不能只改配置找回旧歌。
        for roots in [[], ["missing"]] {
            let f = try DeviceFixture(), empty = try f.folder("empty")
            _ = try send(f, source(f, "old"))
            try config(empty, roots)
            let updated = try send(f, empty)
            #expect(try numbers(updated).isEmpty)
            #expect(updated.get("updateRule") == nil)
            let view = try AndroidStorage(f.library).load(updated["input"].text)
            #expect(view.files.keys.sorted() == ["config.toml"])
            #expect(view.inherited.isEmpty)
            try repeatImport(f, empty)
            try config(empty)
            #expect(try numbers(send(f, empty)).isEmpty)
        }
        let f = try DeviceFixture(), old = try f.folder("old"), patch = try source(f, "patch")
        try config(old, ["a"])
        try put(old, "c/" + chart, "inactive")
        try put(old, "a/README.md", "a")
        _ = try send(f, old)
        try FileManager.default.removeItem(at: patch.appendingPathComponent(chart))
        let updated = try send(f, patch)
        #expect(updated.get("updateRule") == nil)
        #expect(try AndroidStorage(f.library).load(updated["input"].text).files["c/" + chart] == nil)
    }

    @Test func media() throws {
        // MEDIA。新歌表指的还是原始 USM 路径，库中和运行表上只留换封装后的成品。
        let f = try DeviceFixture(), old = try source(f, "old")
        let movie1 = DeviceMovieTests().vp9(), movie2 = DeviceMovieTests().h264()
        try movie1.writeFile(old.appendingPathComponent(movie))
        let first = try send(f, old)
        let next = try send(f, source(f, "missingMovie"))
        #expect(try next["updateRule"].text == "U04")
        let view = try AndroidStorage(f.library).load(next["input"].text)
        let kept = try #require(view.files[movie])
        #expect(try kept.from == first["input"].text)
        #expect(try kept.row["originalSha256"].text == sha256(movie1))
        #expect(try digest(kept.url.path) != sha256(movie1))
        try f.library.apply(mounted: [])
        let path = "rom_switch/rom/movie/pv_983.mp4"
        #expect(try appliedFile(f.mods, path).path == kept.url.path)
        let patch = try f.folder("patch")
        try config(patch)
        try movie2.writeFile(patch.appendingPathComponent(movie))
        let result = try send(f, patch)
        #expect(try result["updateRule"].text == "U05")
        let replacement = try #require(AndroidStorage(f.library).load(result["input"].text).files[movie])
        #expect(replacement.url != kept.url)
        #expect(try replacement.row["originalSha256"].text == sha256(movie2))
        try f.library.apply(mounted: [])
        #expect(try appliedFile(f.mods, path).path == replacement.url.path)
    }

    @Test(arguments: ["webm", "mp4", "usm"]) func movieAlternatives(_ suffix: String) throws {
        // P17、B08、U04。同名影片只在旧包时合并，新包已带同名 MP4 时不能把旧 USM 带回来。
        let mp4 = "rom/movie/pv_040.mp4"
        let declared = "rom/movie/pv_040." + suffix
        let f = try DeviceFixture(), old = try source(f, "old"), patch = try source(f, "new")
        let oldBytes = DeviceMovieTests().vp9(), newBytes = DeviceMovieTests().mp4()
        try oldBytes.writeFile(old.appendingPathComponent(movie))
        let prior = try send(f, old)
        let table = try String(contentsOf: patch.appendingPathComponent(db), encoding: .utf8)
        try put(patch, db, table.replacingOccurrences(of: movie, with: declared))
        let complete = declared == movie
        if complete { try newBytes.writeFile(patch.appendingPathComponent(mp4)) }
        let update = try send(f, patch)
        let contents = try AndroidStorage(f.library).load(update["input"].text)
        #expect(update.get("updateRule")?.pythonString == (complete ? nil : "U04"), "\(declared)")
        #expect(try update["songs"].items[0]["pv"]["base"].text == "movie", "\(declared)")
        if complete {
            #expect(contents.files[movie] == nil)
            #expect(try contents.files[mp4]?.row["originalSha256"].text == sha256(newBytes))
        } else {
            #expect(try contents.files[movie]?.from == prior["input"].text, "\(declared)")
            #expect(try contents.files[movie]?.row["originalSha256"].text == sha256(oldBytes))
        }
        try f.library.apply(mounted: [])
        let actual = try appliedFile(f.mods, "rom_switch/rom/movie/pv_983.mp4")
        #expect(actual.path == contents.files[complete ? mp4 : movie]?.url.path)
    }

    @Test func repeatedBatch() throws {
        // REPEAT、BATCH。同一批既可先装完整包再补谱，也可在既有包上先补谱再补主音轨。
        for twoPatches in [false, true] {
            let f = try DeviceFixture(), old = try source(f, "old"), variant = try source(f, "variant", charts: [2])
            let root = f.root.appendingPathComponent("bundle")
            let first = root.appendingPathComponent("01"), second = root.appendingPathComponent("02")
            try config(second)
            let bytes = try Data(contentsOf: variant.appendingPathComponent(chart))
            if twoPatches {
                try FileManager.default.removeItem(at: old.appendingPathComponent(audio))
                _ = try send(f, old)
                try config(first)
                try bytes.writeFile(first.appendingPathComponent(chart))
                try Data(contentsOf: variant.appendingPathComponent(audio)).writeFile(second.appendingPathComponent(audio))
            } else {
                try FileManager.default.moveItem(at: old, to: first)
                try bytes.writeFile(second.appendingPathComponent(chart))
            }
            func receive(_ time: String) throws -> JSON {
                let report = try f.library.importSource(root, available: .max, media: f.media, imported: time)
                let packs = try report["packs"].items
                try #require(packs.count == 2)
                #expect(try packs.map { try $0["folder"].text } == ["01", "02"])
                #expect(try packs[1]["updateRule"].text == "U05")
                #expect(try packs[1]["songs"].items[0]["status"].text == "ok")
                return packs[1]
            }
            let initial = try receive("A")
            try f.library.apply(mounted: [])
            let before = try payloadFiles(f.mods.path)
            for t in ["B", "C"] {
                let again = try receive(t)
                #expect(try again["input"].matches(initial["input"]), "两补丁 \(twoPatches)，第 \(t) 次清单")
                #expect(try again["imported"].text == "A", "两补丁 \(twoPatches)，第 \(t) 次时间")
                #expect(try payloadFiles(f.mods.path).matches(before), "两补丁 \(twoPatches)，第 \(t) 次全库")
                #expect(try !f.library.list()["pending"].boolean)
            }
            // 批次里只改一个谱，字节数不变也必须收到新版本。
            let changed = try source(f, "changed", charts: [3])
            let replacement = try Data(contentsOf: changed.appendingPathComponent(chart))
            #expect(replacement.count == bytes.count)
            try replacement.write(to: (twoPatches ? first : second).appendingPathComponent(chart))
            let revised = try receive("D")
            #expect(try revised["input"].text != initial["input"].text)
            #expect(try revised["songs"].items[0]["revision"].text != initial["songs"].items[0]["revision"].text)
            #expect(try f.library.list()["pending"].boolean)
        }
    }

    @Test func sharedLanguageRoot() throws {
        // P30、R02、U05。物理目录先当语言目录又被显式列为根时，文字表只在普通根对应的位置生效。
        let text = "rom/lang2/mod_str_array.toml"
        for roots in [[".", "rom_steam_cn"], ["rom_steam_cn", "."], ["."]] {
            let f = try DeviceFixture(), patch = try f.folder("new")
            _ = try send(f, source(f, "old"))
            try config(patch, roots)
            try put(patch, "rom_steam_cn/" + text, "# cn")
            let report = try send(f, patch)
            let files = try AndroidPack(report, library: f.library).input.files
            let standalone = roots.count == 1
            #expect(report.get("updateRule")?.pythonString == (standalone ? "U05" : nil), "\(roots)")
            #expect(try numbers(report) == (standalone ? [40] : []))
            #expect(try files.read("lang2/mod_str_array.toml") == (standalone ? Data() : Data("# cn".utf8)))
            #expect(try report["notes"].strings.contains("文字表请放在 rom/lang2 下") == standalone)
            if !standalone {
                try put(patch, text, "# bare")
                let next = try send(f, patch)
                let index = try AndroidPack(next, library: f.library).input.files
                let selected = roots.first == "." ? "# bare" : "# cn"
                #expect(try index.read("lang2/mod_str_array.toml") == Data(selected.utf8))
                #expect(index.registrations["lang2/mod_str_array.toml"]?.count == 2)
                let (doc, dirs) = try sources(patch, device: true)
                let direct = try DevicePackFiles(patch, config: doc, roots: dirs)
                #expect(try direct.read("lang2/mod_str_array.toml") == Data(selected.utf8))
            }
        }
    }

    private func roots(_ f: DeviceFixture) throws -> URL {
        let start = try f.folder("start")
        try config(start, ["a", "b"])
        for (i, root) in ["a", "a/rom_steam_cn", "b", "c"].enumerated() {
            let sample = try source(f, String(i), first: 40 + i)
            let target = start.appendingPathComponent(root + "/rom")
            try FileManager.default.createDirectory(at: target.deletingLastPathComponent(), withIntermediateDirectories: true)
            try FileManager.default.moveItem(at: sample.appendingPathComponent("rom"), to: target)
            try put(target, "label", root)
        }
        return start
    }

    @Test func rerankAndAppend() throws {
        // RERANK、REDUCE、RENAME。带两次换根再只改预览，重新开库和应用都要使用同一组原件。
        let f = try DeviceFixture()
        _ = try send(f, roots(f))
        let patch = try f.folder("next")
        for (i, list) in [["b", "a"], ["b"], ["new"], ["new"]].enumerated() {
            try config(patch, list)
            if i == 2 { try put(patch, "new/README.md", "new") }
            if i == 3 { try put(patch, "preview.png", "preview") }
            let merged = try send(f, patch)
            #expect(try merged["updateRule"].text == "U05")
            #expect(try numbers(merged) == [40, 41, 42])
            let pack = try AndroidPack(merged, library: f.library)
            let files = pack.input.files
            #expect(try files.read("label") == Data("b".utf8))
            let tables = try #require(files.registrations["mod_pv_db.txt"])
            #expect(try tables.map { try parsePV(Data(contentsOf: $0), "sample").rows[0].number } == [42, 41, 40])
            try repeatImport(f, patch)
        }
        try f.library.apply(mounted: [])
        #expect(try !f.library.list()["pending"].boolean)
    }

    @Test func replaceAndReselect() throws {
        // REPLACE、RESELECT。c 的旧表不能挡住 a 的新表。让 c 第一次可见后立即用于缺谱判断。
        for hasTable in [true, false] {
            let f = try DeviceFixture(), original = try roots(f), patch = try f.folder("next")
            _ = try send(f, original)
            try config(patch, ["c", "a"])
            if hasTable {
                try Data(contentsOf: original.appendingPathComponent("c/" + db)).writeFile(patch.appendingPathComponent("a/" + db))
            }
            let merged = try send(f, patch)
            let tables = try #require(AndroidPack(merged, library: f.library).input.files.registrations["mod_pv_db.txt"])
            #expect(try merged["updateRule"].text == (hasTable ? "U04" : "U05"))
            #expect(try numbers(merged) == (hasTable ? [43] : [40, 41, 42, 43]))
            #expect(try merged["songs"].items.allSatisfy { try $0["status"].text == "ok" })
            #expect(tables.count == (hasTable ? 1 : 4))
            if hasTable {
                #expect(try merged["notes"].strings.contains("更新后少了 3 首，40、41、42"))
                #expect(tables[0].path.hasSuffix("/a/" + db))
            } else {
                #expect(tables[0].path.hasSuffix("/c/" + db))
            }
            try repeatImport(f, patch)
        }
    }

    @Test func shadow() throws {
        // SHADOW。a 的新表留库，旧表仍然生效，重新选中的当次才切到新表。
        let f = try DeviceFixture(), original = try roots(f), patch = try f.folder("next")
        let old = try send(f, original)
        try config(patch, ["new"])
        try put(patch, "new/README.md", "root")
        try Data(contentsOf: original.appendingPathComponent("b/" + db)).writeFile(patch.appendingPathComponent("a/" + db))
        let changed = try send(f, patch)
        #expect(try numbers(changed) == [40, 41, 42])
        let view = try AndroidStorage(f.library).load(changed["input"].text)
        #expect(try view.files["a/" + db]?.from == changed["input"].text)
        let previous = try old["input"].text
        #expect(view.inherited.contains { $0.file.path == "a/" + db && $0.file.from == previous })
        try repeatImport(f, patch)
        let reselect = try f.folder("again")
        try config(reselect, ["a", "b"])
        let selected = try send(f, reselect)
        #expect(try numbers(selected) == [41, 42])
        #expect(try selected["notes"].strings.contains("更新后少了 40，旧成绩仍保留"))
        try repeatImport(f, reselect)
    }

    @Test func textAndBackups() throws {
        // P30、PSEUDO。藏在备份目录的表、语言目录的文字表和无关的 mod_* 都不能触发完整替换。
        let f = try DeviceFixture(), old = try source(f, "old"), patch = try f.folder("next")
        let text = "rom/lang2/mod_str_array.toml"
        try put(old, text, "# old")
        try put(old, "preview.png", "preview")
        try put(old, "mod.json", #"{"homepage":"https://gamebanana.com/mods/42"}"#)
        _ = try send(f, old)
        try config(patch)
        try put(patch, "rom_steam_cn/" + text, "# inactive")
        try put(patch, "rom/backup/mod_pv_db.txt", "# backup")
        try put(patch, "rom/mod_fake.txt", "# not a table")
        let merged = try send(f, patch)
        #expect(try merged["updateRule"].text == "U05")
        #expect(try merged["notes"].strings.contains("文字表请放在 rom/lang2 下"))
        #expect(try merged["preview"].text == "preview.png")
        #expect(try merged["source"]["id"].integer == 42)
        let files = try AndroidPack(merged, library: f.library).input.files
        #expect(try files.read("lang2/mod_str_array.toml") == Data("# old".utf8))
        #expect(try numbers(merged) == [40])
    }

    @Test func nestedAndBatch() throws {
        // NESTED、BATCH。先判断更新，再判断外层是否有用。同批更新运行时能找到前一版本的原件。
        for batch in [false, true] {
            let f = try DeviceFixture(), old = try source(f, "old"), part = try f.folder("patch")
            try config(part)
            let changed = try source(f, "variant", charts: [2])
            try Data(contentsOf: changed.appendingPathComponent(chart)).writeFile(part.appendingPathComponent(chart))
            let folder: URL
            if batch {
                folder = f.root.appendingPathComponent("together")
                try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: false)
                try FileManager.default.moveItem(at: old, to: folder.appendingPathComponent("01"))
                try FileManager.default.moveItem(at: part, to: folder.appendingPathComponent("02"))
            } else {
                _ = try send(f, old)
                let other = try f.pack("other", charts: [1])
                try FileManager.default.moveItem(at: other, to: part.appendingPathComponent("child"))
                folder = part
            }
            let result = try f.library.importSource(folder, available: .max, media: f.media, imported: "1")
            let packs = try result["packs"].items
            try #require(packs.count == 2)
            #expect(try packs[batch ? 1 : 0]["updateRule"].text == "U05")
            #expect(try f.library.list()["packs"].items.count == (batch ? 1 : 2))
            if batch { #expect(try packs[0]["songs"].items[0]["status"].text == "replaced") }
            try f.library.apply(mounted: [])
            #expect(try !f.library.list()["pending"].boolean)
        }
    }
}

// 整批重导。首次按路径顺序逐份生效，随后按每个身份实际收到的清单顺序认同批。
extension AndroidUpdateTests {
    private func batch(_ f: DeviceFixture, _ root: URL, _ time: String, library: DeviceLibrary? = nil) throws -> [JSON] {
        let report = try (library ?? f.library).importSource(root, available: .max, media: f.media, imported: time)
        return try report["packs"].items
    }

    private func hidden(_ f: DeviceFixture, table: Bool) throws -> URL {
        let old = try roots(f), root = f.root.appendingPathComponent("bundle")
        _ = try send(f, old)
        try config(root.appendingPathComponent("01"), ["a", "b"])
        let second = root.appendingPathComponent("02")
        try config(second, ["new"])
        try put(second, "new/README.md", "root")
        let input = try table ? old.appendingPathComponent("b/" + db)
            : source(f, "variant", charts: [2]).appendingPathComponent(chart)
        try Data(contentsOf: input).writeFile(second.appendingPathComponent("a/" + (table ? db : chart)))
        return root
    }

    private func stableBatch(_ f: DeviceFixture, _ root: URL, check: (JSON) throws -> Void) throws {
        var before = JSON.object([])
        for time in ["A", "B", "C"] {
            let rows = try batch(f, root, time)
            try #require(rows.count == 2)
            #expect(try rows.map { try $0["folder"].text } == ["01", "02"])
            #expect(try rows[1]["result"].text == "updated")
            if time == "A" {
                try f.library.apply(mounted: [])
                before = try payloadFiles(f.mods.path)
            } else {
                #expect(try before.matches(payloadFiles(f.mods.path)), "第 \(time) 次改动了库")
            }
            try check(rows[1])
            #expect(try !f.library.list()["pending"].boolean)
        }
    }

    @Test(arguments: [false, true]) func replayHidden(_ table: Bool) throws {
        // GROUP-CHART、GROUP-TABLE、GROUP-SINGLE。固定修订和应用谱实物来自首次独立对照。
        let f = try DeviceFixture(), root = try hidden(f, table: table)
        let original = "e9f272ab37845220ee974babaa9e85006b429b8e1af51acafc7136782e2fa818"
        let variant = "c49d107cdd9e3f3974d338f04eee68bdaa9551c29682a9076625ec2e3e19b82c"
        try stableBatch(f, root) { pack in
            #expect(try numbers(pack) == [40, 41, 42])
            #expect(try pack["songs"].items.first?["revision"].text == original)
            let active = try f.library.list()["packs"].items[0]
            #expect(try numbers(active) == [40, 41, 42])
            #expect(try active["songs"].items.first?["revision"].text == original)
            let actual = try appliedFile(f.mods, "rom_switch/rom/script/pv_983_easy.dsc")
            #expect(try digest(actual.path) == "216bcf7ef0fb50e3314df14666428a85238f6709d7de49caa058516d6541d19f")
        }
        let first = f.root.appendingPathComponent("standalone")
        try config(first, ["a", "b"])
        let fresh = try send(f, first)
        #expect(try numbers(fresh) == (table ? [41, 42] : [40, 41, 42]))
        if !table { #expect(try fresh["songs"].items.first?["revision"].text == variant) }
        #expect(try f.library.list()["pending"].boolean)
    }

    @Test(arguments: [false, true]) func replayLedger(_ patch: Bool) throws {
        // GROUP-WHOLE、GROUP-PATCH。01 不能从上次最终版补到 40 的音轨再领号。
        let f = try DeviceFixture(), root = f.root.appendingPathComponent("bundle")
        let first = try source(f, "bundle/01", charts: [1, 2])
        let second = try source(f, "bundle/02", first: 41, charts: [2])
        try FileManager.default.moveItem(at: first.appendingPathComponent(audio), to: second.appendingPathComponent(audio))
        if patch { try FileManager.default.removeItem(at: second.appendingPathComponent("rom/script/pv_041_easy.dsc")) }
        try stableBatch(f, root) { pack in
            #expect(try numbers(pack) == [41])
            #expect(pack.get("updateRule")?.pythonString == (patch ? "U04" : nil))
            let rows = try f.library.ledger().songs
            #expect(try rows.map { try $0["original"].integer } == [41])
            #expect(try rows.map { try $0["slot"].integer } == [983])
        }
    }

    @Test func replayMixed() throws {
        // GROUP-MIX、GROUP-EDIT。另一身份夹在中间。先只改乙，再只改甲的 02。
        let f = try DeviceFixture(), root = try hidden(f, table: false)
        let b = try f.pack("bundle/015", charts: [1], first: 80)
        let reports = try batch(f, root, "A")
        try #require(reports.count == 3)
        #expect(try reports.map { try $0["folder"].text } == ["01", "015", "02"])
        let prior = try f.library.orderedPackages()[0], ledger = try f.library.ledger().doc
        let other = try f.pack("other", charts: [2], first: 80).appendingPathComponent("rom/script/pv_080_easy.dsc")
        try Data(contentsOf: other).write(to: b.appendingPathComponent("rom/script/pv_080_easy.dsc"))
        try put(b, "README.md", "新说明")
        let changed = try batch(f, root, "B")
        #expect(try f.library.orderedPackages()[0].matches(prior))
        #expect(try f.library.ledger().doc.matches(ledger))
        #expect(try changed[1]["songs"].items[0]["revision"].text != reports[1]["songs"].items[0]["revision"].text)
        try f.library.apply(mounted: [])
        let location = root.appendingPathComponent("02/a/" + chart)
        let newChart = try source(f, "new", charts: [3]).appendingPathComponent(chart)
        let bytes = try Data(contentsOf: newChart)
        #expect(try bytes.count == Data(contentsOf: location).count)
        try bytes.write(to: location)
        let last = try batch(f, root, "C")[2]
        #expect(try last["input"].text != prior["input"].text)
        #expect(try last["songs"].items[0]["revision"].text != prior["songs"].items[0]["revision"].text)
        #expect(try f.library.list()["pending"].boolean)
    }

    @Test func replayRejected() throws {
        // GROUP-REJECT。末份配置可以读出身份，但依赖字段非法。两份原始摘要都要记下，收下的是第一份。
        let f = try DeviceFixture(), root = f.root.appendingPathComponent("bundle")
        let first = try source(f, "bundle/01"), second = try source(f, "bundle/02", first: 41)
        let config = second.appendingPathComponent("config.toml")
        let text = try String(contentsOf: config, encoding: .utf8) + "dependencies=7\n"
        try Data(text.utf8).write(to: config)
        let hashes = try [first, second].map { try sha256(payloadFiles($0.path).canonical()) }
        var before = JSON.object([])
        for time in ["A", "B"] {
            let result = try batch(f, root, time)
            try #require(result.count == 2)
            #expect(try result.map { try $0["folder"].text } == ["01", "02"])
            #expect(try result[1]["result"].text == "rejected")
            #expect(try numbers(result[0]) == [40])
            let current = try f.library.orderedPackages()[0]
            #expect(try current["inputs"]["hashes"].strings == hashes)
            #expect(try current["inputs"]["accepted"].integer == 1)
            if time == "A" {
                try f.library.apply(mounted: [])
                before = try payloadFiles(f.mods.path)
            } else {
                #expect(try before.matches(payloadFiles(f.mods.path)))
                #expect(try !f.library.list()["pending"].boolean)
            }
        }
    }

    @Test(arguments: ["来源", "目录", "底"]) func replayMetadata(_ change: String) throws {
        // GROUP-META。即使外部信息有变化，内容仍是第一次的合成结果。
        let f = try DeviceFixture(), other = try DeviceFixture(images: "another")
        var root = try hidden(f, table: false)
        let old = try batch(f, root, "A")[1]
        let ledger = try f.library.ledger().doc
        var library = f.library
        if change == "来源" {
            let renamed = f.root.appendingPathComponent("renamed")
            try FileManager.default.moveItem(at: root, to: renamed)
            root = renamed
        } else if change == "目录" {
            try FileManager.default.moveItem(at: root.appendingPathComponent("02"), to: root.appendingPathComponent("03"))
        } else {
            library = DeviceLibrary(root: f.mods, base: other.library.base, catalog: other.library.catalog)
        }
        let pack = try batch(f, root, "B", library: library)[1]
        #expect(try pack["source"]["name"].text == root.lastPathComponent)
        #expect(try pack["folder"].text == (change == "目录" ? "03" : "02"))
        #expect(try pack["base"].text == library.catalog.manifest)
        #expect(try pack["input"].matches(old["input"]))
        #expect(try pack["updateRule"].text == "U05")
        #expect(try pack["songs"].items[0]["revision"].text == old["songs"].items[0]["revision"].text)
        #expect(try library.ledger().doc.matches(ledger))
        let latest = try library.orderedPackages()[0]
        #expect(try latest["input"].matches(old["input"]))
        let files = try AndroidPack(latest, library: library).input.files
        #expect(try files.read("label") == Data("a/rom_steam_cn".utf8))
        let tables = try #require(files.registrations["mod_pv_db.txt"])
        #expect(try tables.map { try parsePV(Data(contentsOf: $0), "table").rows[0].number } == [41, 40, 42])
    }

    @Test func replayRepair() throws {
        // GROUP-REPAIR。完整包的输入摘要没变，损坏的库内原件也要修复。
        let f = try DeviceFixture(), folder = try source(f, "full")
        let pack = try send(f, folder)
        let stored = try f.mods.appendingPathComponent("files/\(pack["input"].text)/data/" + chart)
        let bytes = try Data(contentsOf: stored)
        try Data(bytes.prefix(5)).write(to: stored)
        _ = try send(f, folder, time: "B")
        #expect(try Data(contentsOf: stored) == bytes)
        try f.library.apply(mounted: [])
        #expect(try !f.library.list()["pending"].boolean)
    }

    @Test func replayOrder() throws {
        // GROUP-ORDER。新顺序和中间导入过的另一版都要重新处理。
        let f = try DeviceFixture(), root = f.root.appendingPathComponent("bundle")
        let first = try source(f, "bundle/01")
        _ = try source(f, "bundle/02", first: 41)
        #expect(try numbers(batch(f, root, "A")[1]) == [41])
        try FileManager.default.moveItem(at: first, to: root.appendingPathComponent("03"))
        #expect(try numbers(batch(f, root, "B")[1]) == [40])
        _ = try send(f, source(f, "third", first: 42))
        #expect(try numbers(batch(f, root, "C")[1]) == [40])
        #expect(try f.library.ledger().songs.map { try $0["original"].integer } == [40, 41, 42])
    }

    @Test(arguments: ["启用", "停用", "换包", "整批"]) func replayEnabled(_ mode: String) throws {
        // GROUP-ENABLE。开关只改变预览，入库成功后才补登记。整批只看最终入选的歌。
        let f = try DeviceFixture(), seed = try source(f, "seed", first: 42)
        try put(seed, "config.toml", "name='甲'\nauthor='A'\ninclude=['.']\nenabled=false\n")
        let id = try send(f, seed)["id"].text
        let root: URL
        if mode == "整批" {
            root = f.root.appendingPathComponent("bundle")
            let first = try source(f, "bundle/01", charts: [1, 2])
            let second = try source(f, "bundle/02", first: 41, charts: [2])
            try FileManager.default.moveItem(at: first.appendingPathComponent(audio), to: second.appendingPathComponent(audio))
        } else {
            root = try source(f, "only", first: 12)
        }
        let expected = mode == "整批" ? 41 : 12
        let last = try #require(batch(f, root, "A").last)
        #expect(try numbers(last) == [expected])
        #expect(try !last["enabled"].boolean)
        #expect(try f.library.ledger().songs.isEmpty)
        if mode == "停用" {
            try repeatImport(f, root)
            return
        }
        let file = f.mods.appendingPathComponent("ledger.json"), initial = try Data(contentsOf: file)
        try f.library.setEnabled(id, enabled: true)
        let slot = try f.library.list()["packs"].items[0]["songs"].items[0]["slot"].integer
        #expect(try Data(contentsOf: file) == initial)
        if mode == "换包" {
            _ = try send(f, source(f, "new", first: 13))
            #expect(try f.library.ledger().songs.map { try $0["original"].integer } == [13])
            return
        }
        let before = try payloadFiles(f.mods.path)
        _ = try batch(f, root, "B")
        let after = try payloadFiles(f.mods.path), rows = try f.library.ledger().songs
        #expect(try Data(contentsOf: file) != initial)
        #expect(try before.merging(["ledger.json": after["ledger.json"]]).matches(after))
        #expect(try rows.map { try $0["original"].integer } == [expected])
        #expect(try rows.map { try $0["slot"].integer } == [slot])
        if mode == "启用" {
            try repeatImport(f, root)
            try f.library.apply(mounted: [])
            try repeatImport(f, root)
            #expect(try !f.library.list()["pending"].boolean)
        }
    }

    @Test(arguments: ["歌表", "道具", "嵌套道具", "空外层", "新合格"]) func replayLate(_ sample: String) throws {
        // GROUP-LATE。合成后才读到的歌表坏行按 S01 跳过。缺字段的道具表仍应说明拒收原因。
        func snapshot(_ f: DeviceFixture) throws -> JSON {
            let files = try payloadFiles(f.mods.path)
            for (path, _) in try files.pairs where path.hasSuffix(".json") || path == "current" {
                let doc = try JSON.read(f.mods.appendingPathComponent(path).path)
                #expect(!doc.pythonString.contains(f.root.path))
            }
            return files
        }

        for applied in [false, true] {
            let f = try DeviceFixture(), first = try source(f, "bundle/01")
            let root = first.deletingLastPathComponent(), second = root.appendingPathComponent("02")
            if sample == "新合格" {
                try config(second)
                let variant = try source(f, "variant", charts: [2]).appendingPathComponent(chart)
                try Data(contentsOf: variant).writeFile(second.appendingPathComponent(chart))
                let id = try send(f, first)["id"].text
                let path = "Packs/\(id)/pack.json"
                let saved = try JSON.read(f.mods.appendingPathComponent(path).path)
                let hashes = try [first, second].map { try sha256(payloadFiles($0.path).canonical()) }
                let inputs: JSON = ["hashes": .strings(hashes), "accepted": .int(1)]
                try f.library.edit { try $0.save(saved.merging(["inputs": inputs]).withRecordDigest(), as: path) }
                let revision = "c49d107cdd9e3f3974d338f04eee68bdaa9551c29682a9076625ec2e3e19b82c"
                for time in ["B", "C"] {
                    let before = try payloadFiles(f.mods.path)
                    let rows = try batch(f, root, time)
                    #expect(try rows.map { try $0["folder"].text } == ["01", "02"])
                    let last = try #require(rows.last)
                    #expect(try last["result"].text == "updated")
                    let current = try f.library.orderedPackages()[0]
                    #expect(try current["inputs"]["accepted"].integer == 2)
                    #expect(current.get("updateRule")?.pythonString == "U05")
                    #expect(try current["songs"].items[0]["revision"].text == revision)
                    let after = try snapshot(f)
                    if time == "C" { #expect(try before.matches(after)) }
                }
                return
            }
            let empty = sample == "空外层", nested = empty || sample == "嵌套道具"
            let songTable = sample == "歌表"
            if songTable {
                try put(first, "b/" + db, "bad\n")
            } else if !empty {
                try put(first, "b/rom/mod_hand_item_data.txt", "data.0.point=1\n")
            }
            try config(second, empty ? [] : ["b"])
            if nested { _ = try f.pack("bundle/02/child", charts: [1], first: 80) }
            var initial = JSON.object([])
            for time in ["A", "B", "C"] {
                let report = try f.library.importSource(root, available: .max, media: f.media, imported: time)
                let rows = try report["packs"].items, success = time == "A" ? "imported" : "updated"
                let folders = ["01"] + (empty ? [] : ["02"]) + (nested ? ["02/child"] : [])
                let results = [success] + (empty ? [] : [songTable ? "updated" : "rejected"]) + (nested ? [success] : [])
                #expect(try rows.map { try $0["folder"].text } == folders)
                #expect(try rows.map { try $0["result"].text } == results, "第 \(time) 次，首次后应用 \(applied)")
                let notice = "找到了里面的包，已跳过外层空目录 02"
                #expect(try report["notes"].strings.contains(notice) == empty)
                if songTable {
                    let row = try #require(rows.first { try $0["folder"].text == "02" })
                    #expect(try row["updateRule"].text == "U05")
                    #expect(try row["notes"].strings.contains("mod_pv_db.txt：已跳过第 1 行，其余内容照常读取"))
                } else if !empty {
                    let row = try rows.first { try $0["folder"].text == "02" }
                    #expect(row?.get("reason")?.pythonString.hasSuffix("data.0.item_str") == true)
                }
                if applied && time == "A" { try f.library.apply(mounted: []) }
                let listing = try f.library.list(), packs = try listing["packs"].items
                try #require(packs.count == (nested ? 2 : 1))
                #expect(try packs[0]["inputs"]["accepted"].integer == (songTable ? 2 : 1))
                #expect(try numbers(packs[0]) == [40])
                #expect(try packs[0]["songs"].items[0]["slot"].integer == 983)
                if nested { #expect(try numbers(packs[1]) == [80]) }
                if applied { #expect(try !listing["pending"].boolean) }
                let files = try snapshot(f)
                if time == "A" { initial = files } else { #expect(try initial.matches(files)) }
            }
        }
    }
}
