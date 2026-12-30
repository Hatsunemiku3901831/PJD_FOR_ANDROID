import Foundation
import Testing
import PJDKit
@testable import PJDModKit

struct AndroidNumberTests {
    private let full = "封面图集满了，停用别的包就能放进来"

    @Test func reclaimPriority() throws {
        // 原号优先，其余按旧登记和上限倒序发号。旧号被本批原号占用才重发。
        var book = AndroidLedger()
        let a = tracks("a", [1, 2])
        let first = try book.numberSongs(a, occupied: [1, 2], songMax: 24575, artSpace: 5)
        #expect(first.assigned == ["a-1": 24575, "a-2": 24574])
        var restored = try AndroidLedger(book.doc)
        let b = tracks("b", [24575, 24576])
        let next = try restored.numberSongs(b + a, occupied: [1, 2], songMax: 24575, artSpace: 5)
        #expect(next.assigned == ["b-24575": 24575, "b-24576": 24573, "a-1": 24572, "a-2": 24574])
        #expect(try Set(restored.songs.map { try $0["id"].text }) == ["b-24576", "a-1", "a-2"])
    }

    @Test func invalidOriginals() throws {
        var book = AndroidLedger()
        let songs = tracks("a", [-1, 0, 1, 701, 2147483647, 2147483648])
        let result = try book.numberSongs(songs, occupied: [701], songMax: 24575, artSpace: 3)
        #expect(result.assigned == ["a-1": 1, "a-701": 24575, "a-2147483647": 24574])
        #expect(result.invalid == ["a--1": "曲号 -1 用不了", "a-0": "曲号 0 用不了",
                                   "a-2147483648": "曲号 2147483648 用不了"])
        #expect(result.deferred.isEmpty)
    }

    @Test func reservedAndOverflow() throws {
        let eden = AndroidNumber(id: "edenclubmixpack-1369", pack: "e", original: 1369)
        let fake = AndroidNumber(id: eden.id, pack: "e", original: 32)
        var book = AndroidLedger()
        let a = tracks("a", [861, 900])
        let direct = try book.numberSongs([fake] + a, occupied: [861, 24575], songMax: 24575, artSpace: 2)
        #expect(direct.invalid[fake.id] != nil)
        #expect(direct.assigned == ["a-861": 24574, "a-900": 900])
        // 原 Eden 槽已释放，固定身份与普通歌消耗相同的封面名额。
        let result = try book.numberSongs(a + [eden], occupied: [861, 24575], songMax: 24575, artSpace: 2)
        #expect(result.deferred == [eden.id])
        #expect(result.notices[eden.id] == full)
        #expect(result.shortage == 1 && result.remaining == 0)
        let after = try book.numberSongs([eden] + a, occupied: [861, 24575], songMax: 24575, artSpace: 2)
        #expect(after.assigned == [eden.id: 1369, "a-861": 24574])
        #expect(after.deferred == ["a-900"])
    }

    @Test func ageAfterReassignment() throws {
        // 旧登记中能用原号的行消失，碰撞号停用再启用仍沿用原登记。
        let rows: [JSON] = [["id": .string("a-1"), "slot": .int(984)], ["id": .string("a-3"), "slot": .int(985)]]
        var book = try AndroidLedger(songs: rows)
        let a = tracks("a", [1, 3])
        let first = try book.numberSongs(a, occupied: [1], songMax: 24575, artSpace: 3)
        #expect(first.assigned == ["a-1": 984, "a-3": 3])
        #expect(book.songRows.count == 1)
        _ = try book.numberSongs([], occupied: [1], songMax: 24575, artSpace: 3)
        var restored = try AndroidLedger(book.doc)
        let back = try restored.numberSongs(a, occupied: [1], songMax: 24575, artSpace: 3)
        #expect(back.assigned == first.assigned)
    }

    @Test func costumePools() throws {
        #expect(Set(AndroidNumbers.module.order(occupied: [2])) == Set(1...1023).subtracting([2]))
        #expect(Set(AndroidNumbers.item.order(occupied: [2])) == Set(0...1535).subtracting([2]))
        let clothes = tracks("a", [1, 2, 3])
        let hair = AndroidNumber(id: "h", pack: "a", original: 1, kind: .hair)
        let pin = AndroidNumber(id: "p", pack: "b", original: 1, kind: .accessory)
        let hat = AndroidNumber(id: "t", pack: "c", original: 2, kind: .accessory)
        var book = AndroidLedger()
        let songs = try book.numberSongs(tracks("x", [7]), occupied: [], songMax: 1, artSpace: 1)
        #expect(songs.assigned == ["x-7": 1])
        let suits = try book.assign(.module, order: [1, 1023], candidates: clothes, installed: ["a", "x"])
        #expect(suits.assigned == ["a-1": 1, "a-2": 1023])
        #expect(suits.deferred == ["a-3"])
        #expect(suits.notices["a-3"] == "衣装号用完了，停用其他衣装就能放进来")
        let gear = try book.assign(.item, order: [0, 1535], candidates: [hair, pin, hat], installed: ["a", "b", "c", "x"])
        #expect(gear.assigned == ["h": 0, "p": 1535])
        #expect(gear.deferred == ["t"])
        // A 停用，B 离库，优先回收配饰，不能回收到发型、衣装或歌曲。
        var restored = try AndroidLedger(book.doc)
        let single = try restored.assign(.item, order: [0, 1535], candidates: [hat], installed: ["a", "c", "x"])
        #expect(single.assigned == ["t": 1535])
        let both = try restored.assign(.item, order: [0, 1535], candidates: [hat, hair], installed: ["a", "c", "x"])
        #expect(both.assigned == ["h": 0, "t": 1535])
        let next = try restored.assign(.module, order: [1, 1023], candidates: [clothes[2], clothes[0]], installed: ["a"])
        #expect(next.assigned == ["a-1": 1, "a-3": 1023])
        let song = try restored.numberSongs(tracks("x", [7]), occupied: [], songMax: 1, artSpace: 1)
        #expect(song.assigned == ["x-7": 1])
    }

    @Test func implicitPackOrder() throws {
        // T13：同包原号 2 先于 10，不因中间出现同名的另一个包而改变总次序。
        let first = "mods-demo-alice-8ce45ac7", second = "mods-eden-other-6584c25f"
        for pack in [nil, first] {
            let answers = try routes([("\(first)-10", 10, nil), ("\(second)-1", 1, nil), ("\(first)-2", 2, pack)])
            for result in [answers.device, answers.plan] {
                let songs = try result["songs"].items
                #expect(try songs.map { try $0["id"].text } == ["\(first)-10", "\(first)-2"])
                #expect(try songs.map { try $0["slot"].integer } == [24574, 24575])
                #expect(try result["deferred"].strings == ["\(second)-1"])
            }
            #expect(try answers.device["ledger"].items.map { try $0["id"].text } == ["\(first)-2", "\(first)-10"])
        }
    }

    @Test func implicitPackMismatch() throws {
        let pack = "mods-demo-alice-8ce45ac7"
        let answers = try routes([("\(pack)-10", 2, nil), ("\(pack)-11", 3, "\(pack)-11"),
                                  ("\(pack)-2147483647", 2147483647, nil), ("\(pack)-2", 2, nil)])
        for result in [answers.device, answers.plan] {
            #expect(try result["songs"].items.map { try $0["original"].integer } == [2147483647, 2])
            #expect(try result["deferred"].strings.isEmpty)
        }
        for id in ["\(pack)-10", "\(pack)-11"] {
            #expect(try answers.device["invalid"][id].text.contains("歌曲身份"))
            #expect(answers.notices.contains { $0.contains(id) && $0.contains("歌曲身份") })
        }
        let wrong: JSON = ["id": .string("\(pack)-10"), "pack": .string("\(pack)-10"),
                           "slot": .int(983), "original": .int(2)]
        #expect(throws: ModKitError.self) { try AndroidLedger(songs: [wrong]) }
    }

    @Test func legacySingleIDs() throws {
        // 预制单曲包的 id 可以有数字尾段，末段并不一定是原号。
        let old: JSON = ["id": .string("sample-2024"), "slot": .int(984)]
        let rows: [(String, Int, String?)] = [("sample-2024", 7, nil), ("single", 19, nil)]
        let first = try routes(rows, previous: [old])
        let again = try routes(rows, previous: first.plan["songs"].items)
        for result in [first.device, first.plan, again.device, again.plan] {
            #expect(try result["songs"].items.map { try $0["id"].text } == ["sample-2024", "single"])
            #expect(try result["songs"].items.map { try $0["slot"].integer } == [7, 19])
        }
    }

    private func routes(_ rows: [(String, Int, String?)], previous: [JSON] = []) throws
        -> (device: JSON, plan: JSON, notices: [String]) {
        let base = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: base) }
        let occupied: Set<Int> = [2, 10]
        try DeviceBase.write(base, sources: [], occupied: occupied, romfs: [], kit: "test", images: "test", songMax: 24575)
        let file = base.appendingPathComponent("base.json")
        try JSON.read(file.path).merging(["artSpace": .int(2)]).save(file.path)
        var songs = [JSON](), pending = [(String, JSON)]()
        for (id, pv, pack) in rows {
            let owner: JSON = pack.map { ["pack": .string($0)] } ?? [:]
            songs.append(try owner.merging(["id": .string(id), "original": .int(pv)]))
            pending.append((id, try owner.merging(["label": .string("Demo"), "pv": .int(pv), "song": [:]])))
        }
        let request: JSON = ["base": .string(base.path), "ledger": .array(previous), "songs": .array(songs)]
        let device = try JSON.parse(androidResponse("device-allocate", request.canonical()), name: "device-allocate")
        let plan = try songPlan(pending, previous: previous, preset: "jp", occupied: occupied, artSpace: 2, songMax: 24575)
        return try (device["ok"], plan.plan, plan.notices)
    }

    private func tracks(_ pack: String, _ numbers: [Int]) -> [AndroidNumber] {
        numbers.map { AndroidNumber(id: "\(pack)-\($0)", pack: pack, original: $0) }
    }
}
