import Foundation
import Testing
@testable import PJDModKit

// UpdateCases.tsv MATRIX。用例只用独立模型给期望。每一步都将清单序列化再重开，按实际指向的实物核对版本。
struct AndroidUpdateMatrixTests {
    private typealias Model = UpdateExpectations

    @Test func ordinary() throws {
        try verify(Model.sound, counts: ["U05": 196, "整包": 592, "空根": 32])
    }

    @Test func songs() throws {
        try verify(Model.song, counts: ["U04": 122, "U05": 395, "整包": 271, "空根": 32])
    }

    @Test func text() throws {
        try verify(Model.text, counts: ["U05": 591, "整包": 197, "空根": 32])
    }

    private func verify(_ path: String, counts expected: [String: Int]) throws {
        let model = Model(path: path), sequences = model.sequences
        let temp = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: temp) }
        var samples = [String: AndroidUpdate](), depots = [String: URL]()
        func open(_ patch: Model.Patch) throws -> AndroidUpdate {
            let id = patch.roots.joined(separator: "/") + ":" + patch.files.map(\.body).joined()
            if let input = samples[id] { return input }
            let folder = temp.appendingPathComponent(String(samples.count))
            let config: JSON = ["include": .strings(patch.roots)]
            var records = [(String, JSON)]()
            for file in patch.files {
                let bytes = Data(file.body.utf8)
                try bytes.writeFile(folder.appendingPathComponent(file.path))
                records.append((file.path, bytes.fileRecord))
            }
            for root in patch.roots { records.append((root + "/README.md", Data().fileRecord)) }
            let sample = try AndroidUpdate(folder: folder, config: config, index: .object(records), depot: { depots[$0]! })
            samples[id] = sample
            return sample
        }
        func reopen(_ input: AndroidUpdate) throws -> AndroidUpdate {
            let bytes = try input.index.canonical()
            let hash = sha256(bytes)
            depots[hash] = input.folder
            return try AndroidUpdate(folder: input.folder, config: input.config, index: JSON.parse(bytes, name: path),
                                     owner: hash, depot: { depots[$0]! })
        }

        var counts = [String: Int]()
        let base = try reopen(open(model.original))
        try #require(sequences.count == 273)
        for (number, steps) in sequences.enumerated() {
            var prior = base, raw = base
            var expected = model.overlay(model.original, on: Model.Image()), merged = expected
            var previous = Data(), lastMerge = Data()
            for (i, step) in steps.enumerated() {
                let label = "\(path) 第 \(number + 1) 组第 \(i + 1) 步"
                let incoming = try open(step)
                let choice = try incoming.choose(prior)
                let branch = choice.rule ?? (step.roots.isEmpty ? "空根" : "整包")
                counts[branch, default: 0] += 1
                let result = model.apply(step, to: expected)
                try require(branch == result.branch, "\(label) 应走 \(result.branch)，实际走 \(branch)")
                expected = result.image
                if choice.rule == nil {
                    try require(choice.view.index.matches(incoming.index), label + " 整包换有残留")
                }
                // 同时单验强制合成的中间态，整包换不能掩盖顺序或继承错误。
                let combined = try incoming.overlay(raw)
                merged = model.overlay(step, on: merged)
                let bytes = try choice.view.index.canonical(), mergeBytes = try combined.index.canonical()
                if i == steps.count - 1 {
                    try require(bytes == previous, label + " 重导改变了清单")
                    if !step.roots.isEmpty { try require(mergeBytes == lastMerge, label + " 末次合成不可重复") }
                }
                previous = bytes
                lastMerge = mergeBytes
                prior = try reopen(choice.view)
                raw = try reopen(combined)
                try compare(prior, expected, label)
                if !step.roots.isEmpty { try compare(raw, merged, label + " 合成") }
            }
        }
        #expect(counts == expected)
        print("K12 \(path) \(sequences.count) 组 \(counts)")
    }

    private func compare(_ view: AndroidUpdate, _ expected: Model.Image, _ label: String) throws {
        let copies = view.files.filter { !$0.key.hasSuffix("/README.md") }
        try require(Set(copies.keys) == Set(expected.copies.keys), label + " 物理位置不符")
        for (key, file) in expected.copies { try check(copies[key]!, file, label) }
        let active = Dictionary(grouping: view.active, by: { "rom/" + $0.key })
        try require(Set(active.keys) == Set(expected.order.keys), label + " 有效文件集合不符")
        for (key, sequence) in expected.order {
            let actual = active[key]!.map(\.file)
            try require(actual.map(\.path) == sequence.map(\.path), label + " 有效顺序不符")
            for (entry, file) in zip(actual, sequence) { try check(entry, file, label) }
        }
    }

    private func check(_ entry: AndroidUpdate.File, _ file: Model.File, _ label: String) throws {
        let bytes = Data(file.body.utf8)
        try require(Data(contentsOf: entry.url) == bytes && entry.row["sha256"].text == sha256(bytes),
                    "\(label) \(file.path) 指错版本")
    }
}
