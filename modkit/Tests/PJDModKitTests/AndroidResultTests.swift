import Foundation
import Testing
@testable import PJDModKit

struct AndroidResultTests {
    // 先写到临时目录，移到两级正式目录后才检查。门设置输出根时供独立 Python 逐项复算。
    private struct Fixture {
        let root: URL
        let keep: Bool
        var staged: URL { root.appendingPathComponent("tmp/test/publish") }
        var result: URL { root.appendingPathComponent("applied/7") }

        init(_ name: String) throws {
            if let output = ProcessInfo.processInfo.environment["PJD_LIBRARY_RESULTS"] {
                root = URL(fileURLWithPath: output).appendingPathComponent(name)
                keep = true
            } else {
                root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
                keep = false
            }
            try require(!exists(root), "用例目录已存在")
        }

        func close() {
            if !keep { try? FileManager.default.removeItem(at: root) }
        }

        func writer(_ packs: [String] = ["甲"]) throws -> AndroidResult {
            try AndroidResult(root: root, out: staged, base: "K", packs: packs)
        }

        func file(_ relative: String, _ data: Data) throws -> URL {
            let url = root.appendingPathComponent(relative)
            try data.writeFile(url)
            return url
        }

        func publish(_ writer: inout AndroidResult) throws {
            try writer.finish()
            try FileManager.default.createDirectory(at: result.deletingLastPathComponent(),
                                                     withIntermediateDirectories: true)
            try FileManager.default.moveItem(at: staged, to: result)
        }

        func bytes(_ name: String) throws -> Data {
            try Data(contentsOf: result.appendingPathComponent(name))
        }
    }

    private let demo = "1369\tmods-demo-alice-8ce45ac7-1369/pv-1369\te9f272ab37845220ee974babaa9e85006b429b8e1af51acafc7136782e2fa818\t0\n"

    // U11-ONE。直接在结果层验证不按包拆根；整库导入另测。
    @Test func first65() throws {
        let sample = try Fixture("one")
        defer { sample.close() }
        let names = (0..<65).map { "pack-\($0)" }
        var writer = try sample.writer(names)
        for i in names.indices.reversed() {
            let source = try sample.file("files/\(i)/data/key", Data([UInt8(i)]))
            try writer.add("/rom/light_param/m\(i).txt", from: source, owner: names[i])
        }
        try sample.publish(&writer)
        let rows = String(decoding: try sample.bytes("files.map"), as: UTF8.self).split(separator: "\n")
        #expect(rows.count == 65)
        #expect(try inventory(sample.result.path).filter { $0.hasSuffix(".map") } == ["files.map"])
    }

    // U11-MAP。按 UTF-8 字节排，不能按目录树或当前语言排序。
    @Test func mapOrder() throws {
        let sample = try Fixture("map")
        defer { sample.close() }
        var writer = try sample.writer()
        let input = try sample.file("tmp/input1", Data("12345".utf8))
        try writer.add("/a/key", from: input, owner: "甲")
        try writer.add("/a.b", from: sample.file("tmp/input2", Data()), owner: "甲")
        try writer.add("/a-b", from: sample.file("files/abc", Data("abc".utf8)), owner: "甲")
        try sample.publish(&writer)
        let expected = "/a-b\t../../files/abc\t3\n/a.b\tout/a.b\t0\n/a/key\tout/a/key\t5\n"
        #expect(try sample.bytes("files.map") == Data(expected.utf8))
        #expect(try Data(contentsOf: input) == sample.bytes("out/a/key"))
    }

    // U11-RELATIVE。原件和转换缓存可共用同一实物，识别目录要看完整分量。
    @Test func relativeTargets() throws {
        let sample = try Fixture("relative")
        defer { sample.close() }
        var writer = try sample.writer()
        let original = try sample.file("files/id/data/字.bin", Data([3, 4]))
        let cached = try sample.file("cache/one/movie", Data([7, 8, 9]))
        try writer.add("/rom/字.bin", from: original, owner: "甲")
        try writer.add("/rom/a", from: cached, owner: "甲")
        try writer.add("/rom/b", from: cached, owner: "甲")
        try writer.add("/rom/C", from: sample.file("cache2/value", Data([6])), owner: "甲")
        try sample.publish(&writer)
        let expected = "/rom/C\tout/rom/C\t1\n/rom/a\t../../cache/one/movie\t3\n" +
            "/rom/b\t../../cache/one/movie\t3\n/rom/字.bin\t../../files/id/data/字.bin\t2\n"
        #expect(try sample.bytes("files.map") == Data(expected.utf8))
        #expect(try sample.bytes("out/rom/C") == Data([6]))
    }

    // U11-CONFLICT。即使两次写入来自同一实物，也不能隐式选一个。
    @Test func conflictingOwners() throws {
        let sample = try Fixture("conflict")
        defer { sample.close() }
        _ = try sample.file("applied/7/result.json", Data("old".utf8))
        let input = try sample.file("files/abc", Data([1]))
        var writer = try sample.writer(["甲", "乙"])
        try writer.add("/rom/a.bin", from: input, owner: "甲")
        do {
            try writer.add("/rom/a.bin", from: input, owner: "乙")
            Issue.record("重复游戏路径没有报错")
        } catch let error as ModKitError {
            #expect(error.message.contains("甲"))
            #expect(error.message.contains("乙"))
            #expect(error.message.contains("/rom/a.bin"))
        }
        #expect(!exists(sample.staged.appendingPathComponent("files.map")))
        #expect(try sample.bytes("result.json") == Data("old".utf8))
    }

    // U11-NOCOPY。大文件的原路径必须仍然是映射目标。
    @Test func uncopiedLargeFile() throws {
        let sample = try Fixture("large")
        defer { sample.close() }
        var writer = try sample.writer()
        let source = try sample.file("files/id/data/large", Data(repeating: 0x56, count: 8 << 20))
        try writer.add("/rom/large", from: source, owner: "甲")
        try writer.add("/rom/merged", from: sample.file("tmp/merged", Data([1, 2])), owner: "甲")
        try sample.publish(&writer)
        let expected = "/rom/large\t../../files/id/data/large\t8388608\n/rom/merged\tout/rom/merged\t2\n"
        #expect(try sample.bytes("files.map") == Data(expected.utf8))
        #expect(try deviceSize(sample.result, directory: true) < 4096)
    }

    // U11-RESULT、U11-TABLES。中间停用的丙不在结果里。成绩键和修订取自固定向量。
    @Test func resultMetadata() throws {
        let sample = try Fixture("result")
        defer { sample.close() }
        var writer = try sample.writer(["乙", "甲"])
        try writer.add("/rom/a", from: sample.file("files/a", Data([3])), owner: "乙")
        try writer.add("/rom/b", from: sample.file("tmp/b", Data([5, 6])), owner: "甲")
        try writer.table("roster.tsv", from: sample.file("tmp/song", Data(demo.utf8)))
        try writer.table("names.tsv", from: sample.file("tmp/names", Data("1\t769\t春风\n".utf8)))
        try sample.publish(&writer)
        let doc = try JSON.parse(sample.bytes("result.json"), name: "result.json")
        #expect(try doc["format"].text == "pjdfa-result/1")
        #expect(try doc["base"].text == "K")
        #expect(try doc["packs"].strings == ["乙", "甲"])
        #expect(try doc["tables"].strings == ["tables/roster.tsv", "tables/names.tsv", "tables/font.tsv"])
        #expect(try doc["files"].pairs.count == 6)
        #expect(try sample.bytes("tables/roster.tsv") == Data(demo.utf8))
        #expect(try sample.bytes("tables/font.tsv").isEmpty)
    }

    // U11-EMPTY。首次无包与全部停用都传同一份空选择。
    @Test func emptySelection() throws {
        let sample = try Fixture("empty")
        defer { sample.close() }
        var writer = try sample.writer([])
        try sample.publish(&writer)
        let doc = try JSON.parse(sample.bytes("result.json"), name: "result.json")
        #expect(try doc["map"].matches(.null))
        #expect(try doc["packs"].items.isEmpty)
        #expect(!exists(sample.result.appendingPathComponent("files.map")))
        for table in ["roster.tsv", "names.tsv", "font.tsv"] {
            #expect(try sample.bytes("tables/" + table).isEmpty)
        }
    }

    @Test func invalidPaths() throws {
        let sample = try Fixture("invalid")
        defer { sample.close() }
        var writer = try sample.writer()
        let source = try sample.file("files/foo", Data())
        for name in ["", "/", "relative", "//a", "/../z", "/a//b", "/a/./b", "/a/", "/a\\b",
                     "/a\tb", "/a\nb", "/c:d", "/" + String(repeating: "字", count: 256)] {
            #expect(throws: ModKitError.self) { try writer.add(name, from: source, owner: "甲") }
        }
        try writer.add("/a", from: source, owner: "甲")
        try writer.add("/b/child", from: source, owner: "乙")
        #expect(throws: ModKitError.self) { try writer.add("/a/child", from: source, owner: "乙") }
        #expect(throws: ModKitError.self) { try writer.add("/b", from: source, owner: "甲") }
        #expect(throws: ModKitError.self) {
            try writer.add("/missing", from: sample.root.appendingPathComponent("files/missing"), owner: "甲")
        }
    }

    @Test func duplicateTable() throws {
        let sample = try Fixture("tables")
        defer { sample.close() }
        var writer = try sample.writer()
        let source = try sample.file("tmp/zero", Data())
        try writer.table("font.tsv", from: source)
        #expect(throws: ModKitError.self) { try writer.table("font.tsv", from: source) }
        #expect(throws: ModKitError.self) { try writer.table("../x", from: source) }
    }
}
