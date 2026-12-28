import Foundation
import Testing
@testable import PJDModKit

struct AndroidVoiceSamplesTests {
    // 以实际交给封面转换之前的歌曲表和谱面为准。场景、封面、影片的可用性另外验。
    @Test func timelines() throws {
        let f = try DeviceFixture()
        let own = try f.pack("self", charts: [1])
        let sample = try inspect(own, out: f.root.appendingPathComponent("write"), stock: [:])
        #expect(try sample.items[0]["counts"]["missing"].integer == 0)
        guard let name = ProcessInfo.processInfo.environment["PJD_VOICE_CASE"] else { return }
        let out = URL(fileURLWithPath: name)
        let request = try JSON.read(out.appendingPathComponent("request.json").path)
        let mods = try URL(fileURLWithPath: request["mods"].text)
        for name in try request["folders"].strings {
            let folder = out.appendingPathComponent(name)
            let result = try inspect(mods.appendingPathComponent(name), out: folder, stock: request["stock"].fields)
            try result.save(folder.appendingPathComponent("songs.json").path)
        }
    }

    private func inspect(_ folder: URL, out: URL, stock: [String: String]) throws -> JSON {
        let input = try inspectedPack(folder, official: stock)
        let rows = try input.songRows { _ in }
        let songs = Dictionary(uniqueKeysWithValues: input.tracks.map { ($0.pv, $0) })
        var results = [JSON]()
        for row in rows where try row["status"].text == "ok" {
            let pv = try row["original"].integer, destination = out.appendingPathComponent(String(pv))
            let item = try #require(songs[pv])
            let (song, picked, _) = try DeviceSong.prepare(item, files: input.files, movie: true, out: destination,
                                                         selection: row["audio"].items)
            try song.fragment.writeFile(destination.appendingPathComponent("song.txt"))
            let files = Dictionary(uniqueKeysWithValues: picked.charts.map { ($0.name, destination.appendingPathComponent($0.name)) })
            let fields = song.keys.map { ($0, song.song[$0]!) }
            let checked = try analyzeCharts(fields, files: files, name: item.pid, longLyrics: needsLongLyrics(song.song),
                                            relaxed: true, review: .dml)
            let charts = try JSON.object(checked.pairs.map { name, chart in
                let original = try picked.sources[name].map(JSON.string) ?? chart["revision"]
                return (name, try chart.merging(["source": original]))
            })
            try #require(try SongIdentity.revision(of: charts) == row["revision"].text)
            let counts: JSON = ["missing": .int(picked.lyrics.missing), "invalid": .int(picked.lyrics.invalid),
                                "excess": .int(picked.lyrics.excess)]
            results.append(try row.merging(["counts": counts, "owner": .string(input.id),
                                            "long": .bool(needsLongLyrics(song.song))]))
        }
        return .array(results)
    }

    // 本机用例同样收包、按方案预览、转制谱面和写实际歌单。封面、字体或影片能否入库另验。
    @Test func realCover() throws {
        let f = try DeviceFixture(), source: URL, cover: URL
        if let name = ProcessInfo.processInfo.environment["PJD_VOICE_CASE"] {
            let request = try JSON.read(URL(fileURLWithPath: name).appendingPathComponent("request.json").path)
            source = try URL(fileURLWithPath: request["source"].text)
            cover = try URL(fileURLWithPath: request["cover"].text)
        } else {
            source = try f.pack("source", charts: [1], first: 4130)
            cover = try f.pack("cover", charts: [2], first: 4130)
            let chart = cover.appendingPathComponent("rom/script/pv_4130_easy.dsc")
            try FileManager.default.moveItem(at: chart, to: f.root.appendingPathComponent("spare"))
        }
        let b = try voiceIntake(f, source), original = try b["id"].text
        let expected = try songLine(f, original, owner: original)
        let a = try voiceIntake(f, cover), replacement = try a["id"].text
        try #require(original != replacement)
        #expect(try a["songs"].items[0]["reason"].text == "翻唱被《\(displayName(b))》盖住，拖到它上面才生效")
        #expect(try songLine(f, original, owner: original) == expected)
        try f.library.setOrder([replacement, original])
        #expect(try songLine(f, original, owner: replacement) == expected)
        try f.library.setEnabled(original, enabled: false)
        let waiting = try voiceRow(f.library, replacement)
        #expect(try waiting["reason"].text.contains("这是给别的歌用的翻唱，先导入原来的歌曲包"))
        #expect(try waiting["slot"].matches(.null))
        try f.library.setEnabled(original, enabled: true)
        #expect(try songLine(f, original, owner: replacement) == expected)
        try f.library.delete(original)
        #expect(try voiceRow(f.library, replacement)["status"].text == "unbacked")
    }

    private func songLine(_ f: DeviceFixture, _ id: String, owner: String) throws -> Data {
        let sources = try AndroidPreview(f.library).sources()
        let pack = try #require(sources[id])
        let row = try pack.doc["songs"].items[0]
        try #require(try row["status"].text == "ok" && row["original"].integer == 4130)
        let base = try #require(pack.input.tracks.first)
        let overlay = try #require(sources[owner])
        let item = owner == id ? base : base.presented(by: try #require(overlay.input.tracks.first))
        let work = f.root.appendingPathComponent(UUID().uuidString)
        let (song, picked, _) = try DeviceSong.prepare(item, files: pack.input.files, movie: false, out: work,
                                                     selection: row["audio"].items, sources: sources)
        let ref = try #require(song.audio?.files["rom/sound/song/pv_4130.ogg"])
        #expect(ref == overlay.input.files.files["sound/song/pv_4130.ogg"]?.url)
        #expect(try picked.charts.count == row["charts"].pairs.count)
        for entry in picked.charts {
            #expect(try picked.sources[entry.name] == row["charts"][entry.name]["revision"].text)
        }
        let entry: JSON = try ["slot": row["slot"], "key": .string(base.pid + "/pv-4130"), "charts": row["charts"]]
        let layer = try DeviceLayer(work, base: "test", files: [:])
        try layer.tables([SongIdentity(entry)], rows: [entry], font: FontPlan(raw: nil, cells: [], extra: []))
        return try Data(contentsOf: work.appendingPathComponent("tables/roster.tsv"))
    }
}
