import Foundation
import Testing
@testable import PJDModKit

struct AndroidFontTests {
    private func font() throws -> ChineseFont {
        var raw = Data(count: 960 + 8 * 1100)
        raw.put(0, [0x33484d46, 0, 20, 32])
        for i in 0..<20 {
            let header = 128 + 32*i, offset = 768 + 8*i
            raw.put(32 + i*4, [header])
            raw.put(header, [i, 0, 0, 0, 0, 1, offset])
            raw.put(offset, [0x10041, 18 << 24])
        }
        raw.put(128 + 32*18 + 20, [1100, 960])
        for i in 0..<1100 {
            let x = (i/4 % 50)*2 + i%2, y = (i/200)*2 + (i/2)%2
            raw.put(960 + i*8, [0x4e00 + i, x | (y << 8) | (1 << 16) | (34 << 24)])
        }
        return try ChineseFont(raw)
    }

    private func chars(_ start: Int, _ count: Int) -> Glyphs {
        Glyphs((start..<(start + count)).map { Unicode.Scalar($0)! })
    }

    @Test func priority() throws {
        let input = try font(), extras = chars(0x7000, 60)
        let titles = chars(0x4e00 + 1080, 20)
        let lyrics = chars(0x4e00, 1080).union(extras).union(["焀"])
        let plan = try input.allocate([titles, lyrics], fallback: extras)
        let expected = chars(0x4e00 + 1060, 20).union(chars(0x7036, 6)).union(["焀"])
        #expect(plan.missing == expected)
        #expect(plan.cells.count == 1080)
        #expect(plan.extra.count == 54)
        let tables = try fontTables(#require(plan.raw))
        #expect(titles.isSubset(of: tables[15]!))
        #expect(tables[15]!.isDisjoint(with: expected))
        if let path = ProcessInfo.processInfo.environment["PJD_FONT_CASE"] {
            let out = URL(fileURLWithPath: path)
            try input.raw.writeFile(out.appendingPathComponent("original.bin"))
            try write(plan, out)
            try write(input.allocate([["A"]]), out.appendingPathComponent("nochange"))
            let real = try ChineseFont(Data(contentsOf: out.appendingPathComponent("jp.bin")))
            let rows = try JSON.read(out.appendingPathComponent("real.json").path).pairs
            let result = try rows.map { key, text in
                let lost = try real.allocate([Glyphs(text.text.unicodeScalars)]).missing
                return (key, JSON.string(String(String.UnicodeScalarView(lost.sorted()))))
            }
            try JSON.object(result).save(out.appendingPathComponent("real-missing.json").path)
        }
    }

    private func write(_ plan: FontPlan, _ out: URL) throws {
        let layer = try DeviceLayer(out, base: "test", files: [:])
        let dir = out.appendingPathComponent(fontPath).deletingLastPathComponent()
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        try applyFont(plan.files(), to: out)
        try layer.tables([], rows: [], font: plan)
        let lost = String(String.UnicodeScalarView(plan.missing.sorted()))
        try Data(lost.utf8).writeFile(out.appendingPathComponent("missing.txt"))
    }

    @Test func hostGlyphs() throws {
        let f = try font()
        let plan = try f.allocate([["㑇", "龢", "嫲", "𠅤", "\u{200b}"]])
        #expect(plan.extra == ["㑇", "嫲", "龢"])
        #expect(plan.missing == ["𠅤"])
        #expect(try fontTables(#require(plan.raw))[15]?.contains("\u{200b}") == true)
        if let folder = ProcessInfo.processInfo.environment["PJD_FONT_CASE"] {
            let known = String(String.UnicodeScalarView(androidGlyphs.sorted()))
            try Data(known.utf8).writeFile(URL(fileURLWithPath: folder).appendingPathComponent("known.txt"))
        }
    }

    @Test func emptyAndOverflow() throws {
        let input = try font()
        let none = try input.allocate([["A", "㌔"]])
        #expect(none.raw == nil && none.cells.isEmpty && none.extra.isEmpty)
        #expect(none.missing == ["㌔"])
        let first = chars(0x4e00, 1080)
        let kept = try input.allocate([first, chars(0x4e00, 1100)])
        #expect(kept.missing == chars(0x4e00 + 1080, 20))
        #expect(kept.cells.count == 1080)
    }
}
