import Foundation
import Testing
@testable import PJDModKit

struct AndroidNumberLedgerTests {
    @Test func invalidRecords() throws {
        let row: JSON = ["id": .string("a-1"), "pack": .string("a"), "original": .int(1), "slot": .int(983)]
        let doc: JSON = ["format": .string("pjdfa-ledger/1"), "songs": .array([row]),
                         "modules": .array([]), "items": .array([])]
        #expect(try AndroidLedger(doc).doc.matches(doc))
        let missing: JSON = ["format": .string("pjdfa-ledger/1"), "songs": .array([row]), "modules": .array([])]
        let wrong: JSON = ["id": .string("mods-demo-alice-8ce45ac7-1369"), "pack": .string("mods-demo-alice-8ce45ac7"),
                           "original": .int(1370), "slot": .int(983)]
        let wrongFixed: JSON = ["id": .string("edenclubmixpack-1369"), "pack": .string("e"),
                                "original": .int(32), "slot": .int(900)]
        let changes: [JSON] = [
            ["songs": .array([wrong])],
            ["songs": .array([wrongFixed])],
            ["format": .string("future")],
            ["songs": .array([row, try row.merging(["slot": .int(984)])])],
            ["songs": .array([row, try row.merging(["id": .string("b-1"), "pack": .string("b")])])],
            ["songs": .array([try row.merging(["id": .string("edenclubmixpack-1369"), "original": .int(1369)])])],
            ["items": .array([try row.merging(["kind": .string("unknown")])])],
            ["items": .array([row])],
            ["modules": .array([try row.merging(["slot": .int(0)])])],
            ["modules": .array([try row.merging(["slot": .int(1024)])])],
            ["items": .array([try row.merging(["slot": .int(1536), "kind": .string("hair")])])],
        ]
        var bad = try changes.map { try doc.merging($0) }
        bad += [missing, ["songs": .array([]), "modules": .array([]), "items": .array([])]]
        for slot in [0, 67, 68, 207, 700, 701, 837, 861, 900, 982, 999, 1000] {
            bad.append(try doc.merging(["songs": .array([row.merging(["slot": .int(slot)])])]))
        }
        for original in [-1, 0, 2147483648] {
            bad.append(try doc.merging(["songs": .array([row.merging(["original": .int(original)])])]))
        }
        for value in bad {
            #expect(throws: ModKitError.self, "\(value.pythonString)") { try AndroidLedger(value) }
        }
    }

    @Test func damagedFileSurvives() throws {
        let f = try DeviceFixture()
        let file = f.mods.appendingPathComponent("ledger.json")
        let folder = try f.pack("demo", charts: [1])
        let initial: [JSON] = [["id": .string("b-2"), "slot": .int(984)]]
        #expect(try JSON.array(AndroidLedger.load(f.mods, initial: initial).songRows).matches(.array(initial)))
        for damaged in ["非 JSON", "{", "{}", #"{"format":"pjdfa-ledger/1","songs":[]}"#] {
            let raw = Data(damaged.utf8)
            try raw.write(to: file)
            #expect(throws: (any Error).self) { try AndroidLedger.load(f.mods, initial: initial) }
            #expect(throws: (any Error).self) {
                try f.library.importSource(folder, available: .max, media: f.media, imported: "fixture")
            }
            #expect(try Data(contentsOf: file) == raw)
            #expect(try f.library.packages().isEmpty)
        }
    }

    @Test func legacyAndRollback() throws {
        let f = try DeviceFixture()
        let file = f.mods.appendingPathComponent("ledger.json")
        let old = Data(#"{"format":"pjdios-device-ledger/1", "songs":[{"id":"a-1","slot":984}]}"#.utf8)
        try old.write(to: file)
        var book = try AndroidLedger.load(f.mods)
        let pair = [AndroidNumber(id: "a-1", pack: "a", original: 1), AndroidNumber(id: "b-2", pack: "b", original: 2)]
        let single: JSON = ["id": .string("single"), "slot": .int(985)]
        let legacy = try AndroidLedger(songs: [single])
        #expect(try legacy.songs[0]["original"].matches(.null))
        #expect(try legacy.songs[0]["pack"].text == "single")
        let next = try book.assign(.song, order: [983, 984], candidates: pair, installed: ["a", "b"])
        #expect(try book.songs.map { try $0["original"].integer } == [1, 2])
        #expect(try book.songs.map { try $0["pack"].text } == ["a", "b"])
        #expect(next.assigned == ["a-1": 984, "b-2": 983])
        // 同一次编辑内，登记换好后人为令后续步骤报错。旧文件要逐字节恢复。
        struct Stop: Error {}
        #expect(throws: Stop.self) {
            try f.library.edit { update in
                try book.save(to: &update)
                #expect(try AndroidLedger.load(f.mods).doc.matches(book.doc))
                throw Stop()
            }
        }
        #expect(try Data(contentsOf: file) == old)
        try f.library.edit { try book.save(to: &$0) }
        #expect(try AndroidLedger.load(f.mods).doc.matches(book.doc))
    }
}
