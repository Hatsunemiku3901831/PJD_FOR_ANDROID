import Foundation
import Testing
@testable import PJDModKit

struct AndroidSongTests {
    // T03、I04。与 WA 中的自制样本同规模。核对转换后的行，不能只验收件报告。
    @Test func names() throws {
        let f = try DeviceFixture()
        let folder = try f.pack("names", charts: Array(repeating: 1, count: 16),
                                fields: ["song_name_reading=A", "date=1", "bpm=120"])
        let table = folder.appendingPathComponent("rom/mod_pv_db.txt")
        var body = try String(contentsOf: table, encoding: .utf8)
        for n in 101...116 {
            let file = n <= 114 ? "pv_\(n + 700)_normal.dsc" : "pv_\(n)_hard.dsc"
            let hard = "pv_\(n).difficulty.hard."
            body += "\(hard)length=1\n\(hard)0.edition=0\n\(hard)0.level=PV_LV_02_0\n"
            body += "\(hard)0.script_file_name=rom/script/\(file)\n\(hard)0.version=1\n"
            try FileManager.default.copyItem(at: folder.appendingPathComponent("rom/script/pv_\(n)_easy.dsc"),
                                             to: folder.appendingPathComponent("rom/script/" + file))
        }
        try Data(body.utf8).write(to: table)
        let pack = try inspectedPack(folder)
        let rows = try pack.songRows { _ in }
        try #require(rows.count == 16)
        var total = 0
        for (song, row) in zip(pack.tracks, rows) {
            let dest = f.root.appendingPathComponent("chosen/\(song.pv)")
            let selected = try DeviceSong(song, files: pack.files, movie: false, out: dest)
            total += selected.charts.count
            #expect(try row["charts"].pairs.count == 2)
            #expect(selected.item.song["difficulty.hard.0.script_file_name"] == "rom/script/pv_\(song.pv)_hard.dsc")
        }
        #expect(total == 32)
    }
}

private let easyA = "e9f272ab37845220ee974babaa9e85006b429b8e1af51acafc7136782e2fa818"
private let easyB = "c49d107cdd9e3f3974d338f04eee68bdaa9551c29682a9076625ec2e3e19b82c"
private let baseChart = "rom/script/pv_101_easy.dsc"
private let tableName = "rom/mod_pv_db.txt"

private func receiveSongs(_ f: DeviceFixture, _ folder: URL) throws -> JSON {
    let result = try f.library.importSource(folder, available: .max, media: f.media, imported: "fixture")
    return try #require(result["packs"].items.first)
}

private func rewriteTable(_ folder: URL, _ change: (String) -> String) throws {
    let table = folder.appendingPathComponent(tableName)
    let text = try String(contentsOf: table, encoding: .utf8)
    try Data(change(text).utf8).write(to: table)
}

private func slot(_ level: String, _ index: Int = 0, path: String = baseChart, edition: String = "0") -> [String] {
    let prefix = "difficulty.\(level).\(index)."
    return ["edition=" + edition, "script_file_name=" + path, "level=PV_LV_01_0"].map { prefix + $0 }
}

private func inspectedRow(_ folder: URL) throws -> JSON {
    let pack = try inspectedPack(folder)
    return try #require(pack.songRows { _ in }.first)
}

extension AndroidSongTests {
    @Test func field() throws {
        let source = try DeviceScenesTests()
        let before = Data("pv_101.motion.0=PV101_TURN\r\n".utf8)
        let after = Data("\npv_101.motion.1=PV101_WAVE".utf8)
        try (before + Data([35, 255]) + after).write(to: source.folder.appendingPathComponent("rom/mod_pv_field.txt"))
        let result = try receiveSongs(source.f, source.folder)
        #expect(try result["notes"].strings.contains("mod_pv_field.txt：已跳过第 2 行，其余内容照常读取"))
        #expect(try result["songs"].items[0]["revision"].text == sceneRevision)
        try source.f.library.apply(mounted: [])
        let file = try appliedFile(source.f.mods, "rom_switch_dlc/dlc_patch/rom/dlc_patch_pv_field.txt")
        let rows = try looseProperties(Data(contentsOf: file))
        #expect(rows["pv_983.motion.0"] == "PVQ00_TURN")
        #expect(rows["pv_983.motion.1"] == "PVQ00_WAVE")
    }

    @Test func motions() throws {
        let source = try DeviceScenesTests(), f = source.f
        // 共享动作按单条取正文，需要完整的偏移表。未列的 101 孤谱不能成为 1 号的谱。
        let body = Data.words([32, 36, 40, 44, 0, 0, 0, 0]) + Data(0..<16)
        for group in ["PV101_A", "PV101_B"] {
            try writeArchive([("mot_\(group).bin", [body])],
                             to: source.folder.appendingPathComponent("rom/rob/mot_\(group).farc"), compressed: true)
        }
        try rewriteTable(source.folder) { $0.replacing("pv_101.", with: "pv_001.").replacing("pv_101_", with: "pv_001_") }
        let result = try receiveSongs(f, source.folder)
        #expect(try result["scene"].boolean)
        #expect(result.get("reason") == nil)
        let row = try result["songs"].items[0]
        #expect(try row["status"].text == "unbacked")
        #expect(try row["reason"].text.contains("没有自带谱"))
        #expect(try row["slot"].matches(.null))
        try f.library.apply(mounted: [])
        let root = try appliedFolder(f.mods)
        #expect(try Data(contentsOf: root.appendingPathComponent("tables/roster.tsv")).isEmpty)
        let preview = try AndroidPreview(f.library)
        let cache = f.mods.appendingPathComponent("cache/" + preview.key)
        let scene = try cache.appendingPathComponent("ready/scenes/" + result["id"].text + "/part.json")
        #expect(try JSON.read(scene.path)["assets"].truth)
    }

    @Test func plugins() throws {
        let f = try DeviceFixture(), source = try f.pack("dll", charts: [1])
        let config = "id='dll'\ninclude=['.']\ndll=['', '.', 'missing.dll', 'AutoPlay.dll']"
        try Data(config.utf8).write(to: source.appendingPathComponent("config.toml"))
        let blank = try receiveSongs(f, source)
        #expect(try blank["notes"].strings.isEmpty)
        let expected = [
            "SongIDPatch": "编号管理已经内置，不用装", "ExPatch": "难度开放已经内置，不用装",
            "ThumbnailSplitter": "小图合并已经内置，不用装", "LyricsPatch": "长歌词已经内置，不用装",
            "OpenLyricLimit": "能合并重复歌词，放不下的句子会留空", "AutoPlay": "自动演奏已经内置，不用装",
            "HighFrameRate": "高帧率由安卓运行层控制，不读取 PC 插件配置",
            "XSongPack": "插件不会运行，会少粒子、反射和字幕", "EditMot": "日版用不上这个 PC 插件，已跳过",
            "OldMan": "只用可读的歌曲和素材，不运行 PC 功能或迁移 PC 存档",
            "RestoreCutSongs": "只导入可用歌曲，不运行 PC 版恢复补丁",
            "DivaFineWindow": "不能改变判定窗口", "BlackPerformance": "不能关闭舞台画面",
            "DisableWatermark": "不能移除水印", "CustomizationPoses": "用不了 PC 版换装界面或姿势，衣装单独检查",
            "ModifierAPI": "这是 PC 插件的组件，安卓用不了", "abc": "PC 插件 abc.dll 不会运行，依赖它的效果会缺失",
        ]
        for name in expected.keys { try Data().writeFile(source.appendingPathComponent(name + ".dll")) }
        try Data().writeFile(source.appendingPathComponent("sub/AUTOPLAY.DLL"))
        // D06、P32。只有包根的独立歌词才触发提示，不能将普通内容根里的同名目录认作插件文件。
        try Data().writeFile(source.appendingPathComponent("rom/lyrics/unused.toml"))
        let ordinary = try receiveSongs(f, source)
        #expect(try ordinary["notes"].strings.sorted() == expected.values.sorted())
        try Data().writeFile(source.appendingPathComponent("lyrics/standalone.toml"))
        let result = try receiveSongs(f, source)
        let notes = try result["notes"].strings
        #expect(notes.sorted() == (Array(expected.values) + ["独立歌词文件现在还用不了"]).sorted())
        #expect(try result["songs"].items[0]["revision"].text == easyA)
    }

    @Test func lines() throws {
        let f = try DeviceFixture(), source = try f.pack("lines", charts: [1, 2])
        try rewriteTable(source) { body in
            let intro = "\u{feff}# 说明\n\npv_0101.bpm=100\n坏行\npv_101.错误=1\n"
            let changed = body.replacing("pv_101.song_name=甲", with: "pv_101.song_name=甲=乙")
                .replacing("pv_101.song_name_reading=A", with: "pv_101.song_name_reading=")
            return (intro + changed + "pv_101.bpm=133").replacing("\n", with: "\r\n")
        }
        let pack = try inspectedPack(source)
        #expect(pack.tracks.map(\.pv) == [101, 102])
        #expect(pack.tracks[0].song["song_name"] == "甲=乙")
        #expect(pack.tracks[0].song["bpm"] == "133")
        #expect(pack.tracks[0].song["song_name_reading"] == "")
        for line in [4, 5] { #expect(pack.notes.contains { $0.contains("跳过第 \(line) 行") }) }
        #expect(pack.notes.filter { $0.contains("bpm 重复，采用最后一行") }.count == 2)
        let songs = try receiveSongs(f, source)["songs"].items
        #expect(try songs.map { try $0["revision"].text } == [easyA, easyB])
    }

    @Test func required() throws {
        for key in ["song_name", "song_name_reading", "bpm", "date", "song_file_name"] {
            let f = try DeviceFixture()
            let source = try f.pack("A", charts: [1])
            try rewriteTable(source) { lines in
                lines.split(separator: "\n").filter { !$0.hasPrefix("pv_101.\(key)=") }.joined(separator: "\n")
            }
            let rejected = try receiveSongs(f, source)["songs"].items[0]
            #expect(try rejected["status"].text == "rejected")
            #expect(try rejected["reason"].text.contains("缺少必需字段 \(key)"))
            let other = try receiveSongs(f, f.pack("B", charts: [2]))["songs"].items[0]
            #expect(try other["slot"].integer == 983)
            #expect(try other["revision"].text == easyB)
        }
    }

    @Test func date() throws {
        let f = try DeviceFixture(), source = try f.pack("date", charts: [1, 2], fields: ["date=202001002"])
        try rewriteTable(source) { $0.replacing("pv_102.date=202001002", with: "pv_102.date=20xx") }
        let songs = try receiveSongs(f, source)["songs"].items
        #expect(try songs[0]["revision"].text == easyA)
        #expect(try songs[1]["reason"].text.contains("日期不是可写入的整数"))
    }

    @Test func format() throws {
        let f = try DeviceFixture()
        let source = try f.pack("format", charts: [1, 2], fields: ["difficulty.easy.1.script_format=0x16030122"])
        try rewriteTable(source) { $0.replacing("pv_101.difficulty.easy.0.script_format=0x14050921",
                                                 with: "pv_101.difficulty.easy.0.script_format=0x16030122")
            .replacing("pv_102.difficulty.easy.0.script_format=0x14050921",
                       with: "pv_102.difficulty.easy.0.script_format=0x12020220") }
        let rows = try receiveSongs(f, source)["songs"].items
        #expect(try rows[0]["reason"].text.contains("谱面声明版本过高"))
        #expect(try rows[1]["revision"].text == easyB)
        try f.library.apply(mounted: [])
        let file = try appliedFile(f.mods, databasePath)
        let fields = try #require(parsePV(Data(contentsOf: file), file.path).songs[983])
        #expect(fields["difficulty.easy.0.script_format"] == "0x14050921")
        #expect(fields["difficulty.easy.1.script_format"] == nil)
    }
}

extension AndroidSongTests {
    @Test func separate() throws {
        let f = try DeviceFixture()
        let extra = ["difficulty.hard.length=1"] + slot("hard", path: "rom/script/other.dsc")
        let first = try f.pack("A", charts: [1], fields: extra)
        let other = try f.pack("B", charts: [2])
        try FileManager.default.copyItem(at: other.appendingPathComponent(baseChart),
                                         to: other.appendingPathComponent("rom/script/other.dsc"))
        _ = try receiveSongs(f, first)
        _ = try receiveSongs(f, other)
        let packs = try f.library.list()["packs"].items
        let row = try packs[0]["songs"].items[0]
        #expect(try row["revision"].text == easyA)
        #expect(try row["pv"]["charts"].strings == ["困难第 1 槽：缺少本包谱面 rom/script/other.dsc"])
        #expect(try packs[1]["songs"].items[0]["status"].text == "covered")
    }

    @Test func bad() throws {
        let f = try DeviceFixture(), source = try f.pack("bad", charts: [1])
        try Data.words([0x14050921, 1, 0, 25, 1, 50, 32, 0]).write(to: source.appendingPathComponent(baseChart))
        let row = try receiveSongs(f, source)["songs"].items[0]
        #expect(try row["status"].text == "rejected")
        #expect(try row["reason"].text == "没有可用谱面，简单第 1 槽：谱面里没有音符")
        let next = try receiveSongs(f, f.pack("B", charts: [2]))["songs"].items[0]
        #expect(try next["revision"].text == easyB)
        #expect(try next["slot"].integer == 983)
    }

    @Test func absent() throws {
        let f = try DeviceFixture(), source = try f.pack("voice", charts: [1])
        try rewriteTable(source) { $0.replacing(baseChart, with: "rom/script/absent.dsc") }
        let row = try receiveSongs(f, source)["songs"].items[0]
        #expect(try row["status"].text == "unbacked")
        #expect(try row["reason"].text.contains("没有自带谱"))
        #expect(try row["slot"].matches(.null))
        let other = try receiveSongs(f, f.pack("other", charts: [2]))["songs"].items[0]
        #expect(try other["revision"].text == easyB)
        #expect(try other["slot"].integer == 983)
        #expect(try f.library.list()["packs"].items.count == 2)
    }

    @Test func audio() throws {
        let f = try DeviceFixture(paths: ["sound/song/pv_042.ogg"])
        let folder = try f.pack("audio", charts: [1, 2, 3, 4], badAudio: 102)
        try rewriteTable(folder) { $0.replacing("pv_103.ogg", with: "absent.ogg").replacing("pv_104.ogg", with: "pv_042.ogg") }
        let rows = try receiveSongs(f, folder)["songs"].items
        #expect(try rows.map { try $0["status"].text } == ["ok", "rejected", "rejected", "ok"])
        #expect(try rows[1]["reason"].text.contains("主音轨损坏"))
        #expect(try rows[2]["reason"].text.contains("没有找到主音轨"))
        #expect(try rows[3]["officialAudio"].text == "rom/sound/song/pv_042.ogg")
        #expect(try rows[3]["pv"]["charts"].strings == ["使用原版主音轨"])
    }

    @Test func common() throws {
        let f = try DeviceFixture()
        let fields = ["difficulty.normal.length=1"] + slot("normal", path: baseChart.uppercased())
        let source = try f.pack("common", charts: [1], fields: fields)
        let row = try receiveSongs(f, source)["songs"].items[0]
        let revision = "48e533d5e9c500977afda09901666fd9020469458d091044015e000000df4c6a"
        #expect(try row["revision"].text == revision)
        try f.library.apply(mounted: [])
        let root = try appliedFolder(f.mods)
        let roster = try String(contentsOf: root.appendingPathComponent("tables/roster.tsv"), encoding: .utf8)
        #expect(roster.contains(revision))
        let file = try appliedFile(f.mods, databasePath)
        let info = try #require(parsePV(Data(contentsOf: file), file.path).songs[983])
        #expect(info["difficulty.normal.0.script_file_name"] == "rom/script/pv_983_normal.dsc")
        #expect(info["difficulty.normal.0.version"] == "1")
        let easy = try Data(contentsOf: appliedFile(f.mods, switchRoot + "script/pv_983_easy.dsc"))
        let normal = try Data(contentsOf: appliedFile(f.mods, switchRoot + "script/pv_983_normal.dsc"))
        #expect(easy == normal)
    }

    @Test func normal() throws {
        let f = try DeviceFixture()
        let fields = ["difficulty.encore.length=1", "difficulty.normal.length=1"] + slot("encore")
            + slot("normal", path: "rom/script_nc/one.dsc")
        let source = try f.pack("normal", charts: [1], fields: fields)
        let chart = try Data(contentsOf: source.appendingPathComponent(baseChart))
        for path in ["rom/script/pv_101_hard.dsc", "rom/script_nc/one.dsc"] {
            try chart.writeFile(source.appendingPathComponent(path))
        }
        try Data("pv_102.song_name=乙\n".utf8).writeFile(source.appendingPathComponent("rom/mod_nc_pv_db.txt"))
        let pack = try receiveSongs(f, source)
        #expect(try pack["notes"].strings.contains("这些 New Classics 谱现在用不了"))
        #expect(try pack["songs"].items.count == 1)
        #expect(try pack["songs"].items[0]["revision"].text == easyA)
    }

    @Test func length() throws {
        let f = try DeviceFixture()
        for count in ["", "-1", "bad", "1"] {
            let extra = count.isEmpty ? [] : ["difficulty.hard.length=" + count]
            let source = try f.pack("length", charts: [1], fields: extra + slot("hard", 1))
            let row = try inspectedRow(source)
            #expect(try row["revision"].text == easyA)
            #expect(try row["pv"]["charts"].strings.first?.contains("困难") == true)
        }
        let extra = ["difficulty.extreme.length=2"] + slot("extreme", 1, edition: "1")
        let folder = try f.pack("extra", charts: [1], fields: extra)
        try rewriteTable(folder) { $0.replacing("easy.length=1", with: "easy.length=0") }
        let pack = try inspectedPack(folder)
        let result = try DeviceSong(pack.tracks[0], files: pack.files, movie: false, out: f.root.appendingPathComponent("out"))
        #expect(result.item.song["difficulty.extreme.length"] == "1")
        #expect(result.item.song["difficulty.extreme.0.edition"] == "1")
        #expect(result.item.song["difficulty.extreme.1.script_file_name"] == nil)
    }

    @Test func edition() throws {
        let f = try DeviceFixture()
        var extra = ["difficulty.hard.length=7", "difficulty.hard.5.attribute.extra=1"]
        for (i, value) in ["", "bad", "-1", "2", "0", "00", "1"].enumerated() {
            extra += slot("hard", i, edition: value).filter { !$0.hasSuffix(".edition=") }
        }
        let input = try f.pack("edition", charts: [1], fields: extra)
        let pack = try inspectedPack(input)
        let result = try DeviceSong(pack.tracks[0], files: pack.files, movie: false, out: f.root.appendingPathComponent("out"))
        #expect(result.item.song["difficulty.hard.length"] == "2")
        #expect(result.item.song["difficulty.hard.0.edition"] == "0")
        #expect(result.item.song["difficulty.hard.1.edition"] == "1")
        #expect(result.item.song["difficulty.hard.1.attribute.extra"] == "1")
        #expect(result.item.song["difficulty.hard.0.version"] == "1")
        #expect(result.notes.count == 5)
        #expect(result.notes.last == "困难第 7 槽：版次 1 重复")
    }

    @Test func accepted() throws {
        let f = try DeviceFixture()
        let fields = ["difficulty.hard.length=2", "difficulty.hard.1.attribute.extra=1"]
            + slot("hard", 0, path: "rom/script/bad.dsc") + slot("hard", 1)
        let source = try f.pack("accepted", charts: [1], fields: fields)
        try Data.words([0x14050921, 1, 0, 25, 1, 50, 32, 0]).writeFile(source.appendingPathComponent("rom/script/bad.dsc"))
        try rewriteTable(source) { $0.replacing("easy.length=1", with: "easy.length=0") }
        let row = try inspectedRow(source)
        #expect(try row["revision"].text == "96ea992430d555c28073ca06feafd7fcc02ca4a9ec2261ff708ca6297913d44d")
    }

    @Test func five() throws {
        let f = try DeviceFixture()
        let b = "rom/script/another.dsc"
        var fields = ["difficulty.normal.length=1", "difficulty.hard.length=1", "difficulty.extreme.length=2"]
        fields += slot("normal", path: b) + slot("hard", path: b)
        fields += slot("extreme") + slot("extreme", 1, path: b, edition: "1")
        let source = try f.pack("five", charts: [1], fields: fields)
        var other = try Data(contentsOf: source.appendingPathComponent(baseChart))
        other.put(48, [120002])
        try other.writeFile(source.appendingPathComponent(b))
        let revision = "3e9fc07ccca2d82b76155145949eea8630519f932bcd234199983b6791f1397c"
        let row = try receiveSongs(f, source)["songs"].items[0]
        #expect(try row["revision"].text == revision)
        try f.library.apply(mounted: [])
        let table = try appliedFolder(f.mods).appendingPathComponent("tables/roster.tsv")
        let text = try String(contentsOf: table, encoding: .utf8)
        #expect(try text == "983\t\(row["id"].text)/pv-101\t\(revision)\t3\n")
    }

    @Test func limit() throws {
        let f = try DeviceFixture()
        let fields = ["difficulty.hard.length=7"] + (0..<7).flatMap { slot("hard", $0, edition: "2") }
        let source = try f.pack("limit", charts: [1], fields: fields)
        let notes = try inspectedRow(source)["pv"]["charts"].strings
        let expected = (1...5).map { "困难第 \($0) 槽：版次缺少或无效" } + ["还有 2 条"]
        #expect(notes == expected)

        let movie = "影片放不了：不是 USM 或 MP4"
        for (count, tail) in [(4, []), (5, ["还有 1 条"]), (7, ["还有 3 条"])] {
            let sample = try DeviceFixture()
            let bad = ["difficulty.hard.length=\(count)"] + (0..<count).flatMap { slot("hard", $0, edition: "2") }
            let folder = try sample.pack("Sample", charts: [1], fields: bad)
            try Data(repeating: 120, count: 40).writeFile(folder.appendingPathComponent("rom/movie/pv_101.usm"))
            let pack = try receiveSongs(sample, folder)
            let id = try pack["songs"].items[0]["id"].text
            let visible = count == 4 ? Array(expected.prefix(4)) + [movie] : Array(expected.prefix(5)) + tail
            #expect(try sample.library.list()["pv"][id]["notes"].strings == visible)
            try sample.library.apply(mounted: [])
            #expect(try sample.library.list()["pv"][id]["notes"].strings == visible)

            let scene = SceneLayerPlan(states: [id: (true, ["场景提示"])], keys: [], songs: [])
            let shown = try sample.library.backgrounds([pack], scene)[id]
            #expect(try shown["shown"].text == "3d")
            #expect(try shown["notes"].strings == ["场景提示"] + Array(expected.prefix(4)) + tail)
        }
    }
}

// 刻意把出错的谱放在第二档，独立核对第一档仍可用，并保留已固定的修订。
private let start = [0x14050921, 1, 0, 25, 58, 1200]
private let target = [6, 1, 120001, 86000, 0, 220000, 500, 0]
private let end = [1, 100000, 32, 0]

private struct ExtraChart {
    let fixture: DeviceFixture
    let folder: URL

    init() throws {
        let f = try DeviceFixture()
        fixture = f
        let extra = ["difficulty.hard.length=1"] + slot("hard", path: "rom/script/foreign.dsc")
        folder = try f.pack("chart", charts: [1], fields: extra)
    }

    func check(_ data: Data, accept: Bool, why: String = "") throws -> [String] {
        try data.writeFile(folder.appendingPathComponent("rom/script/foreign.dsc"))
        let row = try inspectedRow(folder)
        let notes = try row["pv"]["charts"].strings
        #expect(try row["status"].text == "ok")
        if accept {
            let chart = try row["charts"]["rom/script/pv_101_hard.dsc"]
            #expect(try chart["revision"].text == sha256(data))
        } else {
            #expect(try row["revision"].text == easyA)
        }
        if !why.isEmpty {
            #expect(notes.contains { $0.hasPrefix("困难第 1 槽：") && $0.contains(why) }, "\(notes)")
        }
        return notes
    }
}

extension AndroidSongTests {
    @Test func broken() throws {
        let source = try ExtraChart()
        let cases: [(Data, String)] = [
            (Data.words([0x14050921]), "+0x4"), (Data(count: 9), "+0x9"),
            (Data.words(start + [111, 0]), "+0x18"), (Data.words(start + [6, 1]), "+0x18"),
            (Data.words(start + target + end + [0]), "+0x48"), (Data.words(start + target + end + [1]), "+0x48"),
        ]
        for (bytes, place) in cases {
            let notes = try source.check(bytes, accept: false, why: place)
            #expect(notes[0].contains("读不完整"))
        }
    }

    @Test func header() throws {
        let source = try ExtraChart()
        var old = start
        old[0] = 0x12020220
        _ = try source.check(.words(old + target + end), accept: true, why: "已识别旧格式谱面")
        old[0] = 0x11111111
        _ = try source.check(.words(old + target + end), accept: false, why: "不认识谱头")
        let padding = Array(repeating: [14, 0], count: (45000 - start.count - target.count - end.count) / 2)
        let full = Data.words(start + padding.flatMap { $0 } + target + end)
        #expect(full.count == 180000)
        _ = try source.check(full, accept: true)
        _ = try source.check(full + Data(count: 4), accept: false, why: "+0x2bf20")
    }

    @Test func timing() throws {
        let source = try ExtraChart()
        let cases = [
            [0x14050921, 25] + target + [32, 0],
            [0x14050921, 1, 0] + target + end,
            start + target + [0],
            start + [25] + target + end,
            start + target + [1, 100000, 32, 32, 0],
            start + target + [32, 0],
        ]
        for words in cases {
            _ = try source.check(.words(words), accept: false, why: "开始或结束")
        }
        _ = try source.check(.words(start + target + [1, 100000, 32]), accept: false, why: "缺结束指令")
    }

    @Test func negative() throws {
        let source = try ExtraChart()
        for suffix in [[1, 120] + target, target] {
            _ = try source.check(.words(start + [1, 0xffffffff] + suffix + end), accept: false, why: "时间有负数")
        }
    }

    @Test func reverse() throws {
        let source = try ExtraChart()
        let prefix = start + [1, 120, 1, 80, 1, 110]
        for event in [[0], target, [24, 1, 0xffffffff], [25], [26, 0, 1], [28, 1, 0], [32], [58, 400], [65, 1], [73, 1], [83, 0, 1]] {
            let suffix = event == [0] ? [] : [1, 120] + target + end
            _ = try source.check(.words(prefix + event + suffix), accept: false, why: "音符或歌词时间倒退")
        }
    }

    @Test func visual() throws {
        let source = try ExtraChart()
        for (commands, message) in [([1, 100], "空段时间回退"), ([2, 0, 0, 0, 0], "只有画面时间回退")] {
            let words = start + [1, 120, 1, 80] + commands + [1, 120] + target + end
            _ = try source.check(.words(words), accept: true, why: message)
            let folder = source.folder
            let row = try receiveSongs(source.fixture, folder)["songs"].items[0]
            try source.fixture.library.apply(mounted: [])
            let table = try appliedFolder(source.fixture.mods).appendingPathComponent("tables/roster.tsv")
            let roster = try String(contentsOf: table, encoding: .utf8)
            #expect(try roster.contains(row["revision"].text))
            let file = try appliedFile(source.fixture.mods, switchRoot + "script/pv_983_hard.dsc")
            let result = try chartCommands(Data(contentsOf: file))
            let times = commands[0] == 1 ? [0, 120, 80, 100, 120, 100000] : [0, 120, 80, 120, 100000]
            #expect(try result.filter { $0.op == 1 }.map { try $0.words.word(4) } == times)
        }
    }

    @Test func button() throws {
        let source = try ExtraChart()
        for type in [8, 10] {
            var other = target
            other[1] = type
            _ = try source.check(.words(start + target + other + end), accept: false, why: "有不支持的音符")
        }
        var other = target
        other[2] = 500000
        let words = start + [58, 10, 24, 0xfffffffe, 1] + other + end
        let notes = try source.check(.words(words), accept: true, why: "飞行时间")
        #expect(notes.contains { $0.contains("位置或轨迹") })
        #expect(notes.contains { $0.contains("歌词编号或颜色") })
        _ = try receiveSongs(source.fixture, source.folder)
        try source.fixture.library.apply(mounted: [])
        let file = try appliedFile(source.fixture.mods, switchRoot + "script/pv_983_hard.dsc")
        let events = try chartCommands(Data(contentsOf: file))
        #expect(events.contains { $0.words == .words(other) })
        #expect(events.contains { $0.words == .words([24, 0xfffffffe, 1]) })
    }
}

extension AndroidSongTests {
    // U04、U05、S01、S02、T03。新歌表最后一行借用旧谱；下一次只给这张谱，仍按同一张表查找。
    @Test func updatedTable() throws {
        let f = try DeviceFixture(), original = try f.pack("kept", charts: [1])
        let song = original.appendingPathComponent(baseChart)
        let a = try Data(contentsOf: song)
        var b = a
        b.put(48, [120002])
        let borrowed = "rom/script/pv_820_normal.dsc"
        try b.writeFile(original.appendingPathComponent(borrowed))
        let old = try receiveSongs(f, original)
        try f.library.apply(mounted: [])
        let oldResult = try appliedFolder(f.mods)
        let fresh = try f.folder("fresh"), patch = try f.folder("patch")
        let config = try Data(contentsOf: original.appendingPathComponent("config.toml"))
        for dir in [fresh, patch] { try config.write(to: dir.appendingPathComponent("config.toml")) }
        let table = try Data(contentsOf: original.appendingPathComponent(tableName))
        let replacement = "pv_101.difficulty.easy.0.script_file_name=\(borrowed.uppercased())"
        try (table + Data("\n坏行\n\(replacement)\n".utf8)).writeFile(fresh.appendingPathComponent(tableName))
        let audio = "rom/sound/song/pv_101.ogg"
        try Data(contentsOf: original.appendingPathComponent(audio)).writeFile(fresh.appendingPathComponent(audio))
        let first = try receiveSongs(f, fresh)
        #expect(try first["updateRule"].text == "U04")
        #expect(try first["notes"].strings.contains { $0.contains("已跳过第") })
        #expect(try first["notes"].strings.contains { $0.contains("script_file_name 重复") })
        #expect(try first["songs"].items[0]["revision"].text == easyB)
        #expect(try appliedFolder(f.mods) == oldResult)
        let view = try AndroidStorage(f.library).load(first["input"].text)
        #expect(try view.files[borrowed]?.from == old["input"].text)
        #expect(try view.files[tableName]?.from == first["input"].text)
        try f.library.apply(mounted: [])
        let firstResult = try appliedFolder(f.mods)
        let roster = "tables/roster.tsv"
        #expect(try String(contentsOf: firstResult.appendingPathComponent(roster), encoding: .utf8).contains(easyB))
        let url = try appliedFile(f.mods, switchRoot + "sound/song/pv_983.ogg")

        try a.writeFile(patch.appendingPathComponent(borrowed))
        let next = try receiveSongs(f, patch)
        #expect(try next["updateRule"].text == "U05")
        #expect(try next["songs"].items[0]["revision"].text == easyA)
        #expect(try appliedFolder(f.mods) == firstResult)
        let reopened = try AndroidStorage(f.library).load(next["input"].text)
        #expect(try reopened.files[tableName]?.from == first["input"].text)
        #expect(try reopened.files[audio]?.from == first["input"].text)
        #expect(try reopened.files[borrowed]?.from == next["input"].text)
        try f.library.apply(mounted: [])
        let last = try appliedFolder(f.mods)
        #expect(try String(contentsOf: last.appendingPathComponent(roster), encoding: .utf8).contains(easyA))
        #expect(try appliedFile(f.mods, switchRoot + "sound/song/pv_983.ogg") == url)

        // 反向核对。完整包前面的旧引用已经被末行改写，不能因此再走 U04 留住多余的谱。
        let full = try f.pack("full", charts: [2])
        try config.write(to: full.appendingPathComponent("config.toml"))
        try rewriteTable(full) { replacement + "\n" + $0 }
        let replaced = try receiveSongs(f, full)
        #expect(replaced.get("updateRule") == nil)
        #expect(try replaced["songs"].items[0]["revision"].text == easyB)
        let cleared = try AndroidStorage(f.library).load(replaced["input"].text)
        #expect(cleared.files[borrowed] == nil)
    }
}
