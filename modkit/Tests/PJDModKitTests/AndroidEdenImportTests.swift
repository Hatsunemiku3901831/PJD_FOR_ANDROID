import Foundation
import Testing
@testable import PJDModKit

struct AndroidEdenImportTests {
    // E01。分别命中旧预制包的 X 谱、衣装、模式、谱头、时间、封面和长歌词校验。
    private let fixed = [
        (803, "edenxpack-803", 843), (1027, "edencatchypoppack-1027", 837),
        (1159, "edenbeginnerpack-1159", 891), (1172, "edenrockpack-1172", 894),
        (1219, "edenbeginnerpack-1219", 838), (1231, "edenbeginnerpack-1231", 881),
        (1277, "edencatchypoppack-1277", 886),
    ]

    @Test func fixedIDsReachRoster() throws {
        let f = try DeviceFixture()
        let folder = try source(f, originals: fixed.map { $0.0 })
        let report = try f.library.importSource(folder, available: .max, media: f.media, imported: "fixture")
        let pack = try #require(report["packs"].items.first)
        let rows = try pack["songs"].items
        let revision = "e9f272ab37845220ee974babaa9e85006b429b8e1af51acafc7136782e2fa818"
        var roster = [String]()
        for (number, id, slot) in fixed {
            let row = try #require(rows.first { try $0["original"].integer == number })
            #expect(try row["id"].text == id)
            let status = try row["status"].text
            #expect(status == "ok", "\(id)：\(row.get("reason")?.pythonString ?? status)")
            guard status == "ok" else { continue }
            #expect(try row["slot"].integer == slot)
            #expect(try row["revision"].text == revision)
            roster.append("\(slot)\t\(id)/pv-\(number)\t\(revision)\t0")
        }
        try #require(roster.count == fixed.count)
        try f.library.apply(mounted: [])
        // R08。转换移至应用阶段，内容锁提示也在应用后按原包装入列表。
        let listed = try f.library.list()["packs"].items
        let applied = try #require(listed.first { try $0["id"].text == pack["id"].text })
        for (_, id, _) in fixed {
            #expect(try applied["notes"].strings.contains { $0.contains(id) && $0.contains("lock") })
        }
        let layer = try JSON.read(f.mods.appendingPathComponent("current").path)["layer"].text
        let file = f.mods.appendingPathComponent("Layers/\(layer)/tables/roster.tsv")
        let lines = try String(contentsOf: file, encoding: .utf8).split(separator: "\n").map(String.init)
        #expect(lines.sorted() == roster.sorted())
    }

    @Test func presetStillNeedsProof() throws {
        let f = try DeviceFixture()
        let folder = try source(f, originals: [803, 1027, 1159, 1231])
        for item in try discoverSongs(folder, device: true) {
            let out = f.root.appendingPathComponent("ready/songs/" + item.pid)
            let job = try SongConversion(item, slot: .int(983), root: f.root, bindings: [:])
            _ = try job.convert(media: f.media, movies: f.root.appendingPathComponent("movies"), out: out)
            // 保留自制内容，改成无 DML 转制来源的预制包，重新计算声明锁。
            let file = out.appendingPathComponent("pack.json")
            var pack = try JSON.object(JSON.read(file.path).pairs.filter { $0.0 != "maker" })
            if item.pv == 803 {
                // 证明和声明齐全，仍须核对旧 X 曲包的谱面摘要。
                let method = "x-scene-to-jacket"
                let proof: JSON = try [
                    "method": .string(method), "source": pack["sourceSha256"], "pv": .int(803),
                    "part": .string(digest(out.appendingPathComponent("database/song.txt").path)), "replacement": [:],
                ]
                pack = try pack.merging(["adaptation": proof, "requires": .strings(capabilities + [method, stillBackground])])
            }
            try pack.save(file.path)
            let docs: JSON = try ["pack.json": pack, "songs.json": JSON.read(out.appendingPathComponent("songs.json").path),
                                  "files.json": JSON.read(out.appendingPathComponent("files.json").path)]
            let choice: JSON = try ["id": .string(item.pid), "slot": .int(983), "lock": .string(fingerprint(docs))]
            let error = #expect(throws: ModKitError.self) { try loadPack(f.root, choice: choice) }
            let reason = switch item.pv {
            case 803: "X chart not in the reviewed output set"
            case 1027: "missing module binding"
            case 1231: "missing key adaptation"
            default: "unimplemented capability"
            }
            #expect(error?.message.contains(reason) == true)
        }
    }

    private func source(_ f: DeviceFixture, originals: [Int]) throws -> URL {
        let folder = try f.pack("Demo", charts: [1])
        // R01。作者和原号判定依赖根下的歌表，显式列出根目录。
        let config = "name=\"Demo\"\nauthor=\"Eden Project Team\"\ninclude=[\".\"]\n"
        try Data(config.utf8).write(to: folder.appendingPathComponent("config.toml"))
        let table = folder.appendingPathComponent("rom/mod_pv_db.txt")
        let sample = try String(contentsOf: table, encoding: .utf8)
        var rows = ""
        for n in originals {
            rows += sample.replacingOccurrences(of: "pv_101", with: "pv_\(n)")
            for ref in ["rom/2d/spr_sel_pv101.farc", "rom/script/pv_101_easy.dsc", "rom/sound/song/pv_101.ogg"] {
                let path = ref.replacingOccurrences(of: "101", with: String(n))
                try FileManager.default.copyItem(at: folder.appendingPathComponent(ref),
                                                 to: folder.appendingPathComponent(path))
            }
        }
        try Data(rows.utf8).write(to: table)
        return folder
    }
}
