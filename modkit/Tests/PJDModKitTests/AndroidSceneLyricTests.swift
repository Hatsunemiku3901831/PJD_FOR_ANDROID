import Foundation
import Testing
@testable import PJDModKit

// 自制谱 S 的最后一个 TIME 之前插入六条带颜色的歌词。两档的指令时间交错。
private func sceneWords(_ level: Int, _ ids: [Int]) -> Data {
    var data = Data(sceneChart.dropLast(16))
    for (i, id) in ids.enumerated() {
        data += Data.words([1, (i + 1) * 100 + level * 50, 24, Int(UInt32(truncatingIfNeeded: id)),
                            0xff123400 + level * 0x100 + i])
    }
    return data + sceneChart.suffix(16)
}

struct AndroidSceneLyricTests {
    @Test func sceneLyrics() throws {
        let pack = try SceneFixture("sceneLyrics")
        pack.songs(["field.01.stage=STG_OFFICIAL", "difficulty.hard.length=1",
                    "difficulty.hard.0.edition=0", "difficulty.hard.0.level=PV_LV_01_0",
                    "difficulty.hard.0.script_file_name=rom/script/pv_101_hard.dsc"])
        let lines = [("000", "甲", "A", "a"), ("009", "乙", "B", "b"),
                     ("014", "甲乙", "AB", "ab"), ("200", "乙", "B", "b")]
        for (n, line, en, ro) in lines {
            pack.songs(["lyric.\(n)=\(line)", "lyric_en.\(n)=\(en)", "lyric_cn.\(n)=\(line)", "lyric_ro.\(n)=\(ro)"])
        }
        try pack.put("script/pv_101_easy.dsc", sceneWords(0, [0, -1, 5, 9, 200, 14]))
        try pack.put("script/pv_101_hard.dsc", sceneWords(1, [200, 14, 9, 5, 0, -1]))
        let revision = "f9d965a867b80cf75c994e2dc020fcc4197da0b2de41be7279c2d98ab2bd5efc"
        try pack.check("3d", revision: revision)
        #expect(try pack.bytes("script/pv_983_easy_3d.dsc") == sceneWords(0, [1, 0, 0, 2, 2, 3]))
        #expect(try pack.bytes("script/pv_983_hard_3d.dsc") == sceneWords(1, [2, 3, 2, 0, 1, 0]))
        let fields = try looseProperties(pack.bytes("dlc_patch_pv_db.txt"))
        let used = fields.filter { $0.key.hasPrefix("pv_983.lyric") }
        var expected = SongFields()
        for (key, values) in [("lyric", ["甲", "乙", "甲乙"]), ("lyric_en", ["A", "B", "AB"]),
                              ("lyric_cn", ["甲", "乙", "甲乙"]), ("lyric_ro", ["a", "b", "ab"])] {
            for (i, value) in values.enumerated() { expected["pv_983.\(key).00\(i + 1)"] = value }
        }
        #expect(used == expected)
        #expect(try String(decoding: voiceRoster(pack.f), as: UTF8.self).contains("\t" + revision + "\t"))
    }

    @Test func rewriteScene() throws {
        let pack = try SceneFixture("rewriteScene"), f = pack.f
        pack.songs(["field.01.stage=STG_OFFICIAL"])
        let original = try pack.receive(), id = try original["id"].text
        let cover = try voiceIntake(f, voice(f, "乙")), owner = try cover["id"].text
        try f.library.setOrder([owner, id])
        let song = try voiceRow(f.library, id)
        #expect(try song["rewrite"].text == owner && song["title"].text == "乙")
        #expect(try song["revision"].text == sceneRevision)
        try pack.verify(f.library, "cover")
        #expect(try String(decoding: voiceRoster(f), as: UTF8.self).contains("\t" + sceneRevision + "\t"))
    }
}

extension AndroidSceneLyricTests {
    @Test func audioRootScene() throws {
        try switchRoots(slots: false)
    }

    @Test func rootSlots() throws {
        try switchRoots(slots: true)
    }

    private func switchRoots(slots: Bool) throws {
        let pack = try SceneFixture(slots ? "rootSlots" : "audioRootScene", count: 0), f = pack.f
        let both = pack.folder
        try Data("id='both'\ninclude=['a','b']\n".utf8).write(to: both.appendingPathComponent("config.toml"))
        let b = try f.pack("second", charts: [2], first: 820)
        let table = b.appendingPathComponent("rom/mod_pv_db.txt")
        let original = try String(contentsOf: table, encoding: .utf8)
        let gift = "rom/sound/song/gift.ogg"
        let first = original.replacing("rom/sound/song/pv_820.ogg", with: gift)
            .replacing("rom/script/pv_820_easy.dsc", with: "rom/script/a.dsc")
        let fields = slots ? "" : "pv_820.field.01.stage=STG_OFFICIAL\n"
        try Data((first + fields).utf8).writeFile(both.appendingPathComponent("a/rom/mod_pv_db.txt"))
        try sceneChart.writeFile(both.appendingPathComponent("a/rom/script/a.dsc"))
        var second = original.replacing("song_name=甲", with: "song_name=乙")
        if slots {
            second = second.replacing("easy.0.", with: "easy.1.").replacing("easy.length=1", with: "easy.length=2")
            try sceneChart.write(to: b.appendingPathComponent("rom/script/pv_820_easy.dsc"))
            let extra = "pv_820.difficulty.easy.0.field.01.stage=STG_OFFICIAL\n"
                + "pv_820.difficulty.easy.1.field.01.stage=STG_SECOND\n"
            try Data(extra.utf8).writeFile(both.appendingPathComponent("a/rom/mod_pv_field.txt"))
        }
        try Data(second.utf8).write(to: table)
        try FileManager.default.createDirectory(at: both.appendingPathComponent("b"), withIntermediateDirectories: false)
        try FileManager.default.copyItem(at: b.appendingPathComponent("rom"), to: both.appendingPathComponent("b/rom"))
        let imported = try pack.receive(), id = try imported["id"].text
        #expect(try imported["songs"].items[0]["title"].text == "乙")
        let provider = try f.folder("music")
        try sine.writeFile(provider.appendingPathComponent(gift))
        let donor = try voiceIntake(f, provider)["id"].text
        for (i, on) in [true, false, true].enumerated() {
            try f.library.setEnabled(donor, enabled: on)
            let lib = DeviceLibrary(root: f.mods, base: f.library.base, catalog: f.library.catalog)
            let row = try voiceRow(lib, id)
            let revision = on || slots ? sceneRevision : "c49d107cdd9e3f3974d338f04eee68bdaa9551c29682a9076625ec2e3e19b82c"
            #expect(try row["title"].text == (on ? "甲" : "乙"))
            #expect(try row["revision"].text == revision && row["slot"].integer == 983)
            try pack.verify(lib, on || slots ? "3d" : "cover", index: i)
            if slots {
                let extra = try looseProperties(pack.bytes("dlc_patch_pv_field.txt"))
                #expect(extra == ["pv_983.difficulty.easy.0.field.01.stage": on ? "STG_OFFICIAL" : "STG_SECOND"])
            }
            #expect(try voiceRoster(f) == Data("983\t\(id)-820/pv-820\t\(revision)\t0\n".utf8))
        }
    }

    @Test func priorStage() throws {
        let pack = try SceneFixture("priorStage"), f = pack.f
        pack.songs(["field.01.stage=STG_OFFICIAL"])
        let id = try pack.receive()["id"].text
        let file = f.mods.appendingPathComponent("Packs/\(id)/pack.json")
        let original = try JSON.readRecord(file.path)
        // K14 已有音轨登记，换底后在内存里重查，不改旧记录。
        try #require(original["songs"].items[0].get("voice") != nil)
        try original.merging(["scene": .bool(false)]).withRecordDigest().save(file.path)
        let stored = try Data(contentsOf: file)
        let fresh = try DeviceFixture(images: "changed")
        defer { withExtendedLifetime(fresh) {} }
        let facts = f.library.base.files.appendingPathComponent("scenes.json")
        try Data(contentsOf: facts).write(to: fresh.library.base.files.appendingPathComponent("scenes.json"))
        let library = DeviceLibrary(root: f.mods, base: fresh.library.base, catalog: fresh.library.catalog)
        #expect(try original["base"].text != library.catalog.manifest)
        try pack.verify(library, "3d")
        let result = try library.importSource(voice(f, "乙"), available: .max, media: f.media, imported: "scene")
        let cover = try result["packs"].items[0]["id"].text
        try library.setOrder([cover, id])
        try pack.verify(library, "cover", index: 1)
        try library.setEnabled(cover, enabled: false)
        try pack.verify(library, "3d", index: 2)
        #expect(try voiceRow(library, id)["revision"].text == sceneRevision)
        #expect(try Data(contentsOf: file) == stored)
    }

    @Test func difficultyRewrite() throws {
        try difficulty(fromCover: false)
    }

    @Test func difficultyCover() throws {
        try difficulty(fromCover: true)
    }

    private func difficulty(fromCover: Bool) throws {
        let pack = try SceneFixture(fromCover ? "difficultyCover" : "difficultyRewrite"), f = pack.f
        let stage = "difficulty.easy.0.field.01.stage=STG_OFFICIAL"
        if !fromCover { pack.songs([stage]) }
        let id = try pack.receive()["id"].text
        let input = try voice(f, "乙", extras: fromCover ? [stage] : [])
        let file = input.appendingPathComponent("rom/mod_pv_db.txt")
        let text = try String(contentsOf: file, encoding: .utf8)
        try Data(text.replacing("easy.0.edition=1", with: "easy.0.edition=0").utf8).write(to: file)
        let cover = try voiceIntake(f, input)["id"].text
        try f.library.setOrder([cover, id])
        let song = try voiceRow(f.library, id)
        #expect(try song["rewrite"].text == cover && song["revision"].text == sceneRevision)
        try pack.verify(f.library, fromCover ? "cover" : "3d")
    }

    @Test func plainSlash() throws {
        let pack = try SceneFixture("plainSlash")
        let file = pack.rom.appendingPathComponent("mod_pv_db.txt")
        let text = try String(contentsOf: file, encoding: .utf8)
        try Data(text.replacing("rom/script/pv_101_easy.dsc", with: #"rom\script\pv_101_easy.dsc"#).utf8).write(to: file)
        try pack.put("pv_field.txt", Data("pv_101.field.01.stage=STG_OFFICIAL\n".utf8))
        try pack.check("3d", revision: sceneRevision)
    }
}

extension AndroidSceneLyricTests {
    @Test func droppedStage() throws {
        let pack = try SceneFixture("droppedStage")
        pack.songs(["field.01.stage=STG_OFFICIAL"])
        pack.field(["difficulty.hard.0.field.01.stage=STG_SECOND"])
        _ = try pack.receive()
        var library = pack.f.library
        library.sceneLimits = try SceneLimits(["stages": .int(1)])
        try pack.verify(library, "3d")
    }

    @Test func shiftedStage() throws {
        let pack = try SceneFixture("shiftedStage")
        let file = pack.rom.appendingPathComponent("mod_pv_db.txt")
        let text = try String(contentsOf: file, encoding: .utf8)
        let shifted = text.replacing("easy.0.", with: "easy.1.").replacing("easy.length=1", with: "easy.length=2")
        try Data(shifted.utf8).write(to: file)
        pack.songs(["difficulty.easy.0.edition=0", "difficulty.easy.0.script_file_name=rom/script/missing.dsc"])
        pack.field(["difficulty.easy.0.field.01.stage=STG_SECOND", "difficulty.easy.1.field.01.stage=STG_OFFICIAL"])
        let row = try pack.receive()["songs"].items[0]
        #expect(try row["revision"].text == sceneRevision)
        var library = pack.f.library
        library.sceneLimits = try SceneLimits(["stages": .int(1)])
        try pack.verify(library, "3d")
    }

    @Test func templateNoBase() throws {
        let pack = try SceneFixture("templateNoBase", sceneBase: false)
        try pack.chart(nil)
        pack.songs(["field.01.stage=STG_OFFICIAL"])
        try pack.check("cover", revision: "e9f272ab37845220ee974babaa9e85006b429b8e1af51acafc7136782e2fa818")
    }

    @Test func rewriteNoBase() throws {
        let pack = try SceneFixture("rewriteNoBase", sceneBase: false), f = pack.f
        pack.songs(["field.01.stage=STG_OFFICIAL"])
        let original = try pack.receive()["id"].text
        let cover = try voiceIntake(f, voice(f, "乙"))["id"].text
        try f.library.setOrder([cover, original])
        #expect(try voiceRow(f.library, original)["rewrite"].text == cover)
        try pack.verify(f.library, "cover")
    }
}

extension AndroidSceneLyricTests {
    private func bothTables(_ folder: URL) throws {
        for (name, text) in [("mod_pv_field.txt", "pv_101.field.01.stage=STG_OFFICIAL\n"),
                             ("pv_field.txt", "pv_101.field.02.stage=STG_SECOND\n")] {
            try Data(text.utf8).writeFile(folder.appendingPathComponent("rom/" + name))
        }
    }

    @Test func fieldRewrite() throws {
        let pack = try SceneFixture("fieldRewrite"), f = pack.f
        try bothTables(pack.folder)
        let original = try pack.receive()["id"].text
        let cover = try voiceIntake(f, voice(f, "乙"))["id"].text
        for (i, order) in [[cover, original], [original, cover], [cover, original]].enumerated() {
            try f.library.setOrder(order)
            if i == 2 { try f.library.setEnabled(cover, enabled: false) }
            #expect(try voiceRow(f.library, original)["title"].text == (i == 0 ? "乙" : "甲"))
            try pack.verify(f.library, "3d", index: i)
            let extra = try looseProperties(pack.bytes("dlc_patch_pv_field.txt"))
            #expect(extra == ["pv_983.field.01.stage": "STG_OFFICIAL", "pv_983.field.02.stage": "STG_SECOND"])
        }
    }

    @Test func fieldCover() throws {
        let pack = try SceneFixture("fieldCover"), f = pack.f
        let original = try pack.receive()["id"].text
        let source = try voice(f, "乙")
        try bothTables(source)
        let cover = try voiceIntake(f, source)["id"].text
        try f.library.setOrder([cover, original])
        #expect(try voiceRow(f.library, original)["rewrite"].text == cover)
        try pack.verify(f.library, "cover")
    }

    @Test func fieldClash() throws {
        let pack = try SceneFixture("fieldClash")
        let data = Data("sample".utf8)
        pack.songs(["field.01.stage=STG_MISSING"])
        pack.field(["field.01.stage=STG_OFFICIAL", "edit=1", "stage_param.0.collision_file=bits.col",
                    "stage_param.0.wind_file=rom/wind_demo"])
        try pack.put("stage_param/bits.col", data)
        try pack.put("wind_demo.txt", data)
        try pack.check("3d", revision: sceneRevision)
        let fields = try looseProperties(pack.bytes("dlc_patch_pv_db.txt"))
        #expect(fields["pv_983.field.01.stage"] == nil && fields["pv_983.use_osage_play_data"] == "false")
        #expect(try pack.bytes("stage_param/bits.col") == data)
        #expect(try pack.bytes("wind_demo.txt") == data)
    }

    @Test func fieldOverCover() throws {
        let pack = try SceneFixture("fieldOverCover"), f = pack.f
        pack.songs(["difficulty.easy.0.field.01.stage=STG_SECOND"])
        pack.field(["field.01.stage=STG_OFFICIAL"])
        let original = try pack.receive()["id"].text
        let cover = try voiceIntake(f, voice(f, "乙", extras: ["field.01.stage=STG_MISSING"]))["id"].text
        try f.library.setOrder([cover, original])
        #expect(try voiceRow(f.library, original)["rewrite"].text == cover)
        try pack.verify(f.library, "3d")
        let db = try looseProperties(pack.bytes("dlc_patch_pv_db.txt"))
        let extra = try looseProperties(pack.bytes("dlc_patch_pv_field.txt"))
        #expect(db["pv_983.difficulty.easy.0.field.01.stage"] == "STG_SECOND")
        #expect(db["pv_983.field.01.stage"] == nil && extra["pv_983.field.01.stage"] == "STG_OFFICIAL")
    }

    @Test func droppedMissing() throws {
        let pack = try SceneFixture("droppedMissing")
        pack.songs(["field.01.stage=STG_OFFICIAL", "difficulty.hard.0.field.01.stage=STG_MISSING"])
        pack.field(["difficulty.hard.0.field.02.stage=STG_LOST"])
        try pack.check("3d", revision: sceneRevision)
    }

    @Test func splitList() throws {
        let pack = try SceneFixture("splitList")
        let list = "field.01.auth_3d_list.", frames = "field.01.auth_3d_frame_list."
        pack.songs(["field.01.stage=STG_OFFICIAL", list + "length=3", list + "0=LIGHT_ONE",
                    list + "1=LOST", frames + "length=3", frames + "0=3", frames + "1=5"])
        pack.field([list + "2=LIGHT_TWO", frames + "2=8"])
        try pack.check("3d", note: "舞台机关", revision: sceneRevision)
        let db = try looseProperties(pack.bytes("dlc_patch_pv_db.txt"))
        let extra = try looseProperties(pack.bytes("dlc_patch_pv_field.txt"))
        #expect(Set(db.keys).isDisjoint(with: extra.keys))
        let all = db.merging(extra) { _, second in second }
        for (name, a, b) in [(list, "LIGHT_ONE", "LIGHT_TWO"), (frames, "3", "8")] {
            let key = "pv_983." + name
            #expect(all[key + "length"] == "2" && all[key + "0"] == a && all[key + "1"] == b)
            #expect(all[key + "2"] == nil)
        }
    }

    @Test func publicStage() throws {
        let pack = try SceneFixture("publicStage"), f = pack.f
        let supply = try SceneFixture("publicAssets", count: 0)
        supply.stageNames = ["STG_SHARED"]
        try supply.stages()
        pack.songs(["field.01.stage=STG_SHARED"])
        let original = try pack.receive()["id"].text
        let provider = try voiceIntake(f, supply.folder)["id"].text
        for (index, order) in [[provider, original], [original, provider]].enumerated() {
            try f.library.setOrder(order)
            try pack.verify(f.library, "3d", index: index)
            let db = try looseProperties(pack.bytes("dlc_patch_pv_db.txt"))
            #expect(db["pv_983.field.01.stage"] == "STG_SHARED")
            let stages = try stageRows(pack.bytes("dlc_patch_stage_data.bin"))
            #expect(stages.map(\.name) == ["STG_SHARED"])
        }
        try f.library.setEnabled(provider, enabled: false)
        try pack.verify(f.library, "cover", note: "缺舞台", index: 2)
    }
}
