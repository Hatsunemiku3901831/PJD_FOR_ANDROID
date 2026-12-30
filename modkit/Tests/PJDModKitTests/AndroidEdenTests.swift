import Foundation
import Testing
@testable import PJDModKit

struct AndroidEdenTests {
    @Test func sourceIdentity() throws {
        let sample = try DeviceFixture()
        let pack = try sample.pack("Sample", charts: [1])
        let song = try #require(discoverSongs(pack, device: true).first)
        let result = try chartIdentity(song, output: sample.root)
        #expect(try result["revision"].text == "e9f272ab37845220ee974babaa9e85006b429b8e1af51acafc7136782e2fa818")

        // 独立对读时电脑只传位置。常规用例和安卓单测只读上面的自制输入。
        guard let path = ProcessInfo.processInfo.environment["PJD_EDEN_CASE"] else { return }
        let folder = URL(fileURLWithPath: path)
        let locations = try JSON.read(folder.appendingPathComponent("locations.json").path)
        let mods = try URL(fileURLWithPath: locations["mods"].text)
        let rules = try JSON.read(locations["rules"].text)
        let pool = try rules["pools"]["SONG"]
        let rows = try assignments(mods, occupied: officialIDs(pool), songMax: pool["max"].integer)
        let chosen: Set<Int> = [3319, 3328, 3332, 3336, 3337, 3347, 3358]
        let tracks = try discoverSongs(mods.appendingPathComponent("Doatz Song Pack"), device: true)
        let songs = try tracks.filter { chosen.contains($0.pv) }.map {
            (String($0.pv), try chartIdentity($0, output: folder))
        }
        let output: JSON = ["songs": .array(rows), "doatz": .object(songs)]
        try output.save(folder.appendingPathComponent("result.json").path)
    }

    private func assignments(_ mods: URL, occupied: Set<Int>, songMax: Int) throws -> [JSON] {
        let folders = try FileManager.default.contentsOfDirectory(atPath: mods.path)
            .filter { $0.hasPrefix("Eden") && $0.hasSuffix("Pack") }
            .sorted { $0.utf8.lexicographicallyPrecedes($1.utf8) }
        var entries = [(folder: String, song: AndroidNumber)]()
        for name in folders {
            let folder = mods.appendingPathComponent(name)
            let (config, roots) = try sources(folder, device: true)
            let pack = packagePrefix(folder, config: config)
            var numbers = Set<Int>()
            // E01 在收歌筛选之前。按 CatalogMerge 的读法枚举行头，不让冲突字段挡住整包。
            for table in try existingFile(roots, "rom/mod_pv_db.txt") {
                let data = try Data(contentsOf: table).withoutBOM
                for line in data.split(separator: 10) where line.starts(with: "pv_".utf8) {
                    if let dot = line.firstIndex(of: 46), let pv = line[(line.startIndex + 3)..<dot].decimal {
                        numbers.insert(pv)
                    }
                }
            }
            for pv in numbers.sorted() {
                let id = androidSongID(pack: pack, author: config.get("author"), original: pv)
                entries.append((name, AndroidNumber(id: id, pack: pack, original: pv)))
            }
        }
        var ledger = AndroidLedger()
        let candidates = entries.map(\.song)
        let result = try ledger.numberSongs(candidates, occupied: occupied, songMax: songMax, artSpace: candidates.count)
        return try entries.map { folder, song in
            let slot = try #require(result.assigned[song.id])
            let identity = try SongIdentity(["slot": .int(slot), "charts": [:],
                                             "key": .string("\(song.id)/pv-\(song.original)")])
            let eden = AndroidNumbers.eden[song.original]
            let lock: JSON = eden.flatMap { $0.id == song.id ? JSON.string($0.lock) : nil } ?? .null
            return ["folder": .string(folder), "pack": .string(song.pack), "original": .int(song.original),
                    "id": .string(song.id), "slot": .int(identity.slot), "key": .string(identity.key), "lock": lock]
        }
    }

    private func chartIdentity(_ song: DMLSong, output: URL) throws -> JSON {
        var files = [String:URL]()
        for (key, ref) in song.song where key.hasSuffix(".script_file_name") && !disabledScript(song.song, key) {
            try require(ref.hasPrefix("rom/script/") && ref.hasSuffix(".dsc"), "谱面路径异常 \(ref)")
            files[ref] = try resolve(song.roots, ref)
        }
        _ = try reviseCharts(&files, folder: output)
        let charts = try analyzeCharts(song.song.map { ($0.key, $0.value) }, files: files, name: song.pid)
        let identity = try SongIdentity(["slot": .int(1), "charts": charts,
                                         "key": .string("\(song.pid)/pv-\(song.pv)")])
        let hashes = try charts.pairs.map { _, chart in
            try ("\(chart["difficulty"].text).\(chart["edition"].integer)", chart["revision"])
        }
        return ["revision": .string(identity.revision), "charts": .object(hashes)]
    }
}
