import Foundation
import Testing
@testable import PJDModKit

@Suite(.serialized)
struct DeviceSongFieldsTests {
    private let fixture: DeviceFixture

    init() throws {
        fixture = try DeviceFixture()
    }

    @Test func importsSceneSongAsCover() throws {
        try fixture.addSceneFacts()
        let folder = try fixture.pack("scene", charts: [1], fields: [
            "field.0.stage=STAGE_1", "motion.0=DANCE", "bpm=128", "songinfo.music=乙",
        ])
        try Data([0x43, 0x52, 0x49, 0x44]).writeFile(folder.appendingPathComponent("rom/movie/pv_101.usm"))
        let (song, fields) = try imported(folder)
        #expect(try song["pv"]["base"].text == "cover")
        #expect(fields["field.0.stage"] == nil)
        #expect(fields["motion.0"] == nil)
        #expect(fields["song_name"] == "甲")
        #expect(fields["bpm"] == "128")
        #expect(fields["songinfo.music"] == "乙")
    }

    @Test func renumbersAfterUnknownButton() throws {
        let folder = try fixture.pack("buttons", charts: [1], fields: [
            "difficulty.easy.1.edition=1", "difficulty.easy.1.level=PV_LV_02_0", "difficulty.easy.1.version=1",
            "difficulty.easy.1.script_file_name=rom/script/pv_101_easy_ex.dsc",
        ])
        let db = folder.appendingPathComponent("rom/mod_pv_db.txt")
        let rows = try String(contentsOf: db, encoding: .utf8)
        try rows.replacing("easy.length=1", with: "easy.length=2").write(to: db, atomically: false, encoding: .utf8)
        let scripts = folder.appendingPathComponent("rom/script")
        let unknown = Data.words([0x14050921, 1, 0, 25, 58, 1200, 6, 999, 120000, 86000, 0, 220000, 500, 0,
                                  1, 100000, 32, 0])
        try FileManager.default.moveItem(at: scripts.appendingPathComponent("pv_101_easy.dsc"),
                                         to: scripts.appendingPathComponent("pv_101_easy_ex.dsc"))
        try unknown.write(to: scripts.appendingPathComponent("pv_101_easy.dsc"))
        let (song, fields) = try imported(folder)
        // T11。未知按键只丢原槽，不能把整包认成 New Classics。
        #expect(try song["pv"]["charts"].strings == ["简单第 1 槽：rom/script/pv_101_easy.dsc +0x18：有不支持的音符，没收下这张谱"])
        #expect(fields["difficulty.easy.length"] == "1")
        // T01、T03。压紧后的第一槽用规范名称，版次仍为 1。
        #expect(fields["difficulty.easy.0.script_file_name"] == "rom/script/pv_101_easy.dsc")
        #expect(fields["difficulty.easy.0.edition"] == "1")
        #expect(fields["difficulty.easy.1.script_file_name"] == nil)
    }

    @Test func rejectsSongWithoutPlayableCharts() throws {
        let folder = try fixture.pack("empty", charts: [1])
        let chart = Data.words([0x14050921, 1, 0, 25, 1, 100000, 32, 0])
        try chart.write(to: folder.appendingPathComponent("rom/script/pv_101_easy.dsc"))
        let song = try receive(folder)
        #expect(try song["status"].text == "rejected")
        // S08、I13。说明整首拒绝的原因和具体档位。
        #expect(try song["reason"].text == "没有可用谱面，简单第 1 槽：谱面里没有音符")
    }

    @Test func trimsLyricEnding() throws {
        let folder = try fixture.pack("lyrics", charts: [1], fields: ["lyric.001= 甲 \t "])
        let (_, fields) = try imported(folder)
        #expect(fields["lyric.001"] == " 甲")
    }

    private func receive(_ folder: URL) throws -> JSON {
        let report = try fixture.library.importSource(folder, available: .max, media: fixture.media,
                                                      imported: "2026-12-24T00:00:00Z")
        let pack = try #require(report["packs"].items.first)
        return try #require(pack["songs"].items.first)
    }

    private func imported(_ folder: URL) throws -> (JSON, SongFields) {
        let song = try receive(folder)
        try #require(song["status"].text == "ok", "\(song.pythonString)")
        // R08。清单说明筛掉的谱；歌表改写只在应用后检查。
        #expect(!exists(fixture.mods.appendingPathComponent("cache")))
        try fixture.library.apply(mounted: [])
        let preview = try AndroidPreview(fixture.library)
        let cache = fixture.mods.appendingPathComponent("cache/" + preview.key)
        let db = try cache.appendingPathComponent("ready/songs/\(song["id"].text)/database/song.txt")
        let fields = try parsePV(Data(contentsOf: db), db.path).songs
        return try (song, #require(fields[101]))
    }
}
