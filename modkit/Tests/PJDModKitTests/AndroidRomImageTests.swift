import Foundation
import Testing
@testable import PJDModKit

// 小镜像只供自制用例使用。按目录展开顺序写数据和条目。
func androidRomFixture(_ files: [String: Data]) -> Data {
    var children = [String: Set<String>]()
    for path in files.keys {
        var parent = ""
        for part in path.split(separator: "/") {
            children[parent, default: []].insert(String(part))
            parent += (parent.isEmpty ? "" : "/") + part
        }
    }
    var paths = [""], content = Data(), index = Data(), pool = Data(), i = 0
    while i < paths.count {
        let path = paths[i], name = Data((path.split(separator: "/").last ?? "").utf8)
        let first: Int, length: Int, kind: Int
        if let bytes = files[path] {
            (first, length, kind) = (32 + content.count, bytes.count, 1)
            content.append(bytes)
        } else {
            let names = children[path, default: []].sorted { $0.utf8.lexicographicallyPrecedes($1.utf8) }
            (first, length, kind) = (paths.count, names.count, 0)
            paths += names.map { path.isEmpty ? $0 : path + "/" + $0 }
        }
        index.append(.words([first, 0, length, 0, pool.count, name.count | kind << 16]))
        pool.append(name)
        i += 1
    }
    let fields = [32 + content.count, 0, index.count + pool.count, 0, paths.count, 0]
    let header = Data("DMROMFS1".utf8) + Data.words(fields)
    return header + content + index + pool
}

func androidManifestFixture(_ images: [String: Data]) -> Data {
    var text = "name\ttitle\tversion\tbytes\tsha256\tindex\tlabel\tsongs\n"
    for name in images.keys.sorted(by: { (Int($0) ?? 0) < (Int($1) ?? 0) }) {
        let image = images[name]!, first = try! image.word(8)
        let hash = sha256(image.prefix(32) + image.dropFirst(first))
        let title = String(format: "%016X", Int(name) ?? 0)
        text += "\(name)\t\(title)\t0\t\(image.count)\t\(sha256(image))\t\(hash)\t自制\t\n"
    }
    return Data(text.utf8)
}

struct AndroidRomImageTests {
    private let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)

    @Test func directoriesAndRanges() throws {
        defer { try? FileManager.default.removeItem(at: root) }
        let url = root.appendingPathComponent("sample.img")
        let data = androidRomFixture(["音": Data([0,255]), "a/k": Data([65]), "Z/z": Data(), "Z/d/X": Data([66])])
        try data.writeFile(url)
        // 期望取自 A3 自制镜像测试中独立手排的头和索引。
        let index = "5f70928842ebec8de66be3e81fd6c10e04c84736f0a0c5cae526f465b0d5f227"
        let image = try AndroidRomImage(url, bytes: 237, index: index)
        #expect(image.index == index)
        #expect(image.bytes == 237)
        #expect(image.paths == ["Z/d/X", "Z/z", "a/k", "音"])
        #expect(try image.list() == ["Z", "a", "音"])
        #expect(try image.list("Z") == ["d", "z"])
        #expect(try image.list("Z/d") == ["X"])
        #expect(try image.size("音") == 2)
        #expect(try image.read("音", offset: 1, count: 1) == Data([255]))
        #expect(try image.read("音", offset: 2, count: 0).isEmpty)
        #expect(try image.read("Z/d/X") == Data([66]))
        #expect(try image.read("Z/z").isEmpty)
        #expect(throws: ModKitError.self) { try image.read("z/d/X") }
        #expect(throws: ModKitError.self) { try image.read("Z/d") }
        #expect(throws: ModKitError.self) { try image.list("a/k") }
        for (offset, count) in [(-1,1), (1,-1), (1,2), (3,0), (Int.max,1), (1,Int.max)] {
            #expect(throws: ModKitError.self) { try image.read("音", offset: offset, count: count) }
        }
        #expect(throws: ModKitError.self) { try AndroidRomImage(url, bytes: 238) }
        #expect(throws: ModKitError.self) { try AndroidRomImage(url, index: sha256(data)) }
        let empty = root.appendingPathComponent("empty.img")
        try androidRomFixture([:]).writeFile(empty)
        #expect(try AndroidRomImage(empty).list().isEmpty)
    }

    @Test func corruptIndexNamesFile() throws {
        defer { try? FileManager.default.removeItem(at: root) }
        let good = androidRomFixture(["A/t": Data([1])])
        func reject(_ bytes: Data, _ name: String, _ reason: String) throws {
            let file = root.appendingPathComponent(name + ".img")
            try bytes.writeFile(file)
            do {
                _ = try AndroidRomImage(file)
                Issue.record("应拒绝 \(name)")
            } catch let error as ModKitError {
                #expect(error.message.contains(file.lastPathComponent) && error.message.contains(reason))
            }
        }
        try reject(good.prefix(13), "short-header", "截断")
        try reject(good.dropLast(), "short-index", "索引")
        var loop = good
        loop.put(57, [1, 0])
        try reject(loop, "directory-loop", "目录")
        var offset = good
        offset.put(81, [33, 0])
        try reject(offset, "crosses-index", "越界")
        for i in [8, 16, 24, 57, 65, 81, 89] {
            var overflow = good
            overflow.put(i, [0xffffffff, 0xffffffff])
            try reject(overflow, "overflow-\(i)", "越界")
        }
        for byte: UInt8 in [0, 46, 47, 255] {
            var name = good
            name[106] = byte
            try reject(name, "invalid-name-\(byte)", "名称")
        }
        var badOrder = androidRomFixture(["a": Data(), "b": Data()])
        badOrder[badOrder.count - 1] = 97
        try reject(badOrder, "duplicate", "名称")
        var damaged = good
        damaged[104] = 1
        let marked = root.appendingPathComponent("marked.img")
        try damaged.writeFile(marked)
        let image = try AndroidRomImage(marked)
        #expect(throws: ModKitError.self) { try image.read("A/t") }
    }

    @Test func selectedManifest() throws {
        defer { try? FileManager.default.removeItem(at: root) }
        let base = androidRomFixture(["file": Data([17])])
        let dlc2 = androidRomFixture(["file": Data([18])]), dlc11 = androidRomFixture(["file": Data([19])])
        let manifest = root.appendingPathComponent("images.tsv")
        let selected = androidManifestFixture(["romfs": base, "2": dlc2, "11": dlc11])
        let rows = androidManifestFixture(["romfs": base, "2": dlc2, "11": dlc11, "15": base]).lines()
        let reordered = [rows[0], rows[3], rows[4], rows[2], rows[1]].map { $0 + Data([13,10]) }
        try Data(reordered.joined()).writeFile(manifest)
        try base.writeFile(root.appendingPathComponent("romfs.img"))
        try dlc2.writeFile(root.appendingPathComponent("aoc/2.img"))
        try dlc11.writeFile(root.appendingPathComponent("aoc/11.img"))
        let a = try AndroidImages(root, manifest: manifest, selected: ["11", "2"])
        let b = try AndroidImages(root, manifest: manifest, selected: ["2", "romfs", "11"])
        let onlyBase = try AndroidImages(root, manifest: manifest, selected: [])
        #expect(a.images.map(\.name) == ["romfs", "2", "11"])
        #expect(try a.images.map { try $0.image.read("file") } == [Data([17]), Data([18]), Data([19])])
        #expect(a.digest == sha256(selected))
        #expect(a.digest == b.digest)
        #expect(onlyBase.images.map(\.name) == ["romfs"])
        #expect(onlyBase.digest != a.digest)
        for names in [["15"], ["999"], ["2", "2"], ["../2"]] {
            #expect(throws: ModKitError.self) { try AndroidImages(root, manifest: manifest, selected: names) }
        }
        try (selected + rows[2] + Data([10])).write(to: manifest)
        #expect(throws: ModKitError.self) { try AndroidImages(root, manifest: manifest, selected: ["2"]) }
        try androidManifestFixture(["romfs": dlc2]).write(to: manifest)
        // 同长度和名称的内容变化不改变目录摘要，整份文件的校验由 A3 负责。
        #expect(try AndroidImages(root, manifest: manifest, selected: []).images.count == 1)
        try androidRomFixture(["same": Data([17])]).write(to: root.appendingPathComponent("romfs.img"))
        #expect(throws: ModKitError.self) { try AndroidImages(root, manifest: manifest, selected: []) }
    }
}
