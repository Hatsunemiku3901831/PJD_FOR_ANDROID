import Foundation
import Testing
@testable import PJDModKit

final class AndroidOriginalTests {
    private let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    private var source: URL { root.appendingPathComponent("input") }
    private var staged: URL { root.appendingPathComponent("staged") }
    deinit { try? FileManager.default.removeItem(at: root) }

    @Test func keepsUnknownAndSkipsNested() throws {
        let kept = ["config.toml", "rom/script/abc.dsc", "b/old.xyz", "inside2/look.txt"]
        let ignored = ["addon.dll", "rom/logs/a.txt", "photo_print/a", "osage_play_data/test"]
        let nested = ["inside/config.toml", "inside/rom/data"]
        for name in kept + ignored + nested {
            try Data("abc".utf8).writeFile(source.appendingPathComponent(name))
        }
        let children = [source.appendingPathComponent("inside")]
        let copy = try AndroidOriginals(folder: source, into: staged, skipChildren: children)
        #expect(try inventory(staged.path) == kept.sorted())
        #expect(try inventory(source.path) == (kept + ignored + nested).sorted())
        #expect(copy.bytes == 12)
        #expect(copy.omitted.sorted() == ignored.sorted())
        for path in kept {
            #expect(try copy.files[path]["bytes"].integer == 3)
            #expect(try copy.files[path]["sha256"].text == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")
        }
        let moved = try AndroidOriginals(folder: source, into: root.appendingPathComponent("moved"),
                                        skipChildren: children, move: true)
        #expect(moved.hash == copy.hash)
        #expect(try inventory(source.path) == (ignored + nested).sorted())
    }

    @Test func streamingAndCancellation() throws {
        let size = (2 << 20) + 39
        let input = source.appendingPathComponent("big.bin")
        try Data(count: size).writeFile(input)
        var progress = [Int]()
        let copy = try AndroidOriginals(folder: source, into: staged, skipChildren: []) { progress.append($0) }
        #expect(copy.bytes == size)
        #expect(progress.count >= 3)
        #expect(progress == progress.sorted())
        #expect(progress.last == size)
        #expect(try copy.files["big.bin"]["sha256"].text == digest(input.path))
        let stop = root.appendingPathComponent("stop")
        var count = 0
        let error = #expect(throws: ModKitError.self) {
            try AndroidWork(cancelled: { count > 0 }).run {
                try AndroidOriginals(folder: self.source, into: stop, skipChildren: []) { count = $0 }
            }
        }
        #expect(error?.message == "已取消")
        #expect(count > 0 && count < size)
        #expect(try record(input.path)["bytes"].integer == size)
    }

    @Test func moviesAndSpace() throws {
        // P03-VIDEO。10 + max(100,90) + max(80,120)，不能只比较总大小。
        var total = AndroidBudget()
        try total.include(["bytes": .int(10)])
        try total.include(["originalBytes": .int(100), "bytes": .int(90)])
        try total.include(["originalBytes": .int(80), "bytes": .int(120)])
        #expect(total.bytes == 230 && total.extra == 40)
        #expect(throws: ModKitError.self) { try checkCapacity(total.bytes, 229) }
        try checkCapacity(total.bytes, 230)
        let small = usm(padding: 0), large = usm(padding: 2048)
        let mp4 = DeviceMovieTests().mp4(), broken = Data("not a movie".utf8)
        let files = [("small.USM", small), ("big.usm", large), ("a.mp4", mp4), ("bad.usm", broken)]
        for (name, data) in files { try data.writeFile(source.appendingPathComponent(name)) }
        let copy = try AndroidOriginals(folder: source, into: staged, skipChildren: [])
        #expect(try inventory(staged.path) == files.map(\.0).sorted())
        let made = try Data(contentsOf: staged.appendingPathComponent("small.USM"))
        #expect(made.starts(with: [0x1a, 0x45, 0xdf, 0xa3]))
        #expect(made.count > small.count && made.count < large.count)
        #expect(copy.bytes == made.count + large.count + mp4.count + broken.count)
        for (name, data) in files {
            let row = try copy.files[name]
            let output = try Data(contentsOf: staged.appendingPathComponent(name))
            #expect(try Data(contentsOf: source.appendingPathComponent(name)) == data)
            #expect(try row["originalBytes"].integer == data.count)
            #expect(try row["originalSha256"].text == sha256(data))
            #expect(try row["bytes"].integer == output.count)
            #expect(try row["sha256"].text == sha256(output))
            if name == "bad.usm" {
                #expect(output == broken)
                #expect(try row["movieError"].text.contains("不是 USM 或 MP4"))
                #expect(row.get("movie") == nil)
            } else {
                #expect(try row["movie"]["codec"].text == (name == "a.mp4" ? "h264" : "vp9"))
                #expect(output == (name == "a.mp4" ? mp4 : made))
            }
        }
    }

    // 两帧自制 VP9。改变无关块长度可独立核对原件和成品各自较大的情况。
    private func usm(padding: Int) -> Data {
        func chunk(_ id: String, _ payload: Data) -> Data {
            let size = UInt32(24 + payload.count).bigEndian
            return Data(id.utf8) + Data.words([Int(size)]) + Data([0, 24]) + Data(count: 22) + payload
        }
        let header = Data("DKIF".utf8) + Data([0, 0, 32, 0]) + Data("VP90".utf8)
            + Data.words([320 | 180 << 16, 1000, 1, 2, 0])
        return chunk("CRID", Data(count: padding))
            + chunk("@SFV", header + Data.words([1, 0, 0]) + Data([0x82]))
            + chunk("@SFV", Data.words([1, 40, 0]) + Data([0x86]))
    }
}
