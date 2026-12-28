import Foundation
import Testing
@testable import PJDModKit
@testable import PJDKit

struct AndroidMovieTests {
    let media = DeviceMovieTests()
    let sourcePath = "rom/movie/pv_101.usm"
    private let destination = "rom_switch/rom/movie/pv_983.mp4"

    @Test func mp4Tracks() throws {
        let f = try DeviceFixture()
        let same = Data([0x67, 0x4d, 0x00, 0x1e, 0xf4, 0x21, 0x32])
        let good = [media.mp4(sound: nil), media.mp4(sound: media.sound(0x40)),
                    media.mp4(secondAudio: media.sound(0x40, expanded: true), secondSPS: same),
                    media.mp4(sound: media.sound(0x40, expanded: true), composition: 0)]
        for (i, bytes) in good.enumerated() {
            let source = f.root.appendingPathComponent("in"), out = f.root.appendingPathComponent("\(i).mp4")
            try bytes.write(to: source)
            let info = try deviceMovie(source, to: out)
            #expect(try info["frames"].integer == 3)
            #expect(try info["milliseconds"].integer == 119)
            #expect(try Data(contentsOf: out) == bytes)
        }
    }

    // 沿用两段时间的 MP4。只替换视频时间基和 stts 的两对帧数、时长。
    private func timed(_ count: UInt32, _ delta: UInt32, _ scale: UInt32,
                       _ last: (UInt32, UInt32) = (1, 500)) -> Data {
        var bytes = media.mp4()
        let header = bytes.range(of: Data("mdhd".utf8))!.upperBound
        let table = bytes.range(of: Data("stts".utf8))!.upperBound
        bytes.put(header + 20, [Int(scale.bigEndian)])
        bytes.put(table + 8, [count, delta, last.0, last.1].map { Int($0.bigEndian) })
        return bytes
    }

    @Test func longClock() throws {
        let f = try DeviceFixture(), source = f.root.appendingPathComponent("in")
        // 先乘千会溢出、先乘百会溢出、总时钟和应答毫秒都恰好达到最大值。
        let cases = [(timed(100_000_000, 100_000_000, 12800), 100_000_001, 781_250_000_000_039),
                     (timed(1_000_000, 100_000_000, 1), 1_000_001, 100_000_000_000_500_000),
                     (timed(.max, .max, 2000, (2, .max)), 4_294_967_297, Int.max)]
        let charts: JSON = ["easy": ["end_ticks": .int(160000), "movie_ticks": .array([.int(10000)])]]
        for (index, entry) in cases.enumerated() {
            let (bytes, frames, milliseconds) = entry
            let out = f.root.appendingPathComponent("\(index).mp4")
            try bytes.write(to: source)
            let info = try deviceMovie(source, to: out)
            #expect(try info["frames"].integer == frames)
            try #require(info["milliseconds"].integer == milliseconds)
            #expect(try movieNotes(charts, info) == ["影片不是 16:9，会被拉宽"])
            #expect(try Data(contentsOf: out) == bytes)
            #expect(try Data(contentsOf: source) == bytes)
        }
        try checkLimits(cases[1].0, [([:], nil)])
    }

    private var badMP4: [(Data, String)] {
        var mov = media.mp4()
        mov.replaceSubrange(8..<12, with: "qt  ".utf8)
        var overrun = media.sound(0x40)
        overrun[28 + 8 + 4 + 1] = 0x7f
        var nested = media.sound(0x40)
        nested[61] = 3 // 04 内的 05 声明三字节，实际只有两字节，不能越过 04 读取后面的 06。
        return [
            (media.mp4(sound: media.sound(0x6b, expanded: true)), "影片的声音不是 AAC"),
            (media.mp4(sound: media.sound(0x69)), "影片的声音不是 AAC"),
            (media.mp4(secondAudio: media.sound(0x6b)), "影片的声音不是 AAC"),
            (media.mp4(secondSPS: Data([0x67, 0x6e, 0, 0x1e, 0xf4, 0x21, 0x32])),
             "H.264 的档次不对，只能放 Baseline、Main、High"),
            (mov, "影片其实是 MOV"),
            (media.mp4(composition: 1), "影片的时间写法放不了"),
            (media.mp4(sound: Data()), "文件不完整"),
            (media.mp4(sound: Data(count: 28)), "文件不完整"),
            (media.mp4(sound: media.sound(0x40).dropLast()), "文件不完整"),
            (media.mp4(sound: overrun), "文件不完整"),
            (media.mp4(sound: nested), "文件不完整"),
            (timed(100_000_000, 100_000_000, 1), "文件不完整"),
            (timed(.max, .max, .max, (3, .max)), "文件不完整"),
        ]
    }

    private var badUSM: [(Data, String)] {
        var mpeg = media.h264()
        mpeg.replaceSubrange(64..<69, with: [0, 0, 1, 0xb3, 0x2d])
        var later = media.vp9()
        later[156] = 0x92
        return [(media.vp9(width: 321), "画面是 321×180，大小放不了"),
                (later, "VP9 只能放 profile 0"),
                (mpeg, "画面编码是 MPEG-1，只能放 VP9 和 H.264")]
    }

    @Test func unsafeMP4() throws { try refuse(badMP4) }
    @Test func unsafeUSM() throws { try refuse(badUSM) }

    func refuse(_ cases: [(Data, String)]) throws {
        let f = try DeviceFixture()
        let source = f.root.appendingPathComponent("in")
        for (index, item) in cases.enumerated() {
            let (bytes, message) = item
            let out = f.root.appendingPathComponent("bad-\(index).mp4")
            try bytes.write(to: source)
            let problem = #expect(throws: ModKitError.self) { try deviceMovie(source, to: out) }
            #expect(problem?.message == message)
            #expect(!exists(out))
            #expect(try Data(contentsOf: source) == bytes)
        }
    }

    @Test func timestamps() throws {
        let f = try DeviceFixture()
        let source = f.root.appendingPathComponent("in"), out = f.root.appendingPathComponent("out.mp4")
        var avc = media.h264(), at = 32
        // +16 是块时标。改动它不改变 +20 定义的时间基和 POC 显示次序。
        for tick in [0, 50, 100] {
            avc[at + 19] = UInt8(tick)
            at += 8 + Int(avc[at + 7])
        }
        try avc.write(to: source)
        #expect(try deviceMovie(source, to: out)["milliseconds"].integer == 120)
        let result = try Data(contentsOf: out)
        #expect(result.count == 775)
        #expect(sha256(result) == "bb25d3ba6a51444c92f131694e4e8a6fae8e996061cd632e820b86c3e78135fb")
        try media.vp9().write(to: source)
        #expect(try deviceMovie(source, to: out)["milliseconds"].integer == 40001)
    }

    @Test func advice() throws {
        func notes(_ width: Int, _ height: Int, _ end: Int = 160000, ms: Int = 1000) throws -> [String] {
            let charts: JSON = ["easy": ["end_ticks": .int(end), "movie_ticks": .array([.int(10000)])]]
            return try movieNotes(charts, ["width": .int(width), "height": .int(height), "milliseconds": .int(ms)])
        }
        for (w, h) in [(1920, 1080), (1916, 1080), (854, 480), (1992, 1120)] {
            #expect(try notes(w, h).isEmpty)
        }
        #expect(try notes(1920, 1080, 120000, ms: 600).isEmpty)
        #expect(try notes(1920, 1080, 160001) == ["影片比歌短 0.5 秒，放完以后背景是黑的"])
        #expect(try notes(1440, 1080) == ["影片不是 16:9，会被拉宽"])
        #expect(try notes(1920, 1080, 230000) == ["影片比歌短 1.2 秒，放完以后背景是黑的"])
    }

    @Test func fallback() throws {
        let f = try DeviceFixture()
        var roster: Data?
        for (bytes, message) in badMP4 + badUSM + descriptionFailures {
            let folder = try f.pack("曲包", charts: [1])
            try bytes.writeFile(folder.appendingPathComponent(sourcePath))
            let pack = try voiceIntake(f, folder), row = try pack["songs"].items[0]
            #expect(try row["status"].text == "ok")
            try f.library.apply(mounted: [])
            let pv = try f.library.list()["pv"][row["id"].text]
            #expect(try pv["shown"].text == "cover")
            #expect(try pv["notes"].strings == ["影片放不了：" + message])
            #expect(try fields(f, slot: 983)[stillKey] != nil)
            let current = try voiceRoster(f)
            if roster == nil { roster = current }
            #expect(current == roster && !current.isEmpty)
        }
    }

    @Test func ownFirst() throws {
        let f = try DeviceFixture(), usm = "rom/movie/shared.usm", mp4 = "rom/movie/shared.mp4"
        let a = try package(f, "甲", first: 101, declared: mp4)
        let b = try package(f, "乙", first: 102, declared: mp4)
        try media.vp9().writeFile(a.appendingPathComponent(usm))
        try media.h264().writeFile(b.appendingPathComponent(usm))
        try media.mp4().writeFile(b.appendingPathComponent(mp4))
        let left = try voiceIntake(f, a), right = try voiceIntake(f, b)
        let ids = try [left["id"].text, right["id"].text]
        for order in [ids, Array(ids.reversed())] {
            try f.library.setOrder(order)
            try f.library.apply(mounted: [])
            for (pack, path) in [(left, usm), (right, mp4)] {
                let slot = try pvName(voiceRow(f.library, pack["id"].text)["slot"].integer)
                let actual = try appliedFile(f.mods, "rom_switch/rom/movie/\(slot).mp4")
                let wanted = try f.mods.appendingPathComponent("files/\(pack["input"].text)/data/" + path)
                #expect(actual == wanted)
            }
        }
    }

    @Test func borrow() throws {
        let f = try DeviceFixture(), name = "rom/movie/pv_300.mp4"
        let local = try package(f, "本包", first: 101, declared: "ROM\\MOVIE\\pv_300.WeBm")
        try Data("坏片".utf8).writeFile(local.appendingPathComponent("rom/movie/pv_300.usm"))
        try media.h264().writeFile(local.appendingPathComponent(sourcePath))
        let master = try voiceIntake(f, local)
        let one = try f.pack("甲", charts: [3], first: 102), two = try f.pack("乙", charts: [4], first: 103)
        try media.mp4().writeFile(one.appendingPathComponent(name))
        try media.vp9().writeFile(two.appendingPathComponent(name))
        let a = try voiceIntake(f, one), b = try voiceIntake(f, two)
        let id = try master["songs"].items[0]["id"].text
        let aid = try a["id"].text, bid = try b["id"].text
        func check(_ provider: JSON?) throws {
            for applied in [false, true] {
                if applied { try f.library.apply(mounted: []) }
                let pv = try f.library.list()["pv"][id]
                #expect(try pv["shown"].text == (provider == nil ? "cover" : "movie"))
                if provider == nil { #expect(try pv["notes"].strings == ["影片放不了：不是 USM 或 MP4"]) }
            }
            if let provider {
                let expected = try f.mods.appendingPathComponent("files/\(provider["input"].text)/data/" + name)
                #expect(try appliedFile(f.mods, destination) == expected)
            }
        }
        try check(a)
        try f.library.setOrder([bid, aid, master["id"].text])
        try check(b)
        try f.library.setEnabled(bid, enabled: false)
        try check(a)
        try f.library.setEnabled(aid, enabled: false)
        try check(nil)
    }

    @Test func absent() throws {
        let f = try DeviceFixture(), folder = try package(f, "无声明", first: 101, declared: "")
        try voiceIntake(f, folder)
        try f.library.apply(mounted: [])
        #expect(try fields(f, slot: 983)[stillKey] != nil)
        try media.mp4().writeFile(folder.appendingPathComponent("rom/movie/pv_101.mp4"))
        try voiceIntake(f, folder)
        try f.library.apply(mounted: [])
        #expect(try Data(contentsOf: appliedFile(f.mods, destination)) == media.mp4())
    }

    @Test func stock() throws {
        let f = try DeviceFixture(paths: ["movie/Stock.mp4"])
        let local = try package(f, "官方", first: 101, declared: "rom/movie/stock.usm")
        let pack = try voiceIntake(f, local)
        try f.library.apply(mounted: [])
        let song = try pack["songs"].items[0]["id"].text
        #expect(try f.library.list()["pv"][song]["shown"].text == "movie")
        #expect(try fields(f, slot: 983)["movie_file_name"] == "rom/movie/Stock.mp4")
        let map = try String(contentsOf: appliedFolder(f.mods).appendingPathComponent("files.map"), encoding: .utf8)
        #expect(!map.contains("/movie/"))
    }

    @Test func limits() throws {
        // 64×64，25 帧正好是 102400 像素每秒。
        func limit(_ width: Int = 64, _ height: Int = 64, _ rate: Int = 102400) -> JSON {
            ["h264": ["width": .int(width), "height": .int(height), "pixelsPerSecond": .int(rate)]]
        }
        let reason = "影片是 64×64，这台手机放不动"
        try checkLimits(media.h264(), [(limit(), nil), (limit(63), reason), (limit(128, 128), nil),
                                      (limit(64, 63), reason), (limit(64, 64, 102399), reason), (limit(), nil)])
        // 原样复制的 MP4 有 1524 个时钟，时间基 12800。直接使用截断后的 119 毫秒会误判。
        try checkLimits(media.mp4(), [(limit(64, 64, 103207), nil), (limit(64, 64, 103206), reason),
                                     (limit(64, 64, 103207), nil)])
    }

    @Test func size() throws {
        let vp9 = media.vp9()
        let tooSmall: JSON = ["vp9": ["width": .int(319), "height": .int(180)]]
        let below: JSON = ["movieBytes": .int(585)]
        let exact: JSON = ["movieBytes": .int(586)]
        try checkLimits(vp9, [(exact, nil), (below, "影片有 586 字节，超过 585 字节"),
                              (tooSmall, "影片是 320×180，这台手机放不动"), (exact, nil)])
        // 原文件也可能比换封装后的成品大。末尾无关块不进成品，仍以较大值检查。
        var padded = vp9
        padded += Data("@SFA".utf8) + Data([0, 0, 2, 0]) + Data(count: 512)
        try checkLimits(padded, [(exact, "影片有 \(padded.count) 字节，超过 586 字节"), ([:], nil)])
    }

    func checkLimits(_ bytes: Data, _ steps: [(JSON, String?)], legacy: Bool = false) throws {
        let f = try DeviceFixture()
        let source = try f.pack("限额", charts: [1])
        try bytes.writeFile(source.appendingPathComponent(sourcePath))
        let pack = try voiceIntake(f, source), id = try pack["songs"].items[0]["id"].text
        let original = try f.mods.appendingPathComponent("Packs/\(pack["id"].text)/pack.json")
        if legacy { try legacyPack(original).withRecordDigest().save(original.path) }
        let before = try Data(contentsOf: original)
        let index = try f.mods.appendingPathComponent("files/\(pack["input"].text)/index.json")
        let initial = try Data(contentsOf: index)
        var roster: Data?
        for (limits, message) in steps {
            let request: JSON = ["mods": .string(f.mods.path), "base": .string(f.root.appendingPathComponent("DeviceBase").path),
                                 "mounted": .strings([]), "limits": limits]
            func call(_ action: String) throws -> JSON {
                let reply = try androidResponse(action, request.canonical())
                return try JSON.parse(reply, name: action)["ok"]
            }
            for applied in [false, true] {
                if applied { _ = try call("device-apply") }
                let doc = try call("device-list"), background = try doc["pv"][id]
                #expect(try background["shown"].text == (message == nil ? "movie" : "cover"))
                if let message { #expect(try background["notes"].strings == ["影片放不了：" + message]) }
                if applied { #expect(try !doc["pending"].boolean) }
            }
            let table = try fields(f, slot: 983)
            #expect((table["movie_file_name"] != nil) == (message == nil))
            #expect((table[stillKey] != nil) == (message != nil))
            #expect(try Data(contentsOf: original) == before)
            #expect(try Data(contentsOf: index) == initial)
            let current = try voiceRoster(f)
            if roster == nil { roster = current }
            #expect(current == roster && !current.isEmpty)
        }
    }

    private func package(_ f: DeviceFixture, _ name: String, first: Int, declared: String) throws -> URL {
        let folder = try f.pack(name, charts: [first], first: first)
        let table = folder.appendingPathComponent("rom/mod_pv_db.txt")
        let line = "pv_\(first).movie_file_name="
        let text = try String(contentsOf: table, encoding: .utf8)
        try Data(text.replacing(line + "rom/movie/pv_\(first).usm", with: declared.isEmpty ? "" : line + declared).utf8)
            .write(to: table)
        return folder
    }

    private func fields(_ f: DeviceFixture, slot: Int) throws -> SongFields {
        let file = try appliedFile(f.mods, databasePath)
        return try #require(parsePV(Data(contentsOf: file), "歌表").songs[slot])
    }
}
