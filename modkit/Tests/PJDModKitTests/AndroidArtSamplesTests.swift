import Foundation
import Testing
@testable import PJDModKit

struct AndroidArtSamplesTests {
    // 只读本包封面，不选谱、不应用。歌表中未收下的曲子也要逐张查。
    @Test func covers() throws {
        guard let path = ProcessInfo.processInfo.environment["PJD_ART_CASE"] else {
            let sample = AndroidCoverTests()
            defer { try? FileManager.default.removeItem(at: sample.root) }
            try sample.writeCover()
            let note = try inspect(sample.files(), pv: 7)
            #expect(note == nil)
            return
        }
        let out = URL(fileURLWithPath: path)
        let request = try JSON.read(out.appendingPathComponent("request.json").path)
        let mods = try URL(fileURLWithPath: request["mods"].text)
        for (name, number) in try request.get("tiles")?.pairs ?? [] {
            let pv = try number.integer, code = String(pv)
            let files = try inspectedPack(mods.appendingPathComponent(name)).files
            if pv == 9981 {
                let fixed = try androidArt(files, pv: 9998)
                #expect(fixed.note?.contains("已用小图补了封面") == true)
                #expect(try Jacket(fixed.cover).width == 448)
            }
            let art = try androidArt(files, pv: pv)
            #expect(art.note == nil)
            let tile = try Artwork(art.thumbs).decode(code).2
            try tile.writeFile(out.appendingPathComponent(code + ".rgba"))
        }
        for name in try request["folders"].strings {
            let source = try inspectedPack(mods.appendingPathComponent(name))
            var results = [JSON]()
            for track in source.tracks {
                let note = try inspect(source.files, pv: track.pv)
                results.append(["original": .int(track.pv), "note": note.map(JSON.string) ?? .null])
            }
            try JSON.array(results).save(out.appendingPathComponent(name + ".json").path)
        }
    }

    private func inspect(_ files: DevicePackFiles, pv: Int) throws -> String? {
        let code = String(format: "%03d", pv)
        let output = try androidArt(files, pv: pv)
        let cover = try Artwork(output.cover)
        let names = try cover.coverNames().1
        #expect(names == ["SONG_BG\(code)", "SONG_JK\(code)", "SONG_LOGO\(code)"])
        _ = try cover.decode("SONG_JK" + code)
        let (w, h, _) = try Artwork(output.thumbs).decode(code)
        #expect(w == 128 && h == 64)
        if pv == 1521 { try checkLogo(files, cover) }
        if pv == 4130 {
            let raw = try files.read("2d/spr_sel_pv4130.farc")
            let source = try DeviceSprites(DeviceArchive(raw).data(0))
            let result = try DeviceSprites(cover.data)
            #expect(source.images.parts == result.images.parts)
            #expect(cover.sprites.map(\.bounds.x) == [2, 1286, 2])
            #expect(cover.sprites.map(\.bounds.y) == [2, 2, 2])
            #expect(cover.sprites.map(\.bounds.width) == [1280, 502, 870])
            #expect(cover.sprites.map(\.bounds.height) == [720, 502, 330])
            if let path = ProcessInfo.processInfo.environment["PJD_ART_CASE"] {
                let out = URL(fileURLWithPath: path)
                try cover.decode("SONG_JK4130").2.writeFile(out.appendingPathComponent("jk.rgba"))
                try Artwork(output.thumbs).decode(code).2.writeFile(out.appendingPathComponent("tile.rgba"))
            }
        }
        if let note = output.note {
            let empty = DevicePackFiles(URL(fileURLWithPath: "."), config: [:], ordered: [])
            let blank = try androidArt(empty, pv: pv)
            #expect(output.cover == blank.cover && output.thumbs == blank.thumbs, "\(pv) \(note)")
        }
        return output.note
    }

    private func checkLogo(_ files: DevicePackFiles, _ cover: Artwork) throws {
        let raw = try files.read("2d/spr_sel_pv1521.farc")
        let source = try DeviceSprites(DeviceArchive(raw).data(0))
        let result = try DeviceSprites(cover.data)
        let same = source.images.parts == result.images.parts
        #expect(same)
        for (i, name) in ["SONG_BG001", "SONG_JK001"].enumerated() {
            let j = try #require(source.names.firstIndex(of: name))
            #expect(source.rows[j].suffix(16) == result.rows[i].suffix(16))
        }
        let (w, h, pixels) = try cover.decode("SONG_LOGO1521")
        #expect(w == 1024 && h == 512)
        #expect(cover.sprites[2].bounds.uv == [0, 0, 1, 1])
        var count = 0, left = w, top = h, right = 0, bottom = 0
        for i in 0..<(w * h) where pixels[4 * i + 3] != 0 {
            count += 1
            left = min(left, i % w)
            right = max(right, i % w)
            top = min(top, i / w)
            bottom = max(bottom, i / w)
        }
        let bounds: [Int] = [count, left, right, top, bottom]
        #expect(bounds == [82130, 96, 807, 51, 422])
    }
}
