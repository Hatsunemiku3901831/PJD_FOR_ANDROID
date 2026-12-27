import Foundation
import Testing
@testable import PJDModKit

struct AndroidIntakeTests {
    private func receive(_ f: DeviceFixture, _ folder: URL, available: Int = .max) throws -> JSON {
        try f.library.importSource(folder, available: available, media: f.media, imported: "now")
    }

    @Test func packedCapacity() throws {
        // P03-UNPACK。尺寸由自制输入精确规定，不从压缩包头反求。
        let f = try DeviceFixture()
        let source = try f.folder("packed")
        let config = Data("name='packed'\ninclude=['.']\n".utf8)
        let padding = Data(count: (2 << 20) - config.count)
        try config.write(to: source.appendingPathComponent("config.toml"))
        try padding.writeFile(source.appendingPathComponent("rom/padding.bin"))
        let zip = f.root.appendingPathComponent("packed.zip")
        let archive = try AndroidArchiveFixture(source).deflatedZip()
        try #require(archive.count < 32 << 10)
        try archive.write(to: zip)
        var progress = [String]()
        let result = try f.library.importSource(zip, available: 1 << 20, media: f.media, imported: "now") {
            stage, _, _, _ in progress.append(stage)
        }
        let reason = try result["rejected"].text
        #expect(reason.contains("需要 2097152 字节") && reason.contains("可用 1048576 字节"))
        #expect(try result["packs"].items.isEmpty)
        #expect(progress.isEmpty)
        #expect(try inventory(f.mods.path).isEmpty)
        #expect(try FileManager.default.contentsOfDirectory(atPath: f.mods.appendingPathComponent("tmp").path).isEmpty)
        // 在库外解开同一个 ZIP，确认预检用的压缩件自身完好。
        let copy = f.root.appendingPathComponent("inspect")
        try androidExtractArchive(zip, to: copy)
        #expect(try Data(contentsOf: copy.appendingPathComponent("config.toml")) == config)
        #expect(try Data(contentsOf: copy.appendingPathComponent("rom/padding.bin")) == padding)
    }

    @Test func abortKeepsPrevious() throws {
        // P03-ABORT。先真正应用 v1。下面三个故障都在同一份 v2 导入中分别触发。
        let f = try DeviceFixture(), fm = FileManager.default
        let old = try f.pack("Demo", charts: [1], first: 820)
        let config = "name='Demo'\nauthor='Alice'\ninclude=['.']\nversion="
        try Data((config + "'1'\n").utf8).write(to: old.appendingPathComponent("config.toml"))
        _ = try receive(f, old)
        try f.library.apply(mounted: [])
        let list = try f.library.list()
        try #require(list["packs"].items.first?["version"].text == "1")
        try #require(list["pending"].boolean == false)
        let before = try payloadFiles(f.mods.path)
        let current = f.mods.appendingPathComponent("current")
        let applied = try Data(contentsOf: current)
        let temp = f.mods.appendingPathComponent("tmp")
        func unchanged() throws {
            #expect(try list.matches(f.library.list()))
            #expect(try before.matches(payloadFiles(f.mods.path)))
            #expect(try Data(contentsOf: current) == applied)
            #expect(try fm.contentsOfDirectory(atPath: temp.path).isEmpty)
        }
        let new = try f.pack("Demo", charts: [2], first: 821)
        try Data((config + "'2'\n").utf8).write(to: new.appendingPathComponent("config.toml"))
        var cancel = false
        let cancelled = #expect(throws: ModKitError.self) {
            try f.library.importSource(new, available: .max, media: f.media, imported: "v2",
                                       progress: { stage, _, _, _ in cancel = stage == "入库" },
                                       cancelled: { cancel })
        }
        #expect(cancel && cancelled?.message == "已取消")
        try unchanged()

        // 枚举后、读取前移走尚未处理的自制谱，再放回以供第三次试验。
        let source = new.appendingPathComponent("rom/script/pv_821_easy.dsc")
        let aside = f.root.appendingPathComponent("aside.dsc")
        let read = #expect(throws: CocoaError.self) {
            try f.library.importSource(new, available: .max, media: f.media, imported: "v2") {
                stage, _, _, _ in
                if stage == "收包" && !exists(aside) {
                    do { try fm.moveItem(at: source, to: aside) } catch { Issue.record(error) }
                }
            }
        }
        try #require(exists(aside))
        #expect(read?.code == .fileReadNoSuchFile || read?.code == .fileNoSuchFile)
        try fm.moveItem(at: aside, to: source)
        try unchanged()

        // 暂存的新原件清单必须写成普通文件。用同名目录阻断原子写入，不修改旧库。
        var blocked = false
        let write = #expect(throws: CocoaError.self) {
            try f.library.importSource(new, available: .max, media: f.media, imported: "v2") {
                stage, _, _, _ in
                if stage == "收包" && !blocked {
                    do {
                        let staged = try inventory(temp.path).first { $0.hasSuffix("/data/config.toml") }
                        guard let staged else { return }
                        let payload = temp.appendingPathComponent(staged).deletingLastPathComponent().deletingLastPathComponent()
                        try fm.createDirectory(at: payload.appendingPathComponent("index.json"), withIntermediateDirectories: false)
                        blocked = true
                    } catch { Issue.record(error) }
                }
            }
        }
        #expect(blocked)
        #expect(write?.code == .fileWriteUnknown || write?.code == .fileWriteFileExists)
        try unchanged()
    }

    @Test func fullReplacement() throws {
        // U02-REPLACE、U06、U07。相同显式 id，标题和谱不变也不能复用另一原号的成绩键。
        let f = try DeviceFixture()
        let old = try f.pack("old", charts: [1], first: 12)
        let extra = try f.pack("extra", charts: [2, 3], first: 40)
        let config = "id='fixed'\ninclude=['.']\n"
        try Data((config + "name='v3'\nversion='3'\n").utf8).write(to: old.appendingPathComponent("config.toml"))
        for path in try inventory(extra.path) where path.hasPrefix("rom/") {
            let bytes = try Data(contentsOf: extra.appendingPathComponent(path))
            let target = old.appendingPathComponent(path)
            if path == "rom/mod_pv_db.txt" {
                try (Data(contentsOf: target) + bytes).write(to: target)
            } else if path == "rom/2d/spr_sel_pvtmb.farc" {
                try bytes.write(to: old.appendingPathComponent("rom/2d/spr_sel_pvtmb2.farc"))
            } else {
                try bytes.writeFile(target)
            }
        }
        try f.addFiles(["X.xyz"], to: old)
        let first = try #require(receive(f, old)["packs"].items.first)
        let id = "mods-fixed-992a9345"
        try #require(first["id"].text == id)
        try #require(first["songs"].items.map { try $0["original"].integer } == [12, 40, 41])
        let oldFiles = try f.mods.appendingPathComponent("files/\(first["input"].text)/data")
        try #require(exists(oldFiles.appendingPathComponent("rom/X.xyz")))
        func appliedKeys() throws -> [String] {
            try f.library.apply(mounted: [])
            let n = try JSON.read(f.mods.appendingPathComponent("current").path)["layer"].text
            let path = f.mods.appendingPathComponent("Layers/\(n)/tables/roster.tsv")
            return try String(contentsOf: path, encoding: .utf8).split(separator: "\n").map {
                String($0.split(separator: "\t")[1])
            }
        }
        #expect(try appliedKeys() == ["\(id)-12/pv-12", "\(id)-40/pv-40", "\(id)-41/pv-41"])
        let fix = try f.pack("replacement", charts: [1], first: 13)
        try Data((config + "name='fix'\nversion='fix'\n").utf8).write(to: fix.appendingPathComponent("config.toml"))
        try f.addFiles(["Y.xyz"], to: fix)
        let update = try #require(receive(f, fix)["packs"].items.first)
        #expect(try update["result"].text == "updated")
        let list = try f.library.list()["packs"].items
        try #require(list.count == 1)
        let pack = list[0]
        #expect(try pack["id"].text == id)
        #expect(try pack["name"].text == "fix")
        #expect(try pack["version"].text == "fix")
        #expect(try pack["songs"].items.map { try $0["original"].integer } == [13])
        #expect(try pack["songs"].items.first?["title"].text == first["songs"].items.first?["title"].text)
        let data = try f.mods.appendingPathComponent("files/\(pack["input"].text)/data")
        #expect(try inventory(data.path) == inventory(fix.path))
        #expect(!exists(data.appendingPathComponent("rom/X.xyz")))
        #expect(try Data(contentsOf: data.appendingPathComponent("rom/Y.xyz")) == Data("Y.xyz".utf8))
        #expect(try appliedKeys() == ["\(id)-13/pv-13"])
    }

    @Test func deferredConversion() throws {
        // R08-LAZY、U02。删掉调用者的输入，仍能从库读回原件并合表。清单不依赖运行号。
        let f = try DeviceFixture()
        let folder = try f.pack("first", charts: [1])
        let expected = try payloadFiles(folder.path)
        let result = try receive(f, folder)["packs"].items[0]
        let id = try result["id"].text
        let doc = try JSON.read(f.mods.appendingPathComponent("Packs/\(id)/pack.json").path)
        let hash = try doc["input"].text
        let stored = f.mods.appendingPathComponent("files/\(hash)/data")
        #expect(try expected.matches(payloadFiles(stored.path)))
        #expect(!exists(f.mods.appendingPathComponent("ready")))
        #expect(!exists(f.mods.appendingPathComponent("cache")))
        #expect(try doc["songs"].items.first?["original"].integer == 101)
        #expect(try doc["songs"].items.first?.get("slot") == nil)
        try FileManager.default.removeItem(at: folder)
        try f.library.apply(mounted: [])
        #expect(exists(f.mods.appendingPathComponent("cache")))
        #expect(try expected.matches(payloadFiles(stored.path)))
        #expect(try !f.library.list()["pending"].boolean)
    }

    @Test func disabledUpdate() throws {
        // R07-OFF、R07-ON、U02-REPLACE。
        let f = try DeviceFixture()
        for (i, enabled) in ["false", "false", "true"].enumerated() {
            let folder = try f.pack("a", charts: [i + 1])
            let fields = "name='a'\nversion='\(i)'\nenabled=\(enabled)\ninclude=['.']\n"
            try Data(fields.utf8).write(to: folder.appendingPathComponent("config.toml"))
            let result = try receive(f, folder)["packs"].items[0]
            #expect(try result["result"].text == (i == 0 ? "imported" : "updated"))
            let list = try f.library.list()["packs"].items
            #expect(list.count == 1)
            #expect(try !list[0]["enabled"].boolean)
            #expect(try list[0]["version"].text == String(i))
            #expect(try list[0]["songs"].items[0]["slot"].matches(.null))
        }
        let folder = try f.pack("b", charts: [1])
        try Data("name='b'\nenabled='false'\ninclude=['.']\n".utf8).write(to: folder.appendingPathComponent("config.toml"))
        _ = try receive(f, folder)
        #expect(try f.library.list()["packs"].items[1]["enabled"].boolean)
    }

    @Test func twoVersionsInOneSource() throws {
        // U02-BATCH、T15。按 ZIP 内的 01、02 分别记录两个版本，只有 02 的号在用。
        let f = try DeviceFixture()
        let root = f.root.appendingPathComponent("both")
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        for (i, n) in ["002", "010"].enumerated() {
            let folder = try f.pack("demo", charts: [1], first: Int(n)!)
            try Data("name='Demo'\nauthor='Alice'\nversion='\(i + 1)'\ninclude=['.']\n".utf8)
                .write(to: folder.appendingPathComponent("config.toml"))
            try FileManager.default.moveItem(at: folder, to: root.appendingPathComponent("0\(i+1)"))
        }
        let file = f.root.appendingPathComponent("both.zip")
        try AndroidArchiveFixture(root).zip.write(to: file)
        let packs = try receive(f, file)["packs"].items
        try #require(packs.count == 2)
        #expect(try packs.map { try $0["folder"].text } == ["01", "02"])
        #expect(try packs.map { try $0["version"].text } == ["1", "2"])
        #expect(try packs.map { try $0["result"].text } == ["imported", "updated"])
        #expect(try packs.map { try $0["id"].text } == ["mods-demo-alice-8ce45ac7", "mods-demo-alice-8ce45ac7"])
        try #require(packs.map { try $0["songs"].items.count } == [1, 1])
        #expect(try packs.map { try $0["songs"].items[0]["original"].integer } == [2, 10])
        #expect(try packs[0]["songs"].items[0]["slot"].matches(.null))
        #expect(try packs[0]["songs"].items[0]["status"].text == "replaced")
        #expect(try packs[1]["songs"].items[0]["slot"].integer == 984)
        let list = try f.library.list()["packs"].items
        try #require(list.count == 1)
        #expect(try list[0]["version"].text == "2")
        #expect(try list[0]["songs"].items.map { try $0["original"].integer } == [10])
        #expect(try list[0]["songs"].items.first?["slot"].integer == 984)
        let ledger = try JSON.read(f.mods.appendingPathComponent("ledger.json").path)["songs"].items
        #expect(try ledger.map { try $0["original"].integer } == [2, 10])
        #expect(try ledger.map { try $0["slot"].integer } == [983, 984])
    }

    @Test func nestedReports() throws {
        // P01、P04、P06、P07。保留每份报告和配置位置。
        let f = try DeviceFixture()
        let outer = try f.folder("outer")
        for name in ["01", "02", "03"] {
            let folder = try f.pack(name, charts: [1])
            if name == "02" { try Data("name='bad".utf8).write(to: folder.appendingPathComponent("config.toml")) }
            try FileManager.default.moveItem(at: folder, to: outer.appendingPathComponent(name))
        }
        let result = try receive(f, outer)
        let packs = try result["packs"].items
        #expect(try packs.map { try $0["folder"].text } == ["01", "02", "03"])
        #expect(try packs.map { try $0["result"].text } == ["imported", "rejected", "imported"])
        #expect(try packs[1]["reason"].text.contains("config.toml"))
        #expect(try result["notes"].strings.contains { $0.contains("外层") })
        #expect(try f.library.list()["packs"].items.count == 2)
        let empty = try f.folder("preview")
        try Data("picture".utf8).write(to: empty.appendingPathComponent("preview.png"))
        let report = try receive(f, empty)["packs"].items[0]
        #expect(try report["reason"].text.contains("没有可以使用的文件"))
    }
}
