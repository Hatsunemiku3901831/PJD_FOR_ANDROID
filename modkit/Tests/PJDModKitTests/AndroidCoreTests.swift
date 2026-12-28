import Foundation
import Testing
@testable import PJDModKit

private let coreName = "Eden Project - Core"
private let voicePath = "sound/song/pv_001_test.ogg"
private let coreLayer = "rom_switch_dlc/dlc_patch/rom/"

private struct MiniCore {
    let play: SceneFixture, source: SceneFixture, library: DeviceLibrary
    let singer: String, core: String
    let font: Data

    init(similar: Bool = false, damaged: Bool = false) throws {
        let play = try SceneFixture("play", first: 701), f = play.f
        let source = try SceneFixture("library", first: 702)
        self.play = play
        self.source = source
        var stock = "pv_001.date=8\npv_001.song_name=乙\npv_002.song_name=乙\n"
        if damaged {
            stock = "pv_001.another_song.0.name=原唱\npv_001.another_song.1.name=原有\npv_001.another_song.length=2\n" + stock
        }
        let base = f.library.base
        try Data(stock.utf8).write(to: base.files.appendingPathComponent("rom/" + databasePath))
        play.songs(["field.01.stage=STG_CORE"])
        singer = try play.receive()["id"].text
        let title = similar ? "Eden Project - CorE" : coreName
        let config = "id='library'\nname='\(title)'\ninclude=['.']\n"
        try Data(config.utf8).write(to: source.folder.appendingPathComponent("config.toml"))
        source.stageNames = ["STG_CORE", "STG_UNUSED"]
        try source.stages()
        try source.put("pv_field.txt", Data("pv_701.field.01.stage=STG_UNUSED\n".utf8))
        try source.put("lang2/jp/str_array.bin", Data([1]))
        try source.put("lang2/mod_str_array.toml", Data("[cn.module]\n1='请勿采用'\n".utf8))
        try source.put("fontmap.farc", Data([2]))
        try Data("bad".utf8).writeFile(source.folder.appendingPathComponent("rom_steam_cn/rom/light_param/a.txt"))
        var db = try String(contentsOf: source.rom.appendingPathComponent("mod_pv_db.txt"), encoding: .utf8)
        db += "pv_001.another_song.0.name=原声\npv_001.date=1000\npv_001.song_name=不要盖掉\n"
        let names = damaged ? ["wrong", "file", "hash", "test"] : ["test"]
        var pins = [JSON]()
        for (i, key) in names.enumerated() {
            let file = "pv_001_\(key).ogg"
            let path = "sound/song/" + file
            let prefix = (key == "wrong" ? "pv_002" : "pv_001") + ".another_song.\(i + 1)."
            db += prefix + "name=另唱\n" + prefix + "song_file_name=rom/" + (key == "file" ? "other.ogg" : path) + "\n"
            try source.put(path, key == "hash" ? Data([3]) : sine)
            pins.append(.array([.int(1), .string(file), .string(sha256(sine))]))
        }
        db += "pv_001.another_song.length=\(names.count + 1)\n"
        try source.put("mod_pv_db.txt", Data(db.utf8))
        let catalog = try DeviceCatalog(base, font: f.library.catalog.font, sprites: f.library.catalog.sprites, coreVoices: pins)
        library = DeviceLibrary(root: f.mods, base: base, catalog: catalog)
        try library.apply(mounted: [])
        font = try Data(contentsOf: appliedFile(f.mods, switchRoot + "fontmap.farc"))
        let pack = try voiceIntake(f, source.folder)
        core = try pack["id"].text
        if similar {
            #expect(pack.get("kind") == nil)
            try #require(pack["songs"].items.contains { try $0["original"].integer == 702 && $0["status"].text == "ok" })
        } else {
            #expect(try pack["kind"].text == "素材库")
            #expect(pack.get("labels") == nil)
            #expect(try pack["songs"].items.isEmpty)
            #expect(try pack["notes"].strings.filter { $0.contains("自带谱") } == ["Core 里有 1 首自带谱面的歌，没有列出"])
        }
    }

    func use(_ enabled: Bool, damaged: Bool = false) throws {
        let preview = try library.list()["pv"]
        try library.apply(mounted: [])
        let state = try library.list()
        let actual = try state["pv"]
        if let pack = try state["packs"].items.first(where: { try $0["id"].text == core }) {
            let notes = try pack["notes"].strings
            if enabled {
                #expect(notes.contains("已使用 Core 的场景素材"))
                #expect(notes.contains("为 1 首原版歌增加了 1 条另唱"))
            } else {
                #expect(notes.contains("已恢复原版另唱列表"))
            }
        }
        #expect(try preview.matches(actual))
        #expect(try actual[singer + "-701"]["shown"].text == (enabled ? "3d" : "cover"))
        let database = try Data(contentsOf: appliedFile(library.root, databasePath))
        let row = try parsePV(database, "PV001", only: 1).songs[1]!
        #expect(row["song_name"] == "乙")
        #expect(row["date"] == (enabled ? "9" : "8"))
        let map = try String(contentsOf: appliedFolder(library.root).appendingPathComponent("files.map"), encoding: .utf8)
        // 本歌自己要补字。字库必须和没导入 Core 时完全相同。
        #expect(try Data(contentsOf: appliedFile(library.root, switchRoot + "fontmap.farc")) == font)
        #expect(!map.contains("light_param/a.txt") && !map.contains("pv_field.txt"))
        if enabled {
            let stages = try stageRows(play.bytes("dlc_patch_stage_data.bin"))
            #expect(stages.map(\.name) == ["STG_CORE"])
            #expect(row["another_song.0.name"] == (damaged ? "原唱" : "原声"))
            if damaged { #expect(row["another_song.1.name"] == "原有") }
            #expect(row["another_song.length"] == (damaged ? "3" : "2"))
            let index = damaged ? 2 : 1
            #expect(row["another_song.\(index).song_file_name"] == "rom/" + voicePath)
            #expect(try Data(contentsOf: appliedFile(library.root, switchRoot + voicePath)) == sine)
        } else {
            #expect(!map.contains(voicePath) && !map.contains("stg_core") && row["another_song.length"] == nil)
        }
    }
}

// 对比完整应用目录及缓存的内容。额外给转换件留修改时间标记，字节相同也不能重转。
private func snapshot(_ mods: URL) throws -> SongFields {
    let folder = try appliedFolder(mods)
    var result = SongFields()
    for path in try inventory(folder.path) { result[path] = try digest(folder.appendingPathComponent(path).path) }
    return result
}

struct AndroidCoreTests {
    @Test func mini() throws {
        let fixture = try MiniCore()
        try fixture.use(true)
    }

    @Test func similar() throws {
        let fixture = try MiniCore(similar: true)
        try fixture.library.apply(mounted: [])
        let db = try Data(contentsOf: appliedFile(fixture.library.root, databasePath))
        #expect(try parsePV(db, "official", only: 1).songs[1]?["another_song.length"] == nil)
    }

    @Test func badPins() throws {
        let fixture = try MiniCore(damaged: true)
        try fixture.use(true, damaged: true)
        let notes = try fixture.library.list()["packs"].items[1]["notes"].strings
        for key in ["wrong", "file", "hash"] {
            #expect(notes.filter { $0.contains("pv_001_\(key).ogg") }.count == 1)
        }
    }

    @Test func toggle() throws {
        let fixture = try MiniCore(), library = fixture.library
        try fixture.use(true)
        let first = try snapshot(library.root), roster = try voiceRoster(fixture.play.f)
        let model = try appliedFile(library.root, coreLayer + "objset/stg_core.farc")
        let when = Date(timeIntervalSince1970: 1000000000)
        try FileManager.default.setAttributes([.modificationDate: when], ofItemAtPath: model.path)
        var disabled: SongFields?
        for _ in 0..<10 {
            try library.setEnabled(fixture.core, enabled: false)
            try fixture.use(false)
            #expect(try voiceRoster(fixture.play.f) == roster)
            let off = try snapshot(library.root)
            if let disabled { #expect(off == disabled) } else { disabled = off }
            try library.setEnabled(fixture.core, enabled: true)
            try fixture.use(true)
            #expect(try snapshot(library.root) == first)
            #expect(try model.resourceValues(forKeys: [.contentModificationDateKey]).contentModificationDate == when)
        }
    }

    @Test func remove() throws {
        let fixture = try MiniCore(), library = fixture.library
        try library.setOrder([fixture.core, fixture.singer])
        try fixture.use(true)
        try library.delete(fixture.core)
        try fixture.use(false)
    }

    @Test func official() throws {
        #expect(try voiceFiles(true).count == 10)
        guard let name = ProcessInfo.processInfo.environment["PJD_SCENE_SAMPLE"] else { return }
        let request = try JSON.read(name)
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let out = URL(fileURLWithPath: name).deletingLastPathComponent()
        let mods = root.appendingPathComponent("mods"), media = root.appendingPathComponent("media")
        for dir in [mods, media] { try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true) }
        let library = try DeviceLibrary(mods: mods, base: URL(fileURLWithPath: request["base"].text))
        try library.apply(mounted: [])
        let empty = try snapshot(mods)
        let folder = try URL(fileURLWithPath: request["source"].text)
        let start = Date()
        let imported = try library.importSource(folder, available: .max, media: media, imported: "sample")
        let elapsed = -start.timeIntervalSinceNow
        print("完整 Core 从空库收包与索引用时 \(elapsed) 秒")
        try #require(imported["packs"].items.count == 1)
        let pack = try imported["packs"].items[0]
        try #require(pack["result"].text == "imported", "\(pack.get("reason")?.pythonString ?? "")")
        let id = try pack["id"].text
        try library.apply(mounted: [])
        try library.list().save(out.appendingPathComponent("official.json").path)
        let map = try appliedFolder(mods).appendingPathComponent("files.map")
        try Data(contentsOf: map).writeFile(out.appendingPathComponent("files.map"))
        try Data(contentsOf: appliedFile(mods, databasePath)).writeFile(out.appendingPathComponent("pv_db.txt"))
        #expect(try Data(contentsOf: appliedFolder(mods).appendingPathComponent("tables/roster.tsv")).isEmpty)
        try library.setEnabled(id, enabled: false)
        try library.apply(mounted: [])
        #expect(try snapshot(mods) == empty)
        for name in try request["paired"].strings {
            let source = URL(fileURLWithPath: name)
            let report = try library.importSource(source, available: .max, media: media, imported: "sample")
            try #require(report["packs"].items.count == 1)
            try #require(report["packs"].items[0]["result"].text == "imported", "\(name) 导入失败")
        }
        try paired(library, id: id, out: out)
    }

    // 两包同开。每种选择的首次应用都从路径表、成绩表和实际歌表留证。
    private func paired(_ library: DeviceLibrary, id: String, out: URL) throws {
        let mods = library.root, marker = Date(timeIntervalSince1970: 1000000000)
        func publish(_ enabled: Bool, evidence: String? = nil) throws -> SongFields {
            try library.setEnabled(id, enabled: enabled)
            let preview = try evidence == nil ? nil : library.list()["pv"]
            let start = Date()
            try library.apply(mounted: [])
            if let evidence, let preview {
                let dir = out.appendingPathComponent(evidence)
                let state = try library.list()
                #expect(try preview.matches(state["pv"]))
                try state.save(dir.appendingPathComponent("state.json").path)
                let folder = try appliedFolder(mods)
                for item in ["files.map", "tables/roster.tsv"] {
                    try Data(contentsOf: folder.appendingPathComponent(item)).writeFile(dir.appendingPathComponent(item))
                }
                try Data(contentsOf: appliedFile(mods, databasePath)).writeFile(dir.appendingPathComponent("pv_db.txt"))
                let current = try JSON.read(mods.appendingPathComponent("current").path)
                let scene = try mods.appendingPathComponent("cache/\(current["cache"].text)/ready/scenes/" + id)
                if enabled {
                    let part = try JSON.read(scene.appendingPathComponent("part.json").path)
                    let records = try part["files"].pairs
                    let bytes = try records.reduce(0) { try $0 + $1.1["bytes"].integer }
                    print("两包场景用 Core \(records.count) 件，\(bytes) 字节，首次应用及取证 \(-start.timeIntervalSinceNow) 秒")
                } else {
                    #expect(!exists(scene))
                }
            }
            return try snapshot(mods)
        }
        let full = try publish(true, evidence: "on")
        let key = try JSON.read(mods.appendingPathComponent("current").path)["cache"].text
        let cache = mods.appendingPathComponent("cache/" + key)
        let files = try inventory(cache.path).map { cache.appendingPathComponent($0) }
        let converted = files.filter { $0.path.contains("/ready/scenes/" + id + "/files/") }
        try #require(!converted.isEmpty)
        for file in converted {
            try FileManager.default.setAttributes([.modificationDate: marker], ofItemAtPath: file.path)
        }
        let initial = try files.map { try digest($0.path) }
        var disabled: SongFields?
        for step in 0..<10 {
            let off = try publish(false, evidence: step == 0 ? "off" : nil)
            if let disabled { #expect(off == disabled) } else { disabled = off }
            #expect(try publish(true) == full)
            #expect(try JSON.read(mods.appendingPathComponent("current").path)["cache"].text == key)
            for file in converted {
                #expect(try file.resourceValues(forKeys: [.contentModificationDateKey]).contentModificationDate == marker)
            }
        }
        let final = try files.map { try digest($0.path) }
        #expect(initial == final)
    }
}
