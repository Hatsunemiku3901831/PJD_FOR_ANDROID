import Foundation
import Testing
@testable import PJDModKit

struct AndroidWinnerTests {
    // 自制包 id 为 A、B、C。按 identity.md 用 Python 对 id 和原始小端谱字节独立算 SHA-256。
    private let ids = ["mods-a-559aead0", "mods-b-df7e70e5", "mods-c-6b23c0d5"]
    private let names = ["甲", "乙", "丙"]
    private let easy = "e9f272ab37845220ee974babaa9e85006b429b8e1af51acafc7136782e2fa818"
    private let second = "c49d107cdd9e3f3974d338f04eee68bdaa9551c29682a9076625ec2e3e19b82c"

    @Test func wholeSong() throws {
        let f = try DeviceFixture()
        let levels = ["extreme", "hard"]
        let revisions = ["a74b4e7b95ed25754d88fc0135c77b6930e3e6b514f241e27e58440ab3860e82",
                         "359e5b0eda4c1ddc421012e616a5f40413a09f31ddc197aef617ab1197020f51"]
        for i in 0...1 {
            let folder = try source(f, i, charts: [i + 1])
            let db = folder.appendingPathComponent("rom/mod_pv_db.txt")
            let table = try String(contentsOf: db, encoding: .utf8)
                .replacingOccurrences(of: "easy", with: levels[i])
                .replacingOccurrences(of: "song_name=甲", with: "song_name=" + names[i])
            try Data(table.utf8).write(to: db)
            try FileManager.default.moveItem(at: folder.appendingPathComponent("rom/script/pv_820_easy.dsc"),
                                           to: folder.appendingPathComponent("rom/script/pv_820_\(levels[i]).dsc"))
            let pack = try receive(f, folder)
            if i == 1 { try covered(pack["songs"].items[0], by: 0) }
        }
        let ledger = try JSON.read(f.mods.appendingPathComponent("ledger.json").path)["songs"].items
        #expect(try ledger.map { try $0["id"].text } == [ids[0] + "-820"])
        for (mask, winner) in [(3, 0), (2, 1), (1, 0)] {
            let packs = try preview(f, mask: mask, order: [0, 1])
            let picked = try packs[winner]["songs"].items[0], other = try packs[1 - winner]["songs"].items[0]
            #expect(try picked["title"].text == names[winner])
            #expect(try picked["revision"].text == revisions[winner])
            #expect(try picked["charts"].pairs.map { try $0.1["difficulty"].text } == [levels[winner]])
            if mask == 3 { try covered(other, by: winner) }
            #expect(try other["slot"].matches(.null))
            let slot = 983 + winner
            #expect(try picked["slot"].integer == slot)
            let row = "\(slot)\t\(ids[winner])-820/pv-820\t\(revisions[winner])\t\(1 - winner)"
            #expect(try apply(f) == [row])
            let db = try appliedFile(f.mods, databasePath)
            let song = try #require(parsePV(Data(contentsOf: db), db.path).songs[slot])
            #expect(song["song_name"] == names[winner])
            #expect(song["difficulty.\(levels[winner]).0.script_file_name"] != nil)
            #expect(song["difficulty.\(levels[1 - winner]).0.script_file_name"] == nil)
        }
    }

    @Test func identicalCharts() throws {
        let f = try DeviceFixture()
        _ = try receive(f, source(f, 0, charts: [1]))
        let b = try receive(f, source(f, 1, charts: [1, 1]))
        let rows = try b["songs"].items
        try #require(rows.count == 2)
        try covered(rows[0], by: 0)
        #expect(try rows[1]["slot"].integer == 984)
        #expect(try apply(f) == ["983\t\(ids[0])-820/pv-820\t\(easy)\t0", "984\t\(ids[1])-821/pv-821\t\(easy)\t0"])
    }

    @Test func rejectsLetThrough() throws {
        let f = try DeviceFixture()
        _ = try receive(f, source(f, 0, charts: [1, 1], broken: 820))
        _ = try receive(f, source(f, 1, charts: [1]))
        let rows = try f.library.list()["packs"].items[0]["songs"].items
        try #require(rows.count == 2)
        #expect(try rows[0]["status"].text == "rejected")
        // S08、I13。全坏行让给下一个包。
        #expect(try rows[0]["reason"].text == "没有可用谱面，简单第 1 槽：谱面里没有音符")
        #expect(try rows[0]["slot"].matches(.null))
        #expect(try apply(f) == ["983\t\(ids[0])-821/pv-821\t\(easy)\t0", "984\t\(ids[1])-820/pv-820\t\(easy)\t0"])
    }

    @Test func edenTie() throws {
        // 同一固定身份和曲号，换序时整曲修订必须跟包走。第三包的作者不同，仍按原号参与。
        let f = try DeviceFixture()
        for i in 0...2 {
            let folder = try source(f, i, charts: [i == 1 ? 2 : 1], first: 1369, eden: i != 2)
            _ = try receive(f, folder)
        }
        for (order, mask, winner) in [([0,1,2], 7, 0), ([1,0,2], 7, 1), ([0,1,2], 6, 1), ([2,0,1], 7, 2)] {
            try f.library.setOrder(order.map { ids[$0] })
            let packs = try preview(f, mask: mask, order: order)
            let slot = winner == 2 ? 983 : 900, revision = winner == 1 ? second : easy
            let key = winner == 2 ? ids[2] + "-1369" : "edenclubmixpack-1369"
            for (index, owner) in order.enumerated() {
                let row = try packs[index]["songs"].items[0]
                if owner == winner {
                    #expect(try row["slot"].integer == slot)
                    #expect(try row["revision"].text == revision)
                } else if mask & (1 << owner) != 0 {
                    try covered(row, by: winner)
                } else {
                    #expect(try row["slot"].matches(.null))
                }
            }
            #expect(try apply(f) == ["\(slot)\t\(key)/pv-1369\t\(revision)\t0"])
        }
        // U09。删去上面那份不丢登记，下一份无需再开关即可回来。
        let ledger = f.mods.appendingPathComponent("ledger.json"), before = try Data(contentsOf: ledger)
        try f.library.delete(ids[2])
        #expect(try Data(contentsOf: ledger) == before)
        #expect(try apply(f) == ["900\tedenclubmixpack-1369/pv-1369\t\(easy)\t0"])
    }

    // 各排列独立建库，可并发。每个库连续切换八次，保留上次应用写入的编号登记。
    @Test func orderABC() throws { try checkOrder([0, 1, 2]) }
    @Test func orderACB() throws { try checkOrder([0, 2, 1]) }
    @Test func orderBAC() throws { try checkOrder([1, 0, 2]) }
    @Test func orderBCA() throws { try checkOrder([1, 2, 0]) }
    @Test func orderCAB() throws { try checkOrder([2, 0, 1]) }
    @Test func orderCBA() throws { try checkOrder([2, 1, 0]) }

    private func checkOrder(_ order: [Int]) throws {
        let f = try DeviceFixture()
        _ = try receive(f, source(f, 0, charts: [1,1,1], broken: 822))
        _ = try receive(f, source(f, 1, charts: [1,1,1], broken: 821))
        _ = try receive(f, source(f, 2, charts: [1,1,1], first: 821))
        try f.library.setOrder(order.map { ids[$0] })
        // S06-ALL 的独立模型。只看固定有效原号、开关和次序，不从实际清单倒推出谁有效。
        // 导入顺序固定为甲乙丙，先得 983–986。乙单开时 820 首次领号，丙单开时 821、822 首次领号。
        let valid = [[820: 983, 821: 984], [820: 987, 822: 985], [821: 988, 822: 989, 823: 986]]
        var registered = [ids[0] + "-820", ids[0] + "-821", ids[1] + "-822", ids[2] + "-823"]
        for mask in 0..<8 {
            let packs = try preview(f, mask: mask, order: order)
            let songs = try packs.map { try $0["songs"].items }
            try #require(songs.map(\.count) == [3, 3, 3])
            var expected = [String]()
            for pv in 820...823 {
                let winner = order.first { mask & (1 << $0) != 0 && valid[$0][pv] != nil }
                var found = false
                for (index, owner) in order.enumerated() {
                    guard let row = try songs[index].first(where: { try $0["original"].integer == pv }) else { continue }
                    if owner == winner {
                        let slot = try #require(valid[owner][pv]), id = "\(ids[owner])-\(pv)"
                        #expect(try row["status"].text == "ok")
                        #expect(try row["id"].text == id)
                        #expect(try row["revision"].text == easy)
                        #expect(try row["slot"].integer == slot)
                        expected.append("\(slot)\t\(id)/pv-\(pv)\t\(easy)\t0")
                        found = true
                    } else {
                        #expect(try row["slot"].matches(.null))
                        if valid[owner][pv] == nil {
                            #expect(try row["status"].text == "rejected")
                            #expect(try row["reason"].text.contains("没有音符"))
                        } else if mask & (1 << owner) != 0 {
                            try covered(row, by: #require(winner))
                        }
                    }
                }
                #expect(found == (winner != nil), "\(order) 开关 \(mask) 原号 \(pv)")
            }
            let rows = try apply(f)
            #expect(rows.sorted() == expected.sorted(), "\(order) 开关 \(mask)")
            if mask == 2 { registered.append(ids[1] + "-820") }
            if mask == 4 { registered += [ids[2] + "-821", ids[2] + "-822"] }
            let ledger = try JSON.read(f.mods.appendingPathComponent("ledger.json").path)["songs"].items
            #expect(try ledger.map { try $0["id"].text } == registered)
            #expect(try ledger.map { try $0["slot"].integer } == Array(983..<(983 + registered.count)))
        }
    }

    private func source(_ f: DeviceFixture, _ owner: Int, charts: [Int], first: Int = 820,
                        broken: Int? = nil, eden: Bool = false) throws -> URL {
        let id = ["A", "B", "C"][owner]
        let folder = try f.pack(id, charts: charts, first: first)
        var config = "id='\(id)'\nname='\(names[owner])'\ninclude=['.']\n"
        if eden { config += "author='Eden Project Team'\n" }
        try Data(config.utf8).write(to: folder.appendingPathComponent("config.toml"))
        if let broken {
            let blank = Data.words([0x14050921, 1, 0, 25, 1, 100000, 32, 0])
            try blank.write(to: folder.appendingPathComponent("rom/script/pv_\(broken)_easy.dsc"))
        }
        return folder
    }

    private func receive(_ f: DeviceFixture, _ folder: URL) throws -> JSON {
        let report = try f.library.importSource(folder, available: .max, media: f.media, imported: "fixture")
        let pack = try #require(report["packs"].items.first)
        try #require(pack["result"].text == "imported", "\(pack.pythonString)")
        return pack
    }

    private func preview(_ f: DeviceFixture, mask: Int, order: [Int]) throws -> [JSON] {
        for i in order { try f.library.setEnabled(ids[i], enabled: mask & (1 << i) != 0) }
        let packs = try f.library.list()["packs"].items
        let actual = try packs.map { try $0["id"].text }
        try #require(actual == order.map { ids[$0] })
        let switches = try packs.map { try $0["enabled"].boolean }
        #expect(switches == order.map { mask & (1 << $0) != 0 })
        return packs
    }

    private func covered(_ row: JSON, by owner: Int) throws {
        try #require(row["status"].text == "covered", "\(row.pythonString)")
        #expect(try row["winner"].text == ids[owner])
        #expect(try row["slot"].matches(.null))
        #expect(try row["reason"].text.contains("被《\(names[owner])》盖住"))
    }

    private func apply(_ f: DeviceFixture) throws -> [String] {
        try f.library.apply(mounted: [])
        let table = try appliedFolder(f.mods).appendingPathComponent("tables/roster.tsv")
        return try String(contentsOf: table, encoding: .utf8).split(separator: "\n").map(String.init)
    }
}
