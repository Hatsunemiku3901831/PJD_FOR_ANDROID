import Foundation
import Testing
@testable import PJDModKit

extension AndroidMovieTests {
    private var sameSize: Data { Data([0x67, 0x4d, 0, 0x1f, 0xf4, 0x21, 0x32]) }
    private var wide: Data { Data([0x67, 0x4d, 0, 0x1e, 0xf4, 0x10, 0x4c, 0x80]) }
    private var tall: Data { Data([0x67, 0x4d, 0, 0x1e, 0xf4, 0x20, 0x8c, 0x80]) }

    // 无块表、只引用第一项、第二条不完整，均要核查两份描述。
    private var chunkTables: [Data?] {
        [nil, Data.words([0, 1, 1, 1, 1].map { Int(UInt32($0).bigEndian) }),
         Data.words([0, 2, 1, 1, 1, 2].map { Int(UInt32($0).bigEndian) })]
    }

    var descriptionFailures: [(Data, String)] {
        let hd = Data([0x67, 0x4d, 0, 0x1e, 0xf4, 3, 0xc0, 0x11, 0x3f, 0x2a])
        let near = Data([0x67, 0x4d, 0, 0x1e, 0xf4, 3, 0xc0, 0x11, 0x3d, 0xca, 0x80])
        let square = Data([0x67, 0x4d, 0, 0x1e, 0xf4, 2, 0xd0, 0x11, 0x3f, 0x2a])
        let bad = "画面的写法不认识"
        var rows = [(media.mp4(secondSPS: tall, firstSPS: wide), bad),
                    (media.mp4(secondSPS: wide), bad),
                    (media.mp4(secondSPS: near, firstSPS: hd), bad),
                    (media.mp4(secondSPS: square, firstSPS: hd), bad)]
        for table in chunkTables {
            rows.append((media.mp4(secondAudio: media.sound(0x6b), stsc: table), "影片的声音不是 AAC"))
            rows.append((media.mp4(secondSPS: wide, stsc: table), bad))
        }
        for (from, to, reason) in [("avc1", "hvc1", "画面编码是 hvc1，MP4 里只能放 H.264"),
                                   ("mp4a", "alac", "音轨只能有一条 AAC")] {
            var bytes = media.mp4(secondAudio: media.sound(0x40), secondSPS: sameSize)
            let second = bytes.range(of: Data(from.utf8), options: .backwards)!
            bytes.replaceSubrange(second, with: to.utf8)
            rows.append((bytes, reason))
        }
        for count: UInt8 in [0, 2] {
            var bytes = media.mp4()
            let index = bytes.range(of: Data("stsd".utf8))!.upperBound + 7
            bytes[index] = count
            rows.append((bytes, "文件不完整"))
        }
        return rows
    }

    @Test func descriptions() throws {
        let f = try DeviceFixture()
        let inputs = chunkTables.map { media.mp4(secondAudio: media.sound(0x40), secondSPS: sameSize, stsc: $0) }
        for (index, bytes) in inputs.enumerated() {
            let source = f.root.appendingPathComponent("in"), out = f.root.appendingPathComponent("\(index).mp4")
            try bytes.write(to: source)
            let info = try deviceMovie(source, to: out)
            let expected: JSON = ["codec": .string("h264"), "width": .int(64), "height": .int(64),
                                  "frames": .int(3), "milliseconds": .int(119)]
            #expect(try info.matches(expected))
            #expect(try Data(contentsOf: out) == bytes)
            #expect(try Data(contentsOf: source) == bytes)
        }
        try refuse(descriptionFailures)
    }

    @Test func descriptionLimits() throws {
        func limits(_ width: Int, _ height: Int, _ pixels: Int) -> JSON {
            ["h264": ["width": .int(width), "height": .int(height), "pixelsPerSecond": .int(pixels)]]
        }
        let reason = "画面的写法不认识"
        try checkLimits(media.mp4(secondSPS: tall, firstSPS: wide), [
            (limits(128, 128, 206413), reason), (limits(128, 128, 206412), reason),
            (limits(64, 128, 206413), reason), (limits(128, 64, 206413), reason),
        ])
        let exact = limits(64, 64, 103207), lower = limits(64, 64, 103206)
        try checkLimits(media.mp4(secondSPS: sameSize), [
            (exact, nil), (lower, "影片是 64×64，这台手机放不动"), (exact, nil),
        ])
    }

    @Test func oldMovies() throws {
        let exact: JSON = ["movieBytes": .int(586)]
        try checkLimits(media.vp9(), [(exact, nil), (["movieBytes": .int(585)], "影片有 586 字节，超过 585 字节"),
                                      (exact, nil)], legacy: true)

        // 旧内核曾把 MP3 当 AAC 原样拷贝。旧索引的输入、成品摘要与实物仍须逐一吻合。
        let f = try DeviceFixture(), folder = try f.pack("旧包", charts: [1])
        let bytes = media.mp4(sound: media.sound(0x6b))
        try bytes.writeFile(folder.appendingPathComponent(sourcePath))
        let pack = try voiceIntake(f, folder), id = try pack["id"].text
        let original = f.mods.appendingPathComponent("Packs/\(id)/pack.json")
        let files = f.mods.appendingPathComponent("files")
        let base = try files.appendingPathComponent(pack["input"].text)
        let now = try JSON.read(base.appendingPathComponent("index.json").path)
        let info: JSON = ["codec": .string("h264"), "width": .int(64), "height": .int(64),
                          "frames": .int(3), "milliseconds": .int(119)]
        let fields = try now[sourcePath].pairs.filter { $0.0 != "movieError" }
        let index = try now.merging([sourcePath: .object(fields + [("movie", info)])])
        let hash = try fingerprint(index), prior = files.appendingPathComponent(hash)
        try FileManager.default.moveItem(at: base, to: prior)
        try index.save(prior.appendingPathComponent("index.json").path)
        let metadata = try legacyPack(original).merging(["input": .string(hash),
            "inputs": ["hashes": .strings([hash]), "accepted": .int(1)]])
        try metadata.withRecordDigest().save(original.path)
        let before = try voiceRow(f.library, id)
        let song = try before["id"].text
        #expect(try f.library.list()["pv"][song]["shown"].text == "movie")
        #expect(try digest(prior.appendingPathComponent("data/" + sourcePath).path) == sha256(bytes))
        let updated = try voiceIntake(f, folder)
        #expect(try updated["result"].text == "updated")
        #expect(try updated["input"].text == pack["input"].text)
        #expect(try updated["input"].text != hash)
        let stored = try JSON.read(base.appendingPathComponent("index.json").path)[sourcePath]
        #expect(stored.get("movie") == nil)
        #expect(try stored["movieError"].text == "影片的声音不是 AAC")
        try f.library.apply(mounted: [])
        #expect(try f.library.list()["pv"][song]["shown"].text == "cover")
        let after = try voiceRow(f.library, id)
        for key in ["id", "slot", "revision"] { #expect(try before[key].matches(after[key])) }
    }

    func legacyPack(_ file: URL) throws -> JSON {
        let pack = try JSON.readRecord(file.path)
        let songs = try pack["songs"].items.map { row -> JSON in
            let fields = try row.pairs.filter { !["moviePaths", "movieStock"].contains($0.0) }
            let pv = try row["pv"].merging(["base": .string("movie"), "movie": .strings([])])
            return try JSON.object(fields).merging(["pv": pv])
        }
        return try JSON.object(pack.pairs.filter { $0.0 != "movies" }).merging(["songs": .array(songs)])
    }
}
