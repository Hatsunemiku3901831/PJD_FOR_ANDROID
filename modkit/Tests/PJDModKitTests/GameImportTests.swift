import Foundation
import Testing
@testable import PJDModKit
@testable import PJDKit

struct GameImportTests {
    private let scratch = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    private let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
        .deletingLastPathComponent().deletingLastPathComponent()
    private var fixtures: URL { root.appendingPathComponent("private/build/modkit/game") }

    @Test func vectors() {
        func bytes(_ text: String) -> [UInt8] {
            stride(from: 0, to: text.count, by: 2).map { UInt8(text.dropFirst($0).prefix(2), radix: 16)! }
        }
        // FIPS 197 附录 C.1，RFC 3686 第 6 节向量 1。
        let key = Array(UInt8(0)...15), block = bytes("00112233445566778899aabbccddeeff")
        let cipher = bytes("69c4e0d86a7b0430d8cdb78070b4c55a")
        #expect(aesECB(false, key, block) == cipher)
        #expect(aesECB(true, key, cipher) == block)
        var stream = Array("Single block msg".utf8)
        stream.withUnsafeMutableBytes {
            aesCTR(bytes("ae6852f8121067cc4bf7a5765577f39e"), bytes("0000003000000000"), at: 16, $0)
        }
        #expect(stream == bytes("e4095d4fb7a7b3792d6175a3261311b8"))
    }

    private func call(_ operation: String, _ request: JSON) throws -> JSON {
        let response = try androidResponse(operation, request.canonical())
        let secrets = try String(contentsOf: fixtures.appendingPathComponent("keys.txt"), encoding: .utf8)
        let clean = secrets.split(separator: "\n").allSatisfy {
            response.range(of: Data($0.split(separator: " ").last!.utf8)) == nil
        }
        #expect(clean)
        return try JSON.parse(response, name: operation)["ok"]
    }

    @Test func wholePackages() throws {
        defer { try? FileManager.default.removeItem(at: scratch) }
        let expected = try JSON.read(root.appendingPathComponent("modkit/Tests/Fixtures/game/expected.json").path)
        let records = try expected["records"].items
        var lines = [GameRecord.header]
        for row in records {
            let meta = try [row["name"].text, row["title"].text, String(row["version"].integer), String(row["bytes"].integer)]
            let fields = try meta + [row["sha256"].text, row["index"].text, "自制", ""]
            lines.append(fields.joined(separator: "\t"))
        }
        try Data((lines.joined(separator: "\n") + "\n").utf8).writeFile(scratch.appendingPathComponent("images.tsv"))
        for name in ["standard", "ticket", "plain"] {
            let game = scratch.appendingPathComponent(name), keys = game.appendingPathComponent("keys/prod.keys")
            if name != "plain" {
                let input = try FileHandle(forReadingFrom: fixtures.appendingPathComponent("keys.txt"))
                defer { try? input.close() }
                _ = try call("game-keys", ["fd": .int(Int(input.fileDescriptor)), "out": .string(keys.path)])
            }
            let source = try FileHandle(forReadingFrom: fixtures.appendingPathComponent(name + ".pkg"))
            defer { try? source.close() }
            let filename = name == "standard" ? "test.xci" : "test.nsp"
            let request: JSON = ["game": .string(game.path), "keys": .string(keys.path), "profile": .string(scratch.path),
                                 "sources": .array([["fd": .int(Int(source.fileDescriptor)), "name": .string(filename)]])]
            let scan = try call("game-scan", request)
            let states = try scan["images"].items.map { try $0["state"].text }
            #expect(states == Array(repeating: "ready", count: records.count))
            #expect(try scan["keys"].text == "fine")
            let result = try call("game-import", request.merging(["available": .int(3 << 30)]))
            let written = try result["written"].strings
            #expect(try written == records.map { try $0["name"].text })
            for row in records {
                let id = try row["name"].text
                let file = game.appendingPathComponent(id == "romfs" ? "romfs.img" : "aoc/\(id).img")
                #expect(try sha256(Data(contentsOf: file)) == row["sha256"].text)
            }
            let answer = name == "ticket" ? "ticket.main" : "standard.main"
            let module = try Data(contentsOf: game.appendingPathComponent("exefs/main"))
            #expect(try module == Data(contentsOf: fixtures.appendingPathComponent(answer)))
            if name == "plain" { try partial(game, request) }
        }
    }

    private func partial(_ game: URL, _ request: JSON) throws {
        let base = game.appendingPathComponent("romfs.img"), old = try Data(contentsOf: base)
        let target = game.appendingPathComponent("aoc/23.img")
        try FileManager.default.removeItem(at: target)
        var damaged = try Data(contentsOf: fixtures.appendingPathComponent("plain.pkg"))
        let range = try #require(damaged.range(of: Data("14 bytes here.".utf8)))
        damaged[range.lowerBound] ^= 1
        let bad = scratch.appendingPathComponent("bad.nsp")
        try damaged.write(to: bad)
        let source = try FileHandle(forReadingFrom: bad)
        defer { try? source.close() }
        let sources = JSON.array([["fd": .int(Int(source.fileDescriptor)), "name": .string("bad.nsp")]])
        let result = try call("game-import", request.merging(["sources": sources, "available": .int(3 << 30)]))
        let failed = try result["failed"].items.map { try $0["id"].text }
        #expect(failed == ["23"])
        #expect(!exists(target))
        #expect(try Data(contentsOf: base) == old)
    }
}
