import Foundation
import Testing
@testable import PJDModKit
@testable import PJDKit

struct DeviceMovieTests {
    private let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    private let sps = Data([0x67, 0x4d, 0x00, 0x1e, 0xf4, 0x21, 0x32])
    private var source: URL { root.appendingPathComponent("source") }
    private var ftyp: Data { box("ftyp", Data("isom".utf8) + big(0)) }

    @Test func vp9ClusterAfterThirtySeconds() throws {
        defer { try? FileManager.default.removeItem(at: root) }
        let bytes = try convert(vp9(), ["codec": .string("vp9"), "width": .int(320), "height": .int(180),
                                       "frames": .int(4), "milliseconds": .int(40001)])
        #expect(bytes.count == 586)
        #expect(sha256(bytes) == "5d705683eefc032a9b8ffc77f5e24469075e8ca122e02c63aeabf1989f69e929")
    }

    @Test func h264At25FramesPerSecond() throws {
        defer { try? FileManager.default.removeItem(at: root) }
        let bytes = try convert(h264(), ["codec": .string("h264"), "width": .int(64), "height": .int(64),
                                        "frames": .int(3), "milliseconds": .int(120)])
        #expect(bytes.count == 775)
        #expect(sha256(bytes) == "bb25d3ba6a51444c92f131694e4e8a6fae8e996061cd632e820b86c3e78135fb")
    }

    @Test func copiesMP4WithAudio() throws {
        defer { try? FileManager.default.removeItem(at: root) }
        let original = mp4()
        let bytes = try convert(original, ["codec": .string("h264"), "width": .int(64), "height": .int(64),
                                           "frames": .int(3), "milliseconds": .int(119)])
        #expect(bytes == original)
    }

    @Test func refusedMoviesLeaveNoFile() throws {
        defer { try? FileManager.default.removeItem(at: root) }
        let extended = ftyp + big(1) + Data("moov".utf8)
        let cases: [(Data, String)] = [
            (vp9(codec: "VP80"), "画面编码是 VP80，只能放 VP9 和 H.264"),
            (vp9(first: 0x92), "VP9 只能放 profile 0"),
            (vp9(width: 160), "画面是 160×180，大小放不了"),
            (vp9(first: 0x86), "画面的写法不认识"),
            (h264(first: 0x41), "画面的写法不认识"),
            (vp9(denominator: 0), "画面的写法不认识"),
            (vp9(second: 0x8000_0000_0000_0000), "画面的写法不认识"),
            (vp9().dropLast(), "文件不完整"),
            (mp4(subtitles: true), "带着字幕或别的轨"),
            (extended + big(0x8000_0000, 0), "文件不完整"),
            (extended + big(0x8000_0000, 8), "文件不完整"),
        ]
        for (index, (bytes, message)) in cases.enumerated() {
            let out = root.appendingPathComponent(String(index))
            try bytes.writeFile(source)
            let error = #expect(throws: ModKitError.self) { try deviceMovie(source, to: out) }
            #expect(error?.message == message)
            #expect(!FileManager.default.fileExists(atPath: out.path))
        }
    }

    @Test func cancelMovieWrites() throws {
        let fm = FileManager.default, root = self.root
        defer { try? fm.removeItem(at: root) }
        let large = mp4() + box("free", Data(count: 3 << 20))
        let frame = Data.words([3 << 20, 40000, 0]) + Data(repeating: 0x86, count: 3 << 20)
        let movies = [large, vp9() + chunk("@SFV", frame), h264()]
        for (index, bytes) in movies.enumerated() {
            try bytes.writeFile(source)
            let old = Data("上次的影片".utf8)
            for exists in [false, true] {
                let out = root.appendingPathComponent("movie-\(index)-\(exists)")
                if exists { try old.write(to: out) }
                let before = Set(try fm.contentsOfDirectory(atPath: root.path))
                // 只在暂存文件已经写了一部分时取消。入口和检查格式时一律继续。
                try cancel(out) {
                    guard let files = try? fm.contentsOfDirectory(atPath: root.path),
                          let temp = files.first(where: { !before.contains($0) }),
                          let attrs = try? fm.attributesOfItem(atPath: root.appendingPathComponent(temp).path),
                          let count = attrs[.size] as? Int else { return false }
                    return index == 2 ? (1..<775).contains(count) : ((1 << 20)..<(3 << 20)).contains(count)
                }
                #expect(try Set(fm.contentsOfDirectory(atPath: root.path)) == before)
                if exists { #expect(try Data(contentsOf: out) == old) }
                #expect(try Data(contentsOf: source) == bytes)
            }
        }
        // 再次发起同样的请求必须能正常完成，跨过多个写入块的原 MP4 也要逐字一致。
        let bytes = try convert(large, ["codec": .string("h264"), "width": .int(64), "height": .int(64),
                                        "frames": .int(3), "milliseconds": .int(119)])
        #expect(bytes == large)
        let out = root.appendingPathComponent("out"), sentinel = Data("原件".utf8)
        try sentinel.write(to: out)
        #expect(throws: (any Error).self) { try deviceMovie(source, to: out) }
        #expect(try Data(contentsOf: out) == sentinel)
    }

    @Test func cancelMovieParsing() throws {
        let fm = FileManager.default, root = self.root
        defer { try? fm.removeItem(at: root) }
        let out = root.appendingPathComponent("movie")
        let padding = Array(repeating: chunk("@SFA", Data()), count: 2048)
        for bytes in [mp4() + Data(Array(repeating: box("free", Data()), count: 2048).joined()),
                      vp9() + Data(padding.joined()), h264() + Data(padding.joined())] {
            try bytes.writeFile(source)
            var polls = 0
            try cancel(out) {
                polls += 1
                return polls >= 4 && (try? fm.contentsOfDirectory(atPath: root.path)) == ["source"]
            }
            #expect(try fm.contentsOfDirectory(atPath: root.path) == ["source"])
        }
        // 填充单元不进 MP4。下一单元的 00 00 01 分两种方式横跨扫描窗口，输出应与原样本逐字相同。
        for gap in [4, 5] {
            let movie = h264(padding: (1 << 20) - gap)
            let bytes = try convert(movie, ["codec": .string("h264"), "width": .int(64), "height": .int(64),
                                            "frames": .int(3), "milliseconds": .int(120)])
            #expect(sha256(bytes) == "bb25d3ba6a51444c92f131694e4e8a6fae8e996061cd632e820b86c3e78135fb")
        }
    }

    @Test func cancelMovieBackground() throws {
        let f = try DeviceFixture()
        let folder = try f.pack("movie", charts: [1])
        let movie = mp4() + box("free", Data(count: 3 << 20))
        try movie.writeFile(folder.appendingPathComponent("rom/movie/pv_101.mp4"))
        let song = try #require(discoverSongs(folder, device: true).first)
        let files = try DevicePackFiles(folder, config: song.config, roots: song.roots)
        let out = f.root.appendingPathComponent("background"), fm = FileManager.default
        let work = AndroidWork(cancelled: {
            guard let name = try? fm.contentsOfDirectory(atPath: out.path).first,
                  let attrs = try? fm.attributesOfItem(atPath: out.appendingPathComponent(name).path),
                  let size = attrs[.size] as? Int else { return false }
            return size > 0 && size < movie.count
        })
        // 影片本身没坏，取消不能被当成换用封面的理由。
        let error = #expect(throws: ModKitError.self) {
            try work.run { try deviceBackground(song, files: files, out: out) }
        }
        #expect(work.stopped)
        #expect(error?.message == "已取消")
        #expect(try fm.contentsOfDirectory(atPath: out.path).isEmpty)
    }

    private func cancel(_ out: URL, when stop: @escaping () -> Bool) throws {
        let request: JSON = ["source": .string(source.path), "out": .string(out.path)]
        var requested: TimeInterval?
        let work = AndroidWork(cancelled: {
            guard stop() else { return false }
            requested = ProcessInfo.processInfo.systemUptime
            return true
        })
        let reply = try androidResponse("device-movie", request.canonical(), work: work)
        let elapsed = ProcessInfo.processInfo.systemUptime
        #expect(String(decoding: reply, as: UTF8.self) == #"{"error":{"code":"cancelled","message":"已取消"}}"#)
        #expect(requested != nil)
        if let start = requested { #expect(elapsed - start < 2) }
    }

    private func convert(_ bytes: Data, _ expected: JSON) throws -> Data {
        let out = root.appendingPathComponent("out")
        try bytes.writeFile(source)
        let result = try deviceMovie(source, to: out)
        #expect(try result.canonical() == expected.canonical())
        return try Data(contentsOf: out)
    }

    private func big(_ numbers: Int...) -> Data {
        Data.words(numbers.map { Int(UInt32($0).byteSwapped) })
    }

    private func chunk(_ tag: String, _ body: Data) -> Data {
        let head = Data(tag.utf8) + big(24 + body.count) + Data([0, 24]) + Data(count: 10)
        return head + big(2500, 0, 0) + body
    }

    func vp9(codec: String = "VP90", first: UInt8 = 0x82, width: Int = 320,
                     denominator: Int = 1000, second: UInt64 = 20000) -> Data {
        let header = Data("DKIF".utf8) + Data([0, 0, 32, 0]) + Data(codec.utf8)
            + Data.words([width | 180 << 16, denominator, 1, 4, 0])
        func frame(_ at: UInt64, _ bytes: [UInt8]) -> Data {
            Data.words([bytes.count]) + withUnsafeBytes(of: at.littleEndian) { Data($0) } + Data(bytes)
        }
        var movie = chunk("CRID", Data()) + chunk("@SFV", header + frame(0, [first, 0x49, 0x83, 0x42]))
        movie += chunk("@SFV", frame(second, [0x86, 1]))
        movie += chunk("@SFV", frame(30000, [0x86, 2]))
        movie += chunk("@SFV", frame(30001, [0x86, 3]))
        return movie
    }

    func h264(first: UInt8 = 0x65, padding: Int = 0) -> Data {
        let start = Data([0, 0, 0, 1])
        var parameters = start + sps + start + Data([0x68, 0xce, 0x38, 0x80])
        if padding > 0 { parameters += start + Data([0x0c]) + Data(repeating: 0xff, count: padding) + Data([0x80]) }
        var movie = chunk("CRID", Data()) + chunk("@SFV", parameters + start + Data([first, 0x88, 0x84, 0x20]))
        movie += chunk("@SFV", start + Data([0x41, 0x9a, 0x29]))
        movie += chunk("@SFV", start + Data([0x01, 0x9e, 0x45]))
        return movie
    }

    private func box(_ name: String, _ body: Data) -> Data {
        big(body.count + 8) + Data(name.utf8) + body
    }

    func sound(_ type: UInt8, expanded: Bool = false) -> Data {
        func descriptor(_ tag: UInt8, _ body: Data) -> Data {
            let count = UInt8(body.count)
            return Data(expanded ? [tag, 0x80, 0x80, 0x80, count] : [tag, count]) + body
        }
        let audio = Data([type, 0x15]) + Data(count: 11) + descriptor(5, Data([0x12, 0x10]))
        let flags = expanded ? Data([0xe0, 0, 2, 2, 97, 98, 0, 3]) : Data([0])
        let body = Data([0, 1]) + flags + descriptor(4, audio) + descriptor(6, Data([2]))
        let entry = big(0, 1, 0, 0, 0x0002_0010, 0, 44100 << 16)
        return entry + box("esds", big(0) + descriptor(3, body))
    }

    private static let aac = DeviceMovieTests().sound(0x40)
    private static let both = DeviceMovieTests().big(0, 2, 1, 1, 1, 2, 1, 2)

    func mp4(subtitles: Bool = false, sound: Data? = Self.aac, composition: UInt8? = nil,
             secondAudio: Data? = nil, secondSPS: Data? = nil, firstSPS: Data? = nil, stsc: Data? = Self.both) -> Data {
        func track(_ kind: String, _ entry: Data, _ times: Data = Data(), second: Data? = nil) -> Data {
            let hdlr = box("hdlr", big(0, 0) + Data(kind.utf8))
            let mdhd = box("mdhd", big(0x0100_0000, 0, 0, 0, 0, 12800))
            let entries = box("stsd", big(0, second == nil ? 1 : 2) + entry + (second ?? Data()))
            let chunks = second == nil ? Data() : stsc.map { box("stsc", $0) } ?? Data()
            let stbl = box("stbl", entries + times + chunks)
            return box("trak", box("mdia", mdhd + hdlr + box("minf", stbl)))
        }
        func video(_ data: Data) -> Data {
            let avcC = box("avcC", Data([1, 0x4d, 0, 0x1e, 255, 225, 0, UInt8(data.count)]) + data)
            return box("avc1", Data(count: 78) + avcC)
        }
        var times = box("stts", big(0, 2, 2, 512, 1, 500))
        if let composition { times += box("ctts", big(Int(composition) << 24, 1, 3, 0)) }
        var tracks = track("vide", video(firstSPS ?? sps), times, second: secondSPS.map(video))
        if let sound {
            tracks += track("soun", box("mp4a", sound), second: secondAudio.map { box("mp4a", $0) })
        }
        if subtitles { tracks += track("text", box("text", Data())) }
        return ftyp + box("moov", tracks)
    }
}
