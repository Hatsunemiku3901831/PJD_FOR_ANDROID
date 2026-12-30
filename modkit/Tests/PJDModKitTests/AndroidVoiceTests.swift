import Foundation
import Testing
@testable import PJDModKit

@discardableResult
func voiceIntake(_ f: DeviceFixture, _ folder: URL) throws -> JSON {
    let answer = try f.library.importSource(folder, available: .max, media: f.media, imported: "fixture")
    let row = try #require(answer["packs"].items.first)
    try #require(row["result"].text != "rejected")
    return row
}

func voiceRoster(_ f: DeviceFixture) throws -> Data {
    try Data(contentsOf: appliedFolder(f.mods).appendingPathComponent("tables/roster.tsv"))
}

func voiceRow(_ library: DeviceLibrary, _ id: String) throws -> JSON {
    let doc = try #require(library.list()["packs"].items.first { try $0["id"].text == id })
    return try #require(doc["songs"].items.first)
}

private func table(_ f: DeviceFixture, slot: Int = 101) throws -> SongFields {
    let file = try appliedFile(f.mods, databasePath)
    return try #require(parsePV(Data(contentsOf: file), "歌表").songs[slot])
}

private func change(_ folder: URL, from: String, to: String) throws {
    let db = folder.appendingPathComponent("rom/mod_pv_db.txt")
    let text = try String(contentsOf: db, encoding: .utf8)
    try Data(text.replacing(from, with: to).utf8).write(to: db)
}

func voice(_ f: DeviceFixture, _ name: String, pv: Int = 101, bad: Bool = false,
           charts: Bool = false, extras: [String] = []) throws -> URL {
    let root = try f.pack(name, charts: [charts ? 1 : 2], badAudio: bad ? pv : nil, fields: extras, first: pv)
    // 自制底的字库只有甲和乙。包标题仍按原名，歌名也能区分三份。
    let title = name == "丙" ? "甲乙" : name == "乙" ? "乙" : "甲"
    try change(root, from: "song_name=甲", to: "song_name=" + title)
    if !charts {
        try change(root, from: "_easy.dsc", to: "_absent.dsc")
        try change(root, from: "easy.0.edition=0", to: "easy.0.edition=1")
    }
    return root
}

private func alternate(_ name: String, file: String = "take.ogg") -> [String] {
    ["another_song.0.name=首唱", "another_song.1.name=" + name,
     "another_song.1.song_file_name=rom/sound/song/" + file, "another_song.length=2"]
}

private let mainFile = "rom/sound/song/pv_101.ogg"
private let runtimeFile = "rom_switch/rom/sound/song/pv_101.ogg"
private let runtimeAlt = "rom_switch/rom/sound/song/pv_101_alt.ogg"

struct AndroidVoiceTests {
    @Test func independentTrack() throws {
        let f = try DeviceFixture(), path = "rom/sound/song/other.ogg"
        let client = try voice(f, "借用", charts: true)
        try change(client, from: mainFile, to: path)
        let provider = try voice(f, "供给", charts: true, extras: [
            "performer.0.chara=MIK", "performer.0.costume=100", "performer.0.pv_costume=101",
        ])
        try change(provider, from: mainFile, to: path)
        try sine.writeFile(provider.appendingPathComponent(path))
        let first = try voiceIntake(f, client), second = try voiceIntake(f, provider)
        let id = try first["id"].text, owner = try second["id"].text
        let rejected = try voiceRow(f.library, owner)
        #expect(try rejected["status"].text == "rejected")
        #expect(try rejected["reason"].text.contains("pv_costume"))
        let song = try voiceRow(f.library, id)
        try #require(song["status"].text == "ok")
        #expect(try song["audio"].items.first?["owner"].text == owner)
        try f.library.apply(mounted: [])
        let source = try "files/\(second["input"].text)/data/" + path
        #expect(try appliedFile(f.mods, runtimeFile) == f.mods.appendingPathComponent(source))
        let roster = try voiceRoster(f)
        try f.library.setEnabled(owner, enabled: false)
        #expect(try voiceRow(f.library, id)["status"].text == "rejected")
        try f.library.setEnabled(owner, enabled: true)
        try f.library.apply(mounted: [])
        #expect(try voiceRoster(f) == roster)
    }

    @Test func above() throws {
        let f = try DeviceFixture()
        let original = try voice(f, "乙", charts: true, extras: alternate("原版"))
        let cover = try voice(f, "甲", extras: alternate("改写"))
        for folder in [original, cover] {
            try sine.writeFile(folder.appendingPathComponent("rom/sound/song/take.ogg"))
        }
        let movie = "rom/movie/pv_101.usm"
        try DeviceMovieTests().vp9().writeFile(cover.appendingPathComponent(movie))
        let art = "rom/2d/spr_sel_pv101.farc"
        let texture = texture(4, 4, 2, Data.words(Array(repeating: 0xff00ffff, count: 16)))
        let rect = rectangle(0, 0, 0, 4, 4, 4, 4)
        let data = spriteData([("MERGE_D5COMP_0", texture), ("MERGE_D5COMP_1", texture)],
                              ["BG","JK","LOGO"].map { ("SONG_\($0)101", rect) })
        try farcPack("spr_sel_pv101.bin", data).write(to: cover.appendingPathComponent(art))
        let b = try voiceIntake(f, original), bid = try b["id"].text
        let base = try b["songs"].items[0]
        try f.library.apply(mounted: [])
        let expected = try voiceRoster(f)
        let a = try voiceIntake(f, cover), aid = try a["id"].text
        for (order, owner, title, label) in [([aid, bid], a, "甲", "改写"), ([bid, aid], b, "乙", "原版")] {
            try f.library.setOrder(order)
            let actual = try voiceRow(f.library, bid)
            for key in ["id", "slot", "revision", "charts"] { #expect(try actual[key].matches(base[key])) }
            #expect(try actual["title"].text == title)
            try f.library.apply(mounted: [])
            #expect(try voiceRoster(f) == expected)
            let db = try table(f)
            #expect(db["song_name"] == title)
            #expect(db["another_song.1.name"] == label)
            #expect(db["difficulty.easy.0.edition"] == "0")
            let path = try "files/\(owner["input"].text)/data/"
            for (game, stored) in [(runtimeFile, mainFile), (runtimeAlt, "rom/sound/song/take.ogg")] {
                #expect(try appliedFile(f.mods, game) == f.mods.appendingPathComponent(path + stored))
            }
            if title == "甲" {
                #expect(try appliedFile(f.mods, "rom_switch/rom/movie/pv_101.mp4") == f.mods.appendingPathComponent(path + movie))
            }
            let song = try base["id"].text, cache = try AndroidPreview(f.library).key
            let output = f.mods.appendingPathComponent("cache/\(cache)/ready/songs/\(song)/art/cover.farc")
            let source = try inspectedPack(title == "甲" ? cover : original)
            #expect(try Data(contentsOf: output) == deviceArt(source.files, pv: 101).cover)
        }
    }

    @Test func below() throws {
        let f = try DeviceFixture()
        let a = try voiceIntake(f, voice(f, "甲"))["id"].text
        let b = try voiceIntake(f, voice(f, "乙", charts: true))["id"].text
        let third = try voice(f, "丙", extras: alternate("丙的另唱"))
        try sine.writeFile(third.appendingPathComponent("rom/sound/song/take.ogg"))
        let c = try voiceIntake(f, third)["id"].text
        for (order, winner, loser) in [([a, c, b], "甲", c), ([c, a, b], "丙", a), ([b, a, c], "乙", a)] {
            try f.library.setOrder(order)
            let expected = "翻唱被《\(winner)》盖住，拖到它上面才生效"
            #expect(try voiceRow(f.library, loser)["reason"].text == expected)
            if winner == "乙" { #expect(try voiceRow(f.library, c)["reason"].text == expected) }
            try f.library.apply(mounted: [])
            let db = try table(f)
            #expect(db["song_name"] == (winner == "丙" ? "甲乙" : winner))
            #expect(db["another_song.1.name"] == (winner == "丙" ? "丙的另唱" : nil))
        }
    }

    @Test func waiting() throws {
        let f = try DeviceFixture()
        let a = try voiceIntake(f, voice(f, "甲"))["id"].text
        let c = try voiceIntake(f, voice(f, "丙", pv: 108))["id"].text
        func waiting() throws {
            let row = try voiceRow(f.library, a)
            #expect(try row["reason"].text.contains("这是给别的歌用的翻唱，先导入原来的歌曲包"))
            #expect(try row["slot"].matches(.null))
            try f.library.apply(mounted: [])
            #expect(try voiceRoster(f).isEmpty)
        }
        for order in [[a, c], [c, a]] {
            try f.library.setOrder(order)
            try waiting()
        }
        let b = try voiceIntake(f, voice(f, "乙", charts: true))["id"].text
        let ledger = try Data(contentsOf: f.mods.appendingPathComponent("ledger.json"))
        for enabled in [true, false, true] {
            try f.library.setEnabled(b, enabled: enabled)
            if !enabled { try waiting(); continue }
            #expect(try voiceRow(f.library, b)["rewrite"].text == a)
            try f.library.apply(mounted: [])
            #expect(try table(f)["song_name"] == "甲")
        }
        try f.library.delete(b)
        try waiting()
        #expect(try Data(contentsOf: f.mods.appendingPathComponent("ledger.json")) == ledger)
    }

    @Test func official() throws {
        let f = try DeviceFixture()
        let a = try voiceIntake(f, voice(f, "甲", pv: 1))["id"].text
        let c = try voiceIntake(f, voice(f, "丙", pv: 2))["id"].text
        for order in [[a, c], [c, a]] {
            try f.library.setOrder(order)
            #expect(try voiceRow(f.library, a)["reason"].text.contains("没有改动原版歌曲"))
            try f.library.apply(mounted: [])
            #expect(try voiceRoster(f).isEmpty)
        }
        let b = try voiceIntake(f, voice(f, "乙", pv: 1, charts: true))["id"].text
        for (order, title) in [([a, b, c], "甲"), ([b, a, c], "乙")] {
            try f.library.setOrder(order)
            try f.library.apply(mounted: [])
            #expect(try table(f, slot: 24575)["song_name"] == title)
            #expect(try table(f, slot: 1)["song_name"] == "乙")
            #expect(try String(decoding: voiceRoster(f), as: UTF8.self).hasPrefix("24575\t\(b)-1/pv-1\t"))
        }
    }

    @Test func invalidCover() throws {
        let f = try DeviceFixture()
        let wrong = try voice(f, "坏谱", charts: true)
        try Data([0, 1]).write(to: wrong.appendingPathComponent("rom/script/pv_101_easy.dsc"))
        let broken = try voiceIntake(f, wrong)["id"].text
        let bad = try voiceIntake(f, voice(f, "坏声", bad: true))["id"].text
        let good = try voiceIntake(f, voice(f, "甲"))["id"].text
        let base = try voiceIntake(f, voice(f, "乙", charts: true))["id"].text
        #expect(try voiceRow(f.library, broken)["status"].text == "rejected")
        #expect(try voiceRow(f.library, bad)["reason"].text.contains("主音轨损坏"))
        #expect(try voiceRow(f.library, base)["rewrite"].text == good)
        try f.library.setEnabled(good, enabled: false)
        try f.library.apply(mounted: [])
        #expect(try table(f)["song_name"] == "乙")
    }
}

extension AndroidVoiceTests {
    @Test func media() throws {
        let f = try DeviceFixture(paths: ["sound/song/external.ogg", "sound/song/second.ogg"])
        let path = "rom/sound/song/external.ogg", alt = "rom/sound/song/second.ogg"
        let local = try voice(f, "原包", charts: true, extras: alternate("副", file: "second.ogg"))
        try change(local, from: mainFile, to: path)
        let a = try f.folder("甲源"), b = try f.folder("乙源")
        for root in [a, b] {
            try sine.writeFile(root.appendingPathComponent(path))
            try sine.writeFile(root.appendingPathComponent(alt))
        }
        let first = try voiceIntake(f, a), second = try voiceIntake(f, b)
        let aid = try first["id"].text, bid = try second["id"].text
        let base = try voiceIntake(f, local), id = try base["id"].text
        #expect(try first["songs"].items.isEmpty && second["songs"].items.isEmpty)
        let roster = Data("101\t\(id)-101/pv-101\te9f272ab37845220ee974babaa9e85006b429b8e1af51acafc7136782e2fa818\t0\n".utf8)
        func check(_ provider: JSON?) throws {
            let library = DeviceLibrary(root: f.mods, base: f.library.base, catalog: f.library.catalog)
            try library.apply(mounted: [])
            #expect(try voiceRoster(f) == roster)
            let preview = try AndroidPreview(library)
            #expect(!preview.pending)
            let keys = try preview.active.map { try $0["id"].text }
            let cached = try AndroidCache(f.mods.appendingPathComponent("cache/" + preview.key), ids: keys)
            let restored = try AndroidPreview(library, restoring: cached.packs)
            #expect(restored.key == preview.key)
            if let provider {
                let prefix = try "files/\(provider["input"].text)/data/"
                #expect(try appliedFile(f.mods, runtimeFile) == f.mods.appendingPathComponent(prefix + path))
                #expect(try appliedFile(f.mods, runtimeAlt) == f.mods.appendingPathComponent(prefix + alt))
                #expect(try restored.sources().packs.contains { $0.input.id == (try provider["id"].text) })
            } else {
                let fields = try table(f)
                #expect(fields["song_file_name"] == path)
                #expect(fields["another_song.1.song_file_name"] == alt)
                let map = try String(contentsOf: appliedFolder(f.mods).appendingPathComponent("files.map"), encoding: .utf8)
                #expect(!map.contains(".ogg"))
            }
        }
        try check(first)
        try f.library.setOrder([bid, aid, id])
        try check(second)
        try f.library.setEnabled(bid, enabled: false)
        try check(first)
        try f.library.setEnabled(aid, enabled: false)
        try check(nil)
        try f.library.setEnabled(bid, enabled: true)
        try sine.writeFile(local.appendingPathComponent(path))
        try sine.writeFile(local.appendingPathComponent(alt))
        try check(voiceIntake(f, local))
        try Data([255]).write(to: local.appendingPathComponent(path))
        try voiceIntake(f, local)
        #expect(try voiceRow(f.library, id)["reason"].text.contains("主音轨损坏"))
    }

    @Test func baseChange() throws {
        let main = "sound/song/Stock.ogg", alt = "sound/song/PV_985_alT.ogg"
        let f = try DeviceFixture(paths: [main, alt], images: "both")
        let one = try DeviceFixture(paths: [main], images: "one")
        let none = try DeviceFixture(paths: [], images: "none")
        let source = try voice(f, "借官方", charts: true, extras: alternate("副", file: "pv_985_alt.ogg"))
        try change(source, from: mainFile, to: "rom/sound/song/stock.ogg")
        let id = try voiceIntake(f, source)["id"].text
        let record = f.mods.appendingPathComponent("Packs/\(id)/pack.json")
        let before = try Data(contentsOf: record)
        var roster: Data?, keys = Set<String>()
        for (base, count) in [(f, 2), (one, 1), (none, 0), (f, 2)] {
            let library = DeviceLibrary(root: f.mods, base: base.library.base, catalog: base.library.catalog)
            let row = try voiceRow(library, id)
            try library.apply(mounted: [])
            let preview = try AndroidPreview(library)
            keys.insert(preview.key)
            #expect(!preview.pending)
            #expect(try Data(contentsOf: record) == before)
            let actual = try voiceRoster(f)
            if count == 0 {
                #expect(try row["reason"].text.contains("没有找到主音轨"))
                #expect(actual.isEmpty)
                continue
            }
            if roster == nil { roster = actual }
            #expect(roster == actual && !actual.isEmpty)
            let fields = try table(f)
            #expect(fields["song_file_name"] == "rom/" + main)
            #expect(fields["another_song.length"] == String(count))
            #expect(fields["another_song.1.song_file_name"] == (count == 1 ? nil : "rom/" + alt))
            let map = try String(contentsOf: appliedFolder(f.mods).appendingPathComponent("files.map"), encoding: .utf8)
            #expect(!map.lowercased().contains(".ogg"))
        }
        #expect(keys.count == 3)
    }

    @Test func alternates() throws {
        let f = try DeviceFixture()
        var fields = ["another_song.0.name=首唱", "another_song.length=6", "ex_song.length=1",
                      "ex_song.0.song_file_name=rom/sound/song/auto.ogg", "sabi.start_time=3", "sabi.play_time=9"]
        let names = ["pv_999_x.ogg", "WEIRD.OgG", "pv_999_x.ogg", "pv_500_alpha.ogg", "last.ogg"]
        for (i, name) in names.enumerated() {
            let prefix = "another_song.\(i + 1)."
            fields += [prefix + "name=第\(i + 1)", prefix + "name_en=alt \(i + 1)",
                       prefix + "song_file_name=rom/sound/song/" + name]
        }
        let source = try voice(f, "原歌", charts: true, extras: fields)
        for name in ["pv_999_x.ogg", "weird.OGG", "pv_1500_alpha.ogg", "last.ogg", "auto.ogg"] {
            try sine.writeFile(source.appendingPathComponent("rom/sound/song/" + name))
        }
        let doc = try voiceIntake(f, source), row = try doc["songs"].items[0]
        #expect(try row["pv"]["charts"].strings == ["少了第 4 条另唱，原唱能用"])
        try f.library.apply(mounted: [])
        let result = try table(f)
        #expect(result["another_song.length"] == "5")
        #expect(result["another_song.0.name"] == "首唱")
        #expect(result["sabi.start_time"] == "3" && result["sabi.play_time"] == "9")
        #expect(!result.keys.contains { $0.hasPrefix("ex_song") || $0.hasPrefix("another_song.5.") })
        var files = [URL]()
        for (i, number) in [1, 2, 3, 5].enumerated() {
            let stem = "another_song.\(i + 1)."
            #expect(result[stem + "name"] == "第\(number)")
            #expect(result[stem + "name_en"] == "alt \(number)")
            let ref = try #require(result[stem + "song_file_name"])
            let source = try appliedFile(f.mods, "rom_switch/" + ref)
            #expect(source.lastPathComponent.lowercased() == names[number - 1].lowercased())
            files.append(source)
        }
        #expect(files[0] == files[2])
        #expect(try voiceRoster(f).count > 0)
    }

    @Test func updatedAudio() throws {
        let f = try DeviceFixture()
        let source = try voice(f, "原歌", charts: true)
        let path = "rom/sound/song/foreign.ogg"
        try change(source, from: mainFile, to: path)
        let song = try voiceIntake(f, source), id = try song["id"].text
        #expect(try song["songs"].items[0]["status"].text == "rejected")
        let folder = try f.folder("供给")
        try sine.writeFile(folder.appendingPathComponent(path))
        let first = try voiceIntake(f, folder)
        let donor = try first["id"].text
        try f.library.apply(mounted: [])
        let expected = try voiceRoster(f)
        let original = try appliedFile(f.mods, runtimeFile)
        #expect(!expected.isEmpty)
        let updated = try f.folder("供给")
        let db = "pv_909.song_file_name=rom/sound/song/FOREIGN.ogg\n"
        try Data(db.utf8).writeFile(updated.appendingPathComponent("rom/mod_pv_db.txt"))
        let second = try voiceIntake(f, updated)
        #expect(try second["updateRule"].text == "U04")
        try f.library.apply(mounted: [])
        #expect(try appliedFile(f.mods, runtimeFile) == original)
        let patch = try f.folder("供给")
        try sine.writeFile(patch.appendingPathComponent(path))
        try Data("新".utf8).writeFile(patch.appendingPathComponent("VERSION"))
        let third = try voiceIntake(f, patch)
        #expect(try third["updateRule"].text == "U05")
        #expect(try appliedFile(f.mods, runtimeFile) == original)
        let cache = try JSON.read(f.mods.appendingPathComponent("current").path)["cache"].text
        let prior = try AndroidCache(f.mods.appendingPathComponent("cache/" + cache), ids: [id, donor])
        let restored = try AndroidPreview(f.library, restoring: prior.packs)
        #expect(restored.key == cache)
        _ = try f.library.apply(mounted: [], preview: restored)
        #expect(try appliedFile(f.mods, runtimeFile) == original)
        try f.library.apply(mounted: [])
        #expect(try appliedFile(f.mods, runtimeFile) != original)
        #expect(try voiceRoster(f) == expected)
        let before = try payloadFiles(f.mods.path)
        try voiceIntake(f, patch)
        #expect(try payloadFiles(f.mods.path).matches(before))
        try f.library.setEnabled(donor, enabled: false)
        #expect(try voiceRow(f.library, id)["status"].text == "rejected")
        try f.library.setEnabled(donor, enabled: true)
        try f.library.apply(mounted: [])
        #expect(try voiceRoster(f) == expected)
    }
}

extension AndroidVoiceTests {
    @Test func rootOrder() throws {
        try rootSwitch(firstCanBorrow: true)
    }

    @Test func rootDependency() throws {
        try rootSwitch(firstCanBorrow: false)
    }

    private func rootSwitch(firstCanBorrow: Bool) throws {
        let f = try DeviceFixture(), both = try f.folder("根")
        try Data("id='both'\nname='根'\ninclude=['a','b']\n".utf8).write(to: both.appendingPathComponent("config.toml"))
        let stock = "rom/sound/song/pv_820.ogg", gift = "rom/sound/song/gift.ogg"
        for (name, n) in [("a", 1), ("b", 2)] {
            let temp = try f.pack(name, charts: [n], first: 820)
            let chart = "rom/script/pv_820_easy.dsc", own = "rom/script/" + name + ".dsc"
            try change(temp, from: chart, to: own)
            try FileManager.default.moveItem(at: temp.appendingPathComponent(chart), to: temp.appendingPathComponent(own))
            if name == "a" {
                try change(temp, from: stock, to: firstCanBorrow ? gift : "rom/sound/song/absent.ogg")
                try FileManager.default.moveItem(at: temp.appendingPathComponent(stock), to: temp.appendingPathComponent("unused"))
            } else {
                try change(temp, from: "song_name=甲", to: "song_name=乙")
                if !firstCanBorrow { try change(temp, from: stock, to: gift) }
            }
            let root = both.appendingPathComponent(name)
            try FileManager.default.createDirectory(at: root, withIntermediateDirectories: false)
            try FileManager.default.moveItem(at: temp.appendingPathComponent("rom"), to: root.appendingPathComponent("rom"))
        }
        let original = try voiceIntake(f, both), id = try original["id"].text
        try #require(try f.library.order() == [identityPrefix("both")])
        #expect(try original["songs"].items.count == 1)
        #expect(try original["songs"].items[0]["status"].text == (firstCanBorrow ? "ok" : "rejected"))
        let extra = try f.folder("丙")
        try sine.writeFile(extra.appendingPathComponent(gift))
        let provider = try voiceIntake(f, extra), donor = try provider["id"].text
        let base = f.root.appendingPathComponent("DeviceBase")
        for on in [true, false, true] {
            let previous = try? voiceRoster(f)
            try f.library.setEnabled(donor, enabled: on)
            let reopened = try DeviceLibrary(mods: f.mods, base: base)
            let row = try voiceRow(reopened, id)
            if let previous { #expect(try voiceRoster(f) == previous) }
            try reopened.apply(mounted: [])
            let state = try DeviceLibrary.open(mods: f.mods, base: base, mounted: [], busy: false, kit: nil)
            #expect(try state["state"].text == "ready")
            if !on && !firstCanBorrow {
                #expect(try row["status"].text == "rejected")
                #expect(try voiceRoster(f).isEmpty)
                continue
            }
            let a = on && firstCanBorrow, title = a ? "甲" : "乙"
            let expected = a ? "e9f272ab37845220ee974babaa9e85006b429b8e1af51acafc7136782e2fa818"
                             : "c49d107cdd9e3f3974d338f04eee68bdaa9551c29682a9076625ec2e3e19b82c"
            #expect(try row["status"].text == "ok")
            #expect(try row["title"].text == title)
            #expect(try row["revision"].text == expected)
            #expect(try table(f, slot: 820)["song_name"] == title)
            #expect(try voiceRoster(f) == Data("820\t\(id)-820/pv-820\t\(expected)\t0\n".utf8))
            let source = try on ? "files/\(provider["input"].text)/data/" + gift : "files/\(original["input"].text)/data/b/" + stock
            #expect(try appliedFile(f.mods, "rom_switch/rom/sound/song/pv_820.ogg") == f.mods.appendingPathComponent(source))
            #expect(try voiceRow(reopened, id)["revision"].text == expected)
        }
    }

    @Test func officialBgm() throws {
        let f = try DeviceFixture(paths: ["sound/bgm/Stock.ogg"])
        let source = try f.pack("bgm", charts: [1, 2], fields: alternate("乙"))
        let wrong = "rom/sound/bgm/Stock.ogg"
        try change(source, from: "rom/sound/song/take.ogg", to: wrong)
        try change(source, from: "rom/sound/song/pv_102.ogg", to: wrong)
        let pack = try voiceIntake(f, source)
        let reopened = DeviceLibrary(root: f.mods, base: f.library.base, catalog: f.library.catalog)
        for doc in [pack, try reopened.list()["packs"].items[0]] {
            let rows = try doc["songs"].items
            #expect(try rows[0]["status"].text == "ok")
            #expect(try rows[0]["pv"]["charts"].strings == ["少了第 1 条另唱，原唱能用"])
            #expect(try rows[1]["status"].text == "rejected")
            #expect(rows[1].get("revision") == nil)
        }
        try reopened.apply(mounted: [])
        #expect(try table(f)["another_song.length"] == "1")
        #expect(try table(f)["another_song.1.song_file_name"] == nil)
        #expect(try voiceRoster(f).split(separator: 10).count == 1)
    }
}

extension AndroidVoiceTests {
    @Test func coverLyrics() throws {
        for missing in [true, false] {
            let f = try DeviceFixture()
            let partial = ["lyric.001=甲", "lyric.003=甲"], all = partial + ["lyric.002=乙"]
            let original = try voice(f, "乙", charts: true, extras: missing ? all : partial)
            let chart = Data.words([0x14050921, 1, 0, 25, 58, 1200, 6, 1, 120001, 86000, 0, 220000, 500, 0,
                                    24, 1, 0xff000001, 1, 2000, 24, 2, 0xff000002, 1, 4000, 24, 3, 0xff000003,
                                    1, 100000, 32, 0])
            try chart.write(to: original.appendingPathComponent("rom/script/pv_101_easy.dsc"))
            let before = try voiceIntake(f, original)
            try f.library.apply(mounted: [])
            let roster = try voiceRoster(f)
            let cover = try voiceIntake(f, voice(f, "甲", extras: missing ? partial : all))
            try f.library.setOrder([cover["id"].text, before["id"].text])
            let key = try before["songs"].items[0]["id"].text
            for applied in [false, true] {
                if applied { try f.library.apply(mounted: []) }
                let notes = try f.library.list()["pv"][key]["notes"].strings
                #expect(notes.contains("有 1 句歌词包里没有字，显示成空的") == missing)
            }
            #expect(try voiceRoster(f) == roster)
            #expect(try table(f)["lyric.002"] == (missing ? nil : "乙"))
            let file = try appliedFile(f.mods, "rom_switch/rom/script/pv_101_easy.dsc")
            let ids = try chartCommands(Data(contentsOf: file)).filter { $0.op == 24 }.map { try $0.words.word(4) }
            #expect(ids == (missing ? [1, 0, 3] : [1, 2, 3]))
        }
    }

    @Test func removedAudio() throws {
        for removed in [true, false] {
            let f = try DeviceFixture(), donor = try f.folder("丙")
            let gift = "rom/sound/song/foreign.ogg"
            try sine.writeFile(donor.appendingPathComponent(gift))
            try voiceIntake(f, donor)
            let original = try f.pack("主", charts: [1])
            if removed { try change(original, from: mainFile, to: gift) }
            let before = try voiceIntake(f, original)
            #expect(try before["songs"].items[0]["status"].text == "ok")
            try f.library.apply(mounted: [])
            let roster = try voiceRoster(f)
            let replacement = try f.pack("主", charts: [1], first: removed ? 102 : 101)
            if !removed { try change(replacement, from: mainFile, to: gift) }
            let after = try voiceIntake(f, replacement)
            #expect(after.get("updateRule") == nil)
            #expect(try after["notes"].strings.contains("更新后少了 101，旧成绩仍保留") == removed)
            #expect(try after["songs"].items[0]["status"].text == "ok")
            try f.library.apply(mounted: [])
            #expect(try (voiceRoster(f) != roster) == removed)
        }
    }
}

extension AndroidVoiceTests {
    private func priorSelection(_ f: DeviceFixture, withResource: Bool = false)
        throws -> (source: URL, id: String, file: URL, roster: Data, extra: URL?) {
        let source = try f.pack("Sample", charts: [1])
        let package = try voiceIntake(f, source), id = try package["id"].text
        var extra: URL?
        if withResource {
            let other = try f.folder("额外")
            try f.addFiles(["light_param/a.txt"], to: other)
            let old = try voiceIntake(f, other)
            extra = try f.mods.appendingPathComponent("files/\(old["input"].text)/data/rom/light_param/a.txt")
        }
        var old = f.library
        old.kernelVersion = "before"
        try old.apply(mounted: [])
        let path = f.mods.appendingPathComponent("Packs/\(id)/pack.json")
        // 重建 K6 普通单曲包的记录形状。现用选择和包记录分别按原有规则封口。
        let pack = try JSON.readRecord(path.path)
        let songs = try pack["songs"].items.map { row in
            try JSON.object(row.pairs.filter { !["voice", "voiceNotes", "audio"].contains($0.0) })
        }
        let raw = try pack.merging(["songs": .array(songs)])
        try raw.withRecordDigest().save(path.path)
        let key = try JSON.read(f.mods.appendingPathComponent("current").path)["cache"].text
        let selection = f.mods.appendingPathComponent("cache/\(key)/selection.json")
        let cache = try JSON.readRecord(selection.path)
        var active = try cache["packs"].items
        active[0] = try raw.merging(["enabled": .bool(true)])
        try cache.merging(["packs": .array(active)]).withRecordDigest().save(selection.path)
        return try (source, id, path, voiceRoster(f), extra)
    }

    @Test func oldSelection() throws {
        let f = try DeviceFixture(), base = f.root.appendingPathComponent("DeviceBase")
        let prior = try priorSelection(f)
        let state = try DeviceLibrary.open(mods: f.mods, base: base, mounted: [], busy: false, kit: "after")
        #expect(try state["state"].text == "ready")
        var library = try DeviceLibrary(mods: f.mods, base: base)
        library.kernelVersion = "after"
        let old = try payloadFiles(f.mods.path)
        #expect(try library.list()["pending"].boolean)
        #expect(try voiceRow(library, prior.id)["audio"].items.count == 1)
        #expect(try payloadFiles(f.mods.path).matches(old))
        try library.apply(mounted: [])
        #expect(try voiceRoster(f) == prior.roster)
        #expect(try !library.list()["pending"].boolean)
        let before = try payloadFiles(f.mods.path)
        _ = try library.importSource(prior.source, available: .max, media: f.media, imported: "repeat")
        #expect(try payloadFiles(f.mods.path).matches(before))
        try library.apply(mounted: [])
        #expect(try voiceRoster(f) == prior.roster)
    }

    @Test func oldBase() throws {
        let f = try DeviceFixture(), changed = try DeviceFixture(images: "different")
        let prior = try priorSelection(f)
        let before = try Data(contentsOf: prior.file)
        let library = DeviceLibrary(root: f.mods, base: changed.library.base, catalog: changed.library.catalog)
        #expect(try voiceRow(library, prior.id)["audio"].items.count == 1)
        try library.apply(mounted: [])
        #expect(try voiceRoster(f) == prior.roster)
        #expect(try Data(contentsOf: prior.file) == before)
    }

    @Test func oldRestore() throws {
        let f = try DeviceFixture(), base = f.root.appendingPathComponent("DeviceBase")
        let prior = try priorSelection(f, withResource: true)
        let before = try Data(contentsOf: prior.file)
        try f.library.setEnabled(prior.id, enabled: false)
        try Data().write(to: #require(prior.extra))
        let state = try DeviceLibrary.open(mods: f.mods, base: base, mounted: [], busy: false, kit: "after")
        #expect(try state["state"].text == "ready")
        #expect(try state["unavailable"].items.count == 1)
        let current = try JSON.read(appliedFolder(f.mods).appendingPathComponent("result.json").path)
        #expect(try current["packs"].strings == [prior.id])
        #expect(try voiceRoster(f) == prior.roster)
        #expect(try Data(contentsOf: prior.file) == before)
        #expect(try f.library.plans().disabled.contains(prior.id))
    }
}
