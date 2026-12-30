import Foundation
import Testing
@testable import PJDModKit

// 按自制的原谱序列核对，颜色随指令位置变化，同刻两条不可交换。
private func lyricChart(_ ids: [Int]) -> Data {
    var words = [0x14050921, 1, 0, 25, 58, 1200, 6, 1, 120001, 86000, 0, 220000, 500, 0]
    for (index, id) in ids.enumerated() {
        words += [1, index / 2 * 100, 24, Int(UInt32(truncatingIfNeeded: id)), 0xff000000 + index]
    }
    return .words(words + [1, 100000, 32, 0])
}

private struct LyricResult {
    let fields: SongFields, numbers: [[Int]], notes: [String]

    init(_ lines: [String], _ ids: [[Int]], bad: Data = Data(), fixed: Bool = false) throws {
        let f = try DeviceFixture(), pv = fixed ? 1027 : 101
        var extra = lines
        if ids.count > 1 {
            extra += ["difficulty.hard.length=1", "difficulty.hard.0.edition=0",
                      "difficulty.hard.0.script_file_name=rom/script/second.dsc"]
        }
        let src = try f.pack("lyrics", charts: [1], fields: extra, first: pv)
        if fixed {
            try Data("name=\"Sample\"\nauthor=\"Eden Project Team\"\ninclude=[\".\"]\n".utf8)
                .write(to: src.appendingPathComponent("config.toml"))
        }
        let file = src.appendingPathComponent("rom/mod_pv_db.txt")
        if !bad.isEmpty { try (Data(contentsOf: file) + bad).write(to: file) }
        for (name, list) in zip(["pv_\(pv)_easy", "second"], ids) {
            try lyricChart(list).writeFile(src.appendingPathComponent("rom/script/\(name).dsc"))
        }
        let input = try inspectedPack(src), item = try #require(input.tracks.first)
        let row = try input.songRows { _ in }[0]
        try #require(row["status"].text == "ok")
        notes = try row["pv"]["charts"].strings
        var values = [[Int]](), db = SongFields()
        for movie in [false, true] {
            let target = f.root.appendingPathComponent(movie ? "movie" : "cover")
            let output = try DeviceSong(item, files: input.files, movie: movie, out: target)
            let job = try SongConversion(output.item, slot: .int(pv), root: f.root, bindings: [:], relaxed: output.sources)
            #expect(try SongIdentity.revision(of: job.charts) == row["revision"].text)
            var tracks = [[Int]]()
            for (chart, list) in zip(output.charts, ids) {
                let data = try Data(contentsOf: target.appendingPathComponent(chart.name))
                let commands = try chartCommands(data).filter { $0.op == 24 }
                let result = try commands.map { try $0.words.word(4) }
                #expect(result.allSatisfy { (0...149).contains($0) })
                #expect(try data == backgroundChart(lyricChart(result), movie: movie))
                let scene = remapLyrics(lyricChart(list), using: output.lyricEdits[chart.source] ?? [:])
                #expect(scene == lyricChart(result))
                tracks.append(result)
            }
            if movie {
                #expect(values == tracks)
                #expect(db == output.item.song)
            }
            db = output.item.song
            values = tracks
        }
        fields = db
        numbers = values
        if fixed {
            let report = try f.library.importSource(src, available: .max, media: f.media, imported: "fixture")
            let accepted = try report["packs"].items[0]["songs"].items[0]
            #expect(try accepted["slot"].integer == 1027)
            #expect(try accepted["id"].text == "edencatchypoppack-1027")
            try f.library.apply(mounted: [])
            let roster = try appliedFolder(f.mods).appendingPathComponent("tables/roster.tsv")
            let text = try String(contentsOf: roster, encoding: .utf8)
            #expect(try text.contains("1027\tedencatchypoppack-1027/pv-1027\t\(row["revision"].text)\t0"))
        }
    }
}

struct AndroidLyricTests {
    @Test func lengths() throws {
        let a = " " + String(repeating: "a", count: 74)
        let b = a + "b", c = String(repeating: "甲", count: 85)
        let result = try LyricResult(["lyric.001=\(a) \t", "lyric.002=\(b) ", "lyric.003=\(c)\t "], [[1, 2, 3]])
        #expect(result.numbers == [[1, 2, 3]])
        #expect(result.fields["lyric.001"] == a)
        #expect(result.fields["lyric.002"] == b)
        #expect(result.fields["lyric.003"] == c)
        #expect(!needsLongLyrics(["lyric.001": a]))
        #expect(needsLongLyrics(result.fields))
        #expect(result.notes.contains("已使用内置长歌词"))
    }

    @Test func malformed() throws {
        var bad = Data()
        for id in [2, 3, 4, 5] {
            bad.append(contentsOf: "pv_101.lyric.00\(id)=a".utf8)
            bad.append(id == 3 ? 0 : 255)
            bad.append(contentsOf: "b\n".utf8)
        }
        bad.append(contentsOf: "pv_101.lyric.004=好".utf8)
        let result = try LyricResult(["lyric.001=" + String(repeating: "a", count: 256), "lyric.005=旧"],
                                     [[1, 2, 3, 4, 5]], bad: bad)
        #expect(result.numbers == [[0, 0, 0, 4, 0]])
        #expect(result.fields["lyric.004"] == "好")
        #expect(result.notes == ["有 1 句歌词过长，已留空", "有 3 句歌词编码不对或含零字节，已留空"])
    }

    @Test func empty() throws {
        let result = try LyricResult(["lyric.001=甲", "lyric.002=", "lyric.003=  \t", "lyric.004=乙"], [[1, 2, 3, 4]])
        #expect(result.numbers == [[1, 0, 0, 4]])
        #expect(result.notes.isEmpty)
    }

    @Test func clear() throws {
        for fields in [[], ["lyric.000="]] {
            let result = try LyricResult(fields + ["lyric.003=甲"], [[-1, 0, 3, -1]])
            #expect(result.numbers == [[0, 0, 3, 0]])
            #expect(result.notes.isEmpty)
        }
    }

    @Test func zeroText() throws {
        let result = try LyricResult(["lyric.000=甲", "lyric.001=乙"], [[0, 1, -1]])
        #expect(result.numbers == [[2, 1, 0]])
        #expect(result.fields["lyric.000"] == nil)
        #expect(result.fields["lyric.002"] == "甲")
        #expect(result.fields["lyric.001"] == "乙")
    }

    @Test func tail() throws {
        let result = try LyricResult(["lyric.001=甲"], [[1, 2, 3, 2], [1, 3, 2]])
        #expect(result.numbers == [[1, 0, 0, 0], [1, 0, 0]])
        #expect(result.notes.isEmpty)
        let empty = try LyricResult([], [[1, 1]])
        #expect(empty.notes == ["有 1 句歌词包里没有字，显示成空的"])
    }

    @Test func middle() throws {
        let result = try LyricResult(["lyric.001=甲", "lyric_en.002=EN"], [[1, 2], [2, 2, 3, 1]], fixed: true)
        #expect(result.numbers == [[1, 0], [0, 0, 0, 1]])
        #expect(result.notes == ["有 2 句歌词包里没有字，显示成空的"])
    }

    @Test func merge() throws {
        let result = try LyricResult(["lyric.151=甲", "lyric.152=甲", "lyric.153=甲", "lyric.154=甲",
                                      "lyric_en.151=É", "lyric_en.152=E\u{301}", "lyric_en.154=É"],
                                     [[151, 152, 154], [153, 154, 151]])
        #expect(result.numbers == [[1, 2, 1], [3, 1, 1]])
        #expect(result.fields["lyric_en.002"]?.utf8.elementsEqual("E\u{301}".utf8) == true)
        #expect(result.fields["lyric_en.003"] == nil)
        #expect(result.notes == ["重复歌词合并后用了 3 个正文号"])
    }

    @Test func overflow() throws {
        let lines = (1...151).map { "lyric.\($0)=字\($0)" }
        let first = Array(1...75) + [76, 76, 76]
        let second = Array(77...151) + [151, 150]
        let result = try LyricResult(lines, [first, second])
        #expect(result.fields["lyric.001"] == "字1")
        #expect(result.fields["lyric.002"] == "字2")
        #expect(result.fields["lyric.003"] == "字77")
        #expect(result.fields["lyric.149"] == "字75")
        #expect(result.numbers[0].suffix(3) == [0, 0, 0])
        #expect(result.numbers[1].suffix(3) == [0, 0, 148])
        #expect(result.notes.contains("有 2 句歌词放不下，已留空"))
    }
}
