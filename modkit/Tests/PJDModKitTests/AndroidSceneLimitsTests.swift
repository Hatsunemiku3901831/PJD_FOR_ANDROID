import Foundation
import Testing
@testable import PJDModKit

struct AndroidSceneLimitsTests {
    @Test func adjustable() throws {
        for name in ["bytes", "stages", "auths"] {
            let pack = try SceneFixture(name)
            if name == "bytes" {
                try pack.motions()
                pack.songs(["motion.01=PV101_TURN"])
            } else {
                pack.field(["field.01.stage=STG_OFFICIAL"])
                if name == "stages" {
                    try pack.film()
                    pack.field(["field.02.stage=STG_SECOND"])
                } else {
                    pack.field(["field.01.light=LIGHT_ONE", "field.02.light=LIGHT_TWO", "field.03.light=LIGHT_ONE"])
                }
            }
            let incoming = try pack.receive()
            let path = try pack.f.mods.appendingPathComponent("Packs/\(incoming["id"].text)/pack.json")
            let original = try Data(contentsOf: path)
            let label = name == "auths" ? "auth3d" : name
            var library = pack.f.library
            library.sceneLimits = try SceneLimits(.object([(label, .int(1))]))
            try pack.verify(library, name == "stages" ? "movie" : "cover", note: "超过")
            let first = try Data(contentsOf: appliedFolder(library.root).appendingPathComponent("tables/roster.tsv"))
            library.sceneLimits = try SceneLimits(name == "bytes" ? [:] : .object([(label, .int(2))]))
            #expect(try library.list()["pending"].boolean)
            try pack.verify(library, "3d", index: 1)
            #expect(try Data(contentsOf: path) == original)
            #expect(try Data(contentsOf: appliedFolder(library.root).appendingPathComponent("tables/roster.tsv")) == first)
        }
    }

    @Test func brokenLimit() throws {
        let pack = try SceneFixture("brokenLimit")
        pack.songs(["field.01.stage=STG_OFFICIAL", "movie_surface=FRONT"])
        try pack.put("movie/pv_101.usm", Data(count: 50))
        let incoming = try pack.receive()
        let id = try incoming["songs"].items[0]["id"].text
        var library = pack.f.library
        for i in 0...1 {
            library.sceneLimits = try SceneLimits(["stages": .int(i)])
            try pack.verify(library, i == 0 ? "cover" : "3d", index: i)
            let notes = try library.list()["pv"][id]["notes"].strings
            let message = notes.joined()
            #expect(message.contains("影片"))
            #expect(message.contains("仍播放 3D") == (i == 1))
            #expect(message.contains("超过 0 个") == (i == 0))
        }
    }

    @Test func invalid() throws {
        for limits: JSON in [["bytes": .int(-1)], ["stages": .string("37")], ["auth3d": .bool(true)]] {
            #expect(throws: ModKitError.self) { try SceneLimits(limits) }
        }
    }
}
