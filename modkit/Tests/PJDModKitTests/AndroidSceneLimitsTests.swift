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

        // 日版编号重写后只压一份模型，贴图直接沿用压好的成员。以实际挂载件为准。
        func model() throws -> SceneFixture {
            let pack = try SceneFixture("modelSize")
            try pack.stages()
            pack.field(["field.01.stage=STGPV101"])
            return pack
        }
        let pack = try model()
        _ = try pack.receive()
        let library = pack.f.library
        try library.apply(mounted: [])
        let folder = try appliedFolder(library.root)
        let map = try String(contentsOf: folder.appendingPathComponent("files.map"), encoding: .utf8)
        let paths = map.split(separator: "\n").map { $0.split(separator: "\t") }
            .filter { $0[0].contains("/objset/") && $0[0].hasSuffix(".farc") }
        let row = try #require(paths.count == 1 ? paths.first : nil)
        let blob = try Data(contentsOf: folder.appendingPathComponent(String(row[1])))
        let size = blob.count
        let object = try DeviceArchive(blob)
        let members = try object.names.indices.map { index in
            (object.names[index], [try index == 0 ? object.data(index) : object.stored(index).packed])
        }
        let stored = [1: object.stored(1).size]
        let exact = try archiveSize(members, compressed: true, stored: stored, upperBound: false)
        let bound = try archiveSize(members, compressed: true, stored: stored, upperBound: true)
        #expect(exact == size && bound > size + 1)
        // 用空库分别预览，避免重用上次应用的模型实物。
        for limit in [size, size - 1, size + 1] {
            let sample = try model()
            let id = try sample.receive()["songs"].items[0]["id"].text
            var library = sample.f.library
            library.sceneLimits = try SceneLimits(["bytes": .int(limit)])
            let before = try library.list()["pv"][id]
            #expect(try before["shown"].text == (limit < size ? "cover" : "3d"))
            let wanted = limit < size ? ["素材有 \(size) 字节，超过 \(limit) 字节"] : []
            #expect(try before["notes"].strings.filter { $0.contains("字节") } == wanted)
            try library.apply(mounted: [])
            #expect(try library.list()["pv"][id].matches(before))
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
        // 空成员、不可压缩数据、跨输出缓冲区的分段数据。
        var state: UInt32 = 12345
        let noise = Data((0..<(300 * 1024)).map { _ -> UInt8 in
            state = state &* 1664525 &+ 1013904223
            return UInt8(state >> 24)
        })
        for parts in [[Data()], [noise], [Data(), noise, noise, Data(count: 1000)]] {
            let member = [("sample.bin", parts)]
            let bound = try archiveSize(member, compressed: true, stored: [:], upperBound: true)
            let actual = try archiveSize(member, compressed: true, stored: [:], upperBound: false)
            #expect(actual <= bound)
        }
        for limits: JSON in [["bytes": .int(-1)], ["stages": .string("37")], ["auth3d": .bool(true)]] {
            #expect(throws: ModKitError.self) { try SceneLimits(limits) }
        }
    }
}
