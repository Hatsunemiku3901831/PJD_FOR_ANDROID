import Foundation
import Testing
@testable import PJDModKit

struct AndroidCacheTests {
    @Test func kernelAndInput() throws {
        let f = try DeviceFixture()
        var library = f.library
        let file = try f.folder("demo")
        try f.addFiles(["light_param/a.txt"], to: file)
        func load(_ name: String) throws {
            _ = try library.importSource(file, available: .max, media: f.media, imported: name)
        }
        func cache() throws -> URL {
            let key = try AndroidPreview(library).key
            return f.mods.appendingPathComponent("cache/" + key, isDirectory: true)
        }
        library.kernelVersion = String(repeating: "a", count: 64)
        try load("first")
        let original = try cache()
        try library.apply(mounted: [])
        let marker = original.appendingPathComponent("marker")
        try Data([7]).write(to: marker)
        try load("same")
        #expect(try !library.list()["pending"].boolean)
        try library.apply(mounted: [])
        #expect(try cache() == original)
        #expect(try Data(contentsOf: marker) == Data([7]))

        // U11-CACHE，基底保持不动，单独更换正在运行的内核。
        library.kernelVersion = String(repeating: "b", count: 64)
        #expect(try library.list()["pending"].boolean)
        let upgraded = try cache()
        #expect(upgraded != original)
        try library.apply(mounted: [])
        #expect(exists(upgraded))
        library.kernelVersion = String(repeating: "a", count: 64)
        try Data("other".utf8).write(to: file.appendingPathComponent("rom/light_param/a.txt"))
        try load("changed")
        let changed = try cache()
        #expect(changed != original && changed != upgraded)
        try library.apply(mounted: [])
        #expect(exists(changed) && exists(marker))
    }

    @Test func shortOriginal() throws {
        let f = try DeviceFixture()
        let folder = try f.folder("short")
        try f.addFiles(["light_param/a.txt"], to: folder)
        let doc = try f.library.importSource(folder, available: .max, media: f.media, imported: "now")["packs"].items[0]
        let id = try doc["id"].text
        let file = try f.mods.appendingPathComponent("files/\(doc["input"].text)/data/rom/light_param/a.txt")
        try f.library.apply(mounted: [])
        try f.library.setEnabled(id, enabled: false)
        try f.library.apply(mounted: [])
        let current = f.mods.appendingPathComponent("current")
        let before = try Data(contentsOf: current)
        try f.library.setEnabled(id, enabled: true)
        // U13，即使已经转换过，原件损坏仍须拒绝重新应用。
        try Data(contentsOf: file).dropLast().write(to: file)
        let error = #expect(throws: ModKitError.self) { try f.library.apply(mounted: []) }
        #expect(error?.message == "《short》的 rom/light_param/a.txt 不完整，请重新导入")
        #expect(try Data(contentsOf: current) == before)
        #expect(try f.library.list()["pending"].boolean)
    }
}
