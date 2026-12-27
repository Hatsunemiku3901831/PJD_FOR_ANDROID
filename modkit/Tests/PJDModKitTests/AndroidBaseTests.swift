import Foundation
import Testing
@testable import PJDModKit

struct AndroidBaseTests {
    private let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)

    @Test func rejectBeforePublishing() throws {
        defer { try? FileManager.default.removeItem(at: root) }
        let out = root.appendingPathComponent("base")
        let last = out.appendingPathComponent("previous/proof")
        try Data([42]).writeFile(last)
        let image = androidRomFixture(["A/t": Data([1])])
        var cycle = image, past = image
        cycle.put(57, [1,0])
        past.put(81, [33,0])
        for bytes in [image.dropLast(), cycle, past] {
            try bytes.writeFile(root.appendingPathComponent("romfs.img"))
            try androidManifestFixture(["romfs": bytes]).writeFile(root.appendingPathComponent("images.tsv"))
            let error = #expect(throws: ModKitError.self) {
                try buildAndroidBase(images: root, profile: root, selected: [], kit: "test", out: out)
            }
            #expect(error?.message.contains("romfs.img") == true)
            #expect(try FileManager.default.contentsOfDirectory(atPath: out.path) == ["previous"])
            #expect(try Data(contentsOf: last) == Data([42]))
        }
    }

    @Test func correctBeforeWidening() throws {
        let groups = [SpriteGroup(10, "A", "a.bin", 0), SpriteGroup(11, "B", "b.bin", 1)]
        let source = try SpriteDB(groups, [SpriteRow(5, "ABC", 0x10010022)]).serialized()
        let change: JSON = ["row": .int(0), "oldId": .int(5), "oldName": .string("ABC"),
                            "newId": .int(12), "newName": .string("ABC2")]
        let result = try correctedSprites(source, changes: [change])
        #expect(result.rows == [SpriteRow(12, "ABC2", 0x10010022)])
        #expect(try SpriteDB(result.wideSerialized(), wide: true).rows == [SpriteRow(12, "ABC2", 0x10008022)])
        for field: JSON in [["oldId": .int(99)], ["oldName": .string("other")], ["row": .int(1)]] {
            let bad = try change.merging(field)
            #expect(throws: ModKitError.self) { try correctedSprites(source, changes: [bad]) }
        }
    }
}
