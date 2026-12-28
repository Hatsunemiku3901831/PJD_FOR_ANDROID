import Foundation
import Testing
@testable import PJDModKit

// 真实输入走库的完整收包、选择、应用。独立读表器只从交给游戏的结果取证。
struct AndroidModuleSamplesTests {
    @Test func sample() throws {
        guard let path = ProcessInfo.processInfo.environment["PJD_MODULE_SAMPLE"] else {
            #expect(AndroidNumbers.module.range.count == 1023 && AndroidNumbers.item.range.count == 1536)
            return
        }
        let request = try JSON.read(path)
        let base = try URL(fileURLWithPath: request["base"].text)
        let out = try URL(fileURLWithPath: request["target"].text)
        let library = try DeviceLibrary(mods: out.appendingPathComponent("library"), base: base)
        let media = out.appendingPathComponent("media")
        try FileManager.default.createDirectory(at: media, withIntermediateDirectories: true)
        let original = try digest(library.base.files.appendingPathComponent("assets.json").path)
        var mounted = [String](), ids = [String]()
        func mark(_ label: String, _ stage: String, _ start: Date) throws -> Int {
            let elapsed = Int(Date().timeIntervalSince(start) * 1000)
            let stamp: JSON = ["elapsed": .int(elapsed)]
            try stamp.save(out.appendingPathComponent(label + "-" + stage + ".json").path)
            return elapsed
        }
        func apply(_ label: String) throws {
            let listing = Date()
            let before = try library.list()["pv"]
            let preview = try mark(label, "preview", listing)
            let start = Date()
            try library.apply(mounted: mounted)
            let applied = try mark(label, "apply", start)
            let checking = Date()
            let folder = try appliedFolder(library.root)
            mounted.append(folder.lastPathComponent)
            let report = try library.list()
            let packs = try report["packs"].items
            let checked = try mark(label, "read", checking)
            #expect(try before.matches(report["pv"]))
            let selected: [JSON] = try packs.compactMap { pack in
                guard try pack["enabled"].boolean else { return nil }
                func active(_ key: String, _ column: String) throws -> JSON {
                    try .array(pack[key].items.compactMap { row in
                        guard try row["status"].text == "ok" else { return nil }
                        return try ["source": row["source"], "id": row["id"], column: row[column]]
                    })
                }
                return try ["costumes": active("costumes", "cos"), "items": active("items", "bind")]
            }
            let summary: JSON = try [
                "selection": .array(selected),
                "layer": .string(folder.lastPathComponent), "elapsed": .int(applied),
                "preview": .int(preview), "read": .int(checked),
                "scene": .int(report["pv"].pairs.filter { try $0.1["shown"].text == "3d" }.count),
                "resources": .array(packs.flatMap { try $0["resources"].items }),
                "skipped": .array(packs.flatMap { try $0["skipped"].items }),
            ]
            try summary.save(out.appendingPathComponent(label + ".json").path)
        }
        for source in try request["sources"].items {
            let name = try source["label"].text
            let url = try URL(fileURLWithPath: source["input"].text)
            if name == "x" {
                let waiting = Date(), marker = try source["ready"].text
                // 等待包含在整门计时和外层 timeout 内。连收包时会忽略的文件也要先到齐。
                while !FileManager.default.fileExists(atPath: marker) { Thread.sleep(forTimeInterval: 0.01) }
                _ = try mark(name, "wait", waiting)
                let count = try inventory(url.path).count, expected = try source["files"].integer
                try #require(count == expected, "X 传入不完整")
            }
            let start = Date()
            let response = try library.importSource(url, available: .max, media: media, imported: "test")
            let packages = try response["packs"].items
            try #require(packages.count == 1)
            let pack = packages[0]
            let intake = try pack.merging(["elapsed": .int(Int(Date().timeIntervalSince(start) * 1000))])
            try intake.save(out.appendingPathComponent(name + "-import.json").path)
            try #require(pack["result"].text == "imported")
            let id = try pack["id"].text
            ids.append(id)
            if try !pack["enabled"].boolean { try library.setEnabled(id, enabled: true) }
            try apply(name)
        }
        for id in ids { try library.setEnabled(id, enabled: false) }
        try apply("disabled")
        #expect(try digest(library.base.files.appendingPathComponent("assets.json").path) == original)
        #expect(try !inventory(library.root.path).contains { $0.lowercased().contains("/osage_play_data/") })
    }
}
