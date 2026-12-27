import Foundation
import Testing
import PJDKit
@testable import PJDModKit

struct AndroidNumberTests {
    private let full = "曲号用完了，停用别的包就能放进来"
    private let reused = "这个曲号已重新分配，请检查播放列表"

    @Test func reclaimPriority() throws {
        // T15 先用未发过的。再按“已离库、仍在库”分组，各组按最早领号者在先。
        // 甲和乙各两首，丙始终有效，停用甲、删除乙。
        let order = [983, 984, 985, 986, 987, 988]
        let a = tracks("a", [1, 2]), b = tracks("b", [1, 2]), c = tracks("c", [3])
        let d = tracks("d", [4, 5, 6, 7, 8]), e = tracks("e", [9])
        var book = AndroidLedger()
        let first = try book.assign(.song, order: order, candidates: a + b + c, installed: ["a", "b", "c"])
        #expect(first.assigned == ["a-1": 983, "a-2": 984, "b-1": 985, "b-2": 986, "c-3": 987])
        var restored = try AndroidLedger(book.doc)
        let next = try restored.assign(.song, order: order, candidates: d + c + e,
                                       installed: ["a", "c", "d", "e"])
        #expect(next.assigned == ["d-4": 988, "d-5": 985, "d-6": 986, "d-7": 983, "d-8": 984, "c-3": 987])
        #expect(next.deferred == ["e-9"])
        #expect(next.notices["e-9"] == full)
        #expect(next.notices["d-5"] == reused)
        #expect(next.notices["d-4"] == nil)
    }

    @Test func invalidOriginals() throws {
        var book = AndroidLedger()
        let tracks = tracks("a", [-1, 0, 1, 701, 2147483647, 2147483648])
        let result = try book.assign(.song, order: [983, 984, 985], candidates: tracks, installed: ["a"])
        #expect(result.assigned == ["a-1": 983, "a-701": 984, "a-2147483647": 985])
        #expect(result.invalid == ["a--1": "曲号 -1 用不了", "a-0": "曲号 0 用不了",
                                   "a-2147483648": "曲号 2147483648 用不了"])
        #expect(result.deferred.isEmpty)
    }

    @Test func reservedAndOverflow() throws {
        // T13 自制底的 1...266 与版本保留号的并集恰有 270 个。861 属版本保留，899 是普通号。
        let order = AndroidNumbers.songOrder(occupied: Set(1...266))
        let expected = Array(983...998) + [899] + Array((702...836).reversed()) + Array((267...699).reversed())
        #expect(order == expected)
        #expect(order.count == 585)
        let all = Set(AndroidNumbers.songOrder(occupied: []))
        #expect(all.isDisjoint(with: [67, 68, 207, 700, 701, 861, 999]))
        #expect(all.intersection(837...982) == [899])
        let fixed = AndroidNumber(id: "edenclubmixpack-1369", pack: "e", original: 1369)
        var restricted = AndroidLedger()
        let fake = AndroidNumber(id: fixed.id, pack: "e", original: 32)
        let direct = try restricted.assign(.song, order: [700, 701, 900, 983], candidates: [fake] + tracks("a", [1, 2]),
                                           installed: ["a", "e"])
        #expect(direct.invalid[fake.id] != nil)
        #expect(direct.assigned == ["a-1": 983])
        #expect(direct.deferred == ["a-2"])
        let a = tracks("a", [1, 2]), d = tracks("d", Array(3...585)), z = tracks("z", [586, 587])
        let songs = a + d + z
        var book = AndroidLedger()
        // 固定歌排在最后也不消耗普通名额。普通歌多两首，逐项核对没进的是哪两首。
        let result = try book.assign(.song, order: order, candidates: songs + [fixed],
                                     installed: ["a", "d", "e", "z"])
        #expect(result.assigned.count == 586)
        #expect(result.assigned[fixed.id] == 900)
        #expect(result.deferred == ["z-586", "z-587"])
        #expect(result.shortage == 2 && result.remaining == 0)
        #expect(result.notices["z-586"] == full)
        #expect(result.notices["z-587"] == full)
        #expect(songs.prefix(585).compactMap { result.assigned[$0.id] } == expected)
        // 将末包调到最上，首包降到最后。后两首先占回收号，仍入选的中间包不动。
        let after = try book.assign(.song, order: order, candidates: z + d + a, installed: ["a", "d", "z"])
        #expect(after.assigned["z-586"] == 983)
        #expect(after.assigned["z-587"] == 984)
        #expect(d.compactMap { after.assigned[$0.id] } == Array(expected.dropFirst(2)))
        #expect(!after.assigned.values.contains(900))
        #expect(after.deferred == ["a-1", "a-2"])
    }

    @Test func ageAfterReassignment() throws {
        // 发号时间和号值故意反过来。停用再启用不算重新领号，回收后给新主人的才是最新登记。
        let order = [985, 983, 984]
        let a = tracks("a", [1, 2, 3]), b = tracks("b", [4, 5])
        var book = AndroidLedger()
        _ = try book.assign(.song, order: order, candidates: a, installed: ["a"])
        _ = try book.assign(.song, order: order, candidates: [], installed: ["a"])
        let same = try book.assign(.song, order: order, candidates: a, installed: ["a"])
        #expect(same.assigned == ["a-1": 985, "a-2": 983, "a-3": 984])
        let one = try book.assign(.song, order: order, candidates: [b[0]], installed: ["a", "b"])
        #expect(one.assigned == ["b-4": 985])
        var restored = try AndroidLedger(book.doc)
        let two = try restored.assign(.song, order: order, candidates: [b[1]], installed: ["a", "b"])
        #expect(two.assigned == ["b-5": 983])
        let back = try restored.assign(.song, order: order, candidates: [a[0], b[0], b[1]], installed: ["a", "b"])
        #expect(back.assigned == ["a-1": 984, "b-4": 985, "b-5": 983])
        #expect(back.notices["a-1"] == reused)
    }

    @Test func costumePools() throws {
        #expect(Set(AndroidNumbers.module.order(occupied: [2])) == Set(1...1023).subtracting([2]))
        #expect(Set(AndroidNumbers.item.order(occupied: [2])) == Set(0...1535).subtracting([2]))
        let clothes = tracks("a", [1, 2, 3])
        let hair = AndroidNumber(id: "h", pack: "a", original: 1, kind: .hair)
        let pin = AndroidNumber(id: "p", pack: "b", original: 1, kind: .accessory)
        let hat = AndroidNumber(id: "t", pack: "c", original: 2, kind: .accessory)
        var book = AndroidLedger()
        let songs = try book.assign(.song, order: [1], candidates: tracks("x", [7]), installed: ["x"])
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
        let song = try restored.assign(.song, order: [1], candidates: tracks("x", [7]), installed: ["x"])
        #expect(song.assigned == ["x-7": 1])
    }

    @Test func implicitPackOrder() throws {
        // T13：同包原号 2 先于 10，不因中间出现同名的另一个包而改变总次序。
        let first = "mods-demo-alice-8ce45ac7", second = "mods-eden-other-6584c25f"
        for pack in [nil, first] {
            let answers = try routes([("\(first)-10", 10, nil), ("\(second)-1", 1, nil), ("\(first)-2", 2, pack)])
            for result in [answers.device, answers.plan] {
                let songs = try result["songs"].items
                #expect(try songs.map { try $0["id"].text } == ["\(first)-2", "\(first)-10"])
                #expect(try songs.map { try $0["slot"].integer } == [983, 984])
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
            #expect(try result["songs"].items.map { try $0["original"].integer } == [2, 2147483647])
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
            #expect(try result["songs"].items.map { try $0["id"].text } == ["single", "sample-2024"])
            #expect(try result["songs"].items.map { try $0["slot"].integer } == [983, 984])
        }
    }

    private func routes(_ rows: [(String, Int, String?)], previous: [JSON] = []) throws
        -> (device: JSON, plan: JSON, notices: [String]) {
        let base = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: base) }
        let occupied = Set(1...999).subtracting([983, 984])
        try DeviceBase.write(base, sources: [], occupied: occupied, romfs: [], kit: "test", images: "test")
        var songs = [JSON](), pending = [(String, JSON)]()
        for (id, pv, pack) in rows {
            let owner: JSON = pack.map { ["pack": .string($0)] } ?? [:]
            songs.append(try owner.merging(["id": .string(id), "original": .int(pv)]))
            pending.append((id, try owner.merging(["label": .string("Demo"), "pv": .int(pv), "song": [:]])))
        }
        let request: JSON = ["base": .string(base.path), "ledger": .array(previous), "songs": .array(songs)]
        let device = try JSON.parse(androidResponse("device-allocate", request.canonical()), name: "device-allocate")
        let plan = try songPlan(pending, previous: previous, preset: "jp", occupied: occupied, artSpace: 20)
        return try (device["ok"], plan.plan, plan.notices)
    }

    private func tracks(_ pack: String, _ numbers: [Int]) -> [AndroidNumber] {
        numbers.map { AndroidNumber(id: "\(pack)-\($0)", pack: pack, original: $0) }
    }
}
