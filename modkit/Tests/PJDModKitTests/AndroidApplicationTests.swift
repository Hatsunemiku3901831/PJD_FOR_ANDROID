import Foundation
import Testing
@testable import PJDModKit

struct AndroidApplicationTests {
    private let prefix = "rom_switch_dlc/dlc_patch/rom/"
    private let lamp = "light_param/a.txt"

    @discardableResult
    private func receive(_ fixture: DeviceFixture, _ folder: URL) throws -> JSON {
        let result = try fixture.library.importSource(folder, available: .max, media: fixture.media, imported: "now")
        let pack = try #require(result["packs"].items.first)
        try #require(pack["result"].text == "imported")
        return pack
    }

    @Test func application65() throws {
        // U11-ONE、U11-NOCOPY。65 个真正在库里的包，一份 8 MiB 自制参数文件。
        let paths = (0..<65).map { String(format: "light_param/test%02d.txt", $0) }
        let f = try DeviceFixture(paths: paths)
        var expected = [String](), large = ""
        for (i, path) in paths.enumerated() {
            let folder = try f.folder("test\(i)")
            let bytes = i == 0 ? Data(repeating: 65, count: 8 * 1024 * 1024) : Data(path.utf8)
            try bytes.writeFile(folder.appendingPathComponent("rom/" + path))
            let doc = try receive(f, folder)
            expected.append(try doc["id"].text)
            if i == 0 { large = try "files/\(doc["input"].text)/data/rom/" + path }
        }
        let result = try f.library.apply(mounted: [])
        #expect(result == "applied/1/result.json")
        let doc = try JSON.read(f.mods.appendingPathComponent(result).path)
        #expect(try doc["packs"].strings == expected)
        let output = try appliedFolder(f.mods)
        let map = try String(contentsOf: output.appendingPathComponent("files.map"), encoding: .utf8)
        #expect(map.split(separator: "\n").count == 65)
        let file = try appliedFile(f.mods, prefix + paths[0])
        #expect(file.path == f.mods.appendingPathComponent(large).path)
        #expect(try deviceSize(file, directory: false) == 8 * 1024 * 1024)
        for path in paths.dropFirst() {
            #expect(try Data(contentsOf: appliedFile(f.mods, prefix + path)) == Data(path.utf8))
        }
        let big = try inventory(f.mods.path).filter {
            try deviceSize(f.mods.appendingPathComponent($0), directory: false) >= 8 * 1024 * 1024
        }
        #expect(big == [large])
    }

    @Test func effectiveOrder() throws {
        // R05、U08。第一包普通目录优先于后包中文目录。拨开关、排序只改预览。
        let f = try DeviceFixture()
        let a = try f.folder("alpha"), b = try f.folder("beta")
        try Data([65]).writeFile(a.appendingPathComponent("rom/" + lamp))
        try Data([66]).writeFile(b.appendingPathComponent("rom_steam_cn/rom/" + lamp))
        let one = try receive(f, a)["id"].text
        let two = try receive(f, b)["id"].text
        func expect(_ id: String, byte: UInt8, count: Int) throws {
            let preview = try AndroidPreview(f.library)
            let inputs = try preview.sources()
            #expect(inputs.packs.count == count)
            #expect(try Data(contentsOf: #require(inputs.file(lamp))) == Data([byte]))
            let resources = try preview.reported().filter { try $0["enabled"].boolean }.map { try $0["resources"].items[0] }
            #expect(try resources.map { try $0["winner"].text } == Array(repeating: id, count: count))
        }
        try expect(one, byte: 65, count: 2)
        try f.library.apply(mounted: [])
        let old = try appliedFile(f.mods, prefix + lamp)
        let before = try Data(contentsOf: f.mods.appendingPathComponent("current"))
        try f.library.setOrder([two, one])
        try expect(two, byte: 66, count: 2)
        #expect(try f.library.list()["pending"].boolean)
        let inputs = try AndroidPreview(f.library).sources()
        #expect(try Data(contentsOf: #require(inputs.file(lamp, preferring: one))) == Data([65]))
        #expect(try Data(contentsOf: old) == Data([65]))
        try f.library.setEnabled(two, enabled: false)
        try expect(one, byte: 65, count: 1)
        #expect(try Data(contentsOf: f.mods.appendingPathComponent("current")) == before)
        try f.library.setEnabled(two, enabled: true)
        try f.library.apply(mounted: [])
        #expect(try Data(contentsOf: appliedFile(f.mods, prefix + lamp)) == Data([66]))
    }

    @Test func roundTrip() throws {
        // U11-CACHE、U11-ROUNDTRIP。次序改变只换同号胜者。换回来不得重转或生成不同字节。
        let f = try DeviceFixture()
        let one = try receive(f, f.pack("a", charts: [1], first: 820))["id"].text
        let two = try receive(f, f.pack("b", charts: [2], first: 820))["id"].text
        func result(_ ids: [String]) throws -> (JSON, URL) {
            try f.library.setOrder(ids)
            let preview = try f.library.list()["packs"].items
            #expect(try preview[0]["songs"].items[0]["status"].text == "ok")
            #expect(try preview[1]["songs"].items[0]["winner"].text == ids[0])
            try f.library.apply(mounted: [])
            let folder = try appliedFolder(f.mods)
            let table = try String(contentsOf: folder.appendingPathComponent("tables/roster.tsv"), encoding: .utf8)
            #expect(table.split(separator: "\n").count == 1)
            #expect(table.contains("\t\(ids[0])-820/pv-820\t"))
            let map = try String(contentsOf: folder.appendingPathComponent("files.map"), encoding: .utf8)
            var payload = try payloadFiles(folder.path).pairs
            for line in map.split(separator: "\n") {
                let fields = line.split(separator: "\t")
                payload.append((String(fields[0]), try record(folder.appendingPathComponent(String(fields[1])).path)))
            }
            let key = try JSON.read(f.mods.appendingPathComponent("current").path)["cache"].text
            return (.object(payload), f.mods.appendingPathComponent("cache/" + key))
        }
        let (before, first) = try result([one, two])
        let sentinel = first.appendingPathComponent("marker")
        try Data([1]).write(to: sentinel)
        let (middle, second) = try result([two, one])
        #expect(try !middle.matches(before))
        #expect(first != second)
        let (after, last) = try result([one, two])
        #expect(try after.matches(before))
        #expect(first == last)
        #expect(try Data(contentsOf: sentinel) == Data([1]))
    }

    @Test func emptyPlan() throws {
        let f = try DeviceFixture()
        func empty() throws -> Data {
            let result = try f.library.apply(mounted: [])
            let folder = try appliedFolder(f.mods)
            let doc = try JSON.read(f.mods.appendingPathComponent(result).path)
            #expect(try doc["packs"].items.isEmpty)
            #expect(try doc["map"].matches(.null))
            #expect(!exists(folder.appendingPathComponent("files.map")))
            #expect(try doc["tables"].strings == ["tables/roster.tsv", "tables/names.tsv", "tables/font.tsv"])
            for name in try doc["tables"].strings {
                #expect(try Data(contentsOf: folder.appendingPathComponent(name)).isEmpty)
            }
            return try Data(contentsOf: f.mods.appendingPathComponent(result))
        }
        let initial = try empty()
        for name in ["a", "b"] {
            let folder = try f.folder(name)
            try f.addFiles([lamp], to: folder)
            let id = try receive(f, folder)["id"].text
            try f.library.setEnabled(id, enabled: false)
        }
        #expect(try empty() == initial)
    }

    @Test func differentBase() throws {
        // U12。同一份原件，底缺文件、补上、再切回缺文件。
        let f = try DeviceFixture(paths: [], images: "without")
        let other = try DeviceFixture(paths: [lamp], images: "installed")
        let installed = DeviceLibrary(root: f.mods, base: other.library.base, catalog: other.library.catalog)
        let folder = try f.folder("addon")
        try f.addFiles([lamp], to: folder)
        try receive(f, folder)
        try FileManager.default.removeItem(at: folder)
        for (library, image, count) in [(f.library, "without", 0), (installed, "installed", 1), (f.library, "without", 0)] {
            let pack = try library.list()["packs"].items[0]
            #expect(try pack["resources"].items.count == count)
            let result = try library.apply(mounted: [])
            let doc = try JSON.read(f.mods.appendingPathComponent(result).path)
            let expected = sha256(Data("{\"images\":\"\(image)\",\"kit\":\"fixture\"}".utf8))
            #expect(try doc["base"].text == expected)
            #expect(try doc["packs"].items.count == count)
            if count == 1 { #expect(try Data(contentsOf: appliedFile(f.mods, prefix + lamp)) == Data(lamp.utf8)) }
            #expect(try !library.list()["pending"].boolean)
        }
    }

    @Test func disabledMissingInput() throws {
        // U10、U12。换底时只重读启用包，未选择的坏原件不能挡住空方案。
        let f = try DeviceFixture(), other = try DeviceFixture(images: "changed")
        let folder = try f.folder("sleeping")
        try Data("name='sleeping'\ninclude=['a']\n".utf8).write(to: folder.appendingPathComponent("config.toml"))
        try Data([1, 2]).writeFile(folder.appendingPathComponent("a/rom/" + lamp))
        try Data([3, 4]).writeFile(folder.appendingPathComponent("b/other.xyz"))
        let doc = try receive(f, folder), id = try doc["id"].text
        let raw = try f.mods.appendingPathComponent("files/\(doc["input"].text)/data/b/other.xyz")
        try f.library.setEnabled(id, enabled: false)
        try Data([1]).write(to: raw)
        let updated = DeviceLibrary(root: f.mods, base: other.library.base, catalog: other.library.catalog)
        #expect(try !updated.list()["packs"].items[0]["enabled"].boolean)
        let empty = try updated.apply(mounted: [])
        let published = try JSON.read(f.mods.appendingPathComponent(empty).path)
        #expect(try published["packs"].items.isEmpty)
        #expect(try published["map"].matches(.null))
        try updated.setEnabled(id, enabled: true)
        try Data([3, 4]).write(to: raw)
        let active = try f.mods.appendingPathComponent("files/\(doc["input"].text)/data/a/rom/" + lamp)
        try Data([1]).write(to: active)
        let error = #expect(throws: ModKitError.self) { try updated.apply(mounted: []) }
        #expect(error?.message == "《sleeping》的 a/rom/light_param/a.txt 不完整，请重新导入")
        #expect(try JSON.read(f.mods.appendingPathComponent("current").path)["result"].text == empty)
    }

    @Test func abortedWrite() throws {
        // U11-ABORT。结果已备齐时制造真实写入失败，不允许 current 与登记先行变动。
        let f = try DeviceFixture()
        let a = try f.folder("a")
        try f.addFiles([lamp], to: a)
        try receive(f, a)
        try f.library.apply(mounted: [])
        let b = try f.folder("b")
        try f.addFiles(["light_param/B.txt"], to: b)
        try receive(f, b)
        let before = try payloadFiles(f.mods.path)
        let fm = FileManager.default, tmp = f.mods.appendingPathComponent("tmp")
        var hit = false
        let work = AndroidWork(cancelled: {
            if !hit, let folders = try? fm.contentsOfDirectory(at: tmp, includingPropertiesForKeys: nil) {
                for dir in folders where exists(dir.appendingPathComponent("result/files.map")) {
                    do {
                        try fm.createDirectory(at: dir.appendingPathComponent("result/result.json"), withIntermediateDirectories: false)
                        hit = true
                    } catch { Issue.record("不能制造写入冲突，\(error)") }
                }
            }
            return false
        })
        #expect(throws: (any Error).self) { try work.run { try f.library.apply(mounted: []) } }
        #expect(hit)
        #expect(try before.matches(payloadFiles(f.mods.path)))
        #expect(try f.library.list()["pending"].boolean)
        #expect(try Data(contentsOf: appliedFile(f.mods, prefix + lamp)) == Data(lamp.utf8))
    }
}
