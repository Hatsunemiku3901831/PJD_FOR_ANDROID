import Foundation
import Testing
@testable import PJDModKit

struct AndroidSceneRangeTests {
    @Test func setRange() throws {
        let sample = try SceneFixture("setRange")
        try sample.stages()
        let source = try inspectedPack(sample.folder)
        let library = sample.f.library
        let facts = try SceneFacts(library.base.files, library.catalog.facts())
        let song = SceneSong(id: "range", original: 101, slot: 983, rows: [:], dropped: ["field.01.stage": "STGPV101"],
                             field: [:], movie: false, movieOnly: false, charts: [
                                ("script/pv_101_easy.dsc", "rom/script/pv_983_easy.dsc"),
                             ], lyricEdits: [:], hasScene: true)
        var limits: [JSON] = []
        for number in [10000, 65535, 65536] {
            let out = sample.f.root.appendingPathComponent("sets-\(number)")
            let converted = try convertScenes(source.files, songs: [song], facts: facts, taken: limits, out: out,
                                              step: { _, _, _, _ in })
            let refused = try converted.part["songs"]["range"]["refused"]
            if number == 65536 {
                try #require(refused.truth, "超出 16 位的模型组必须拒绝")
                #expect(try refused.text.contains("模型组") && refused.text.contains("65535"))
            } else {
                #expect(!refused.truth)
                #expect(try converted.rows["assets"]["set:STGPVQ00"]["set"].items[0].integer == number)
                let occupied: JSON = ["sets": .array([.int(10000), .int(number == 10000 ? 65535 : 65536)]),
                                      "codes": .array([.int(0), .int(0)]),
                                      "textures": .array([.int(200000), .int(200000)])]
                limits = [occupied]
            }
        }
    }
}
