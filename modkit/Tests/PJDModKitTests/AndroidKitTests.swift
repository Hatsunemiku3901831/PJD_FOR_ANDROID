import Foundation
import Testing
@testable import PJDModKit
@testable import PJDKit

struct AndroidKitTests {
    private func reply(_ operation: String, _ json: String) throws -> String {
        let result = androidCall(operation, json, nil, nil, nil)
        defer { androidFree(result) }
        return String(cString: result)
    }

    @Test func canonicalResponses() throws {
        #expect(try reply("device-inspect", #"{"files":[]}"#) == #"{"ok":{"files":[]}}"#)
        for (name, input, code) in [
            ("device-inspect", "{", "invalid"), ("device-inspect", "[]", "invalid"),
            ("device-inspect", "{}", "invalid"), ("device-check", "{}", "invalid"),
            ("device-inspect", #"{"files":[["bad"]]}"#, "invalid"),
            ("device-chart", #"{"source":[1],"movie":true,"out":"unused"}"#, "invalid"),
            ("device-chart", #"{"source":"/missing/pjdfa.dsc","movie":true,"out":"unused"}"#, "io"),
        ] {
            let result = try JSON.parse(Data(reply(name, input).utf8), name: name)
            #expect(try result.pairs.map(\.0) == ["error"])
            #expect(try result["error"]["code"].text == code)
            #expect(try result["error"]["message"].text.unicodeScalars.contains { $0.value >= 0x4e00 })
        }
        let null = androidCall(nil, nil, nil, nil, nil)
        let invalid = try JSON.parse(Data(String(cString: null).utf8), name: "null")
        androidFree(null)
        #expect(try invalid["error"]["code"].text == "invalid")
        androidFree(nil)
    }

    private final class Events {
        var stage = "", nested = "", calls = 0
        let thread = Thread.current
    }

    @Test func callbackLifetime() throws {
        let events = Events()
        let result = androidCall("device-inspect", #"{"files":[]}"#, { context, stage, done, total, written in
            let events = Unmanaged<Events>.fromOpaque(context!).takeUnretainedValue()
            events.calls += 1
            events.stage = String(cString: stage!)
            #expect(Thread.current === events.thread)
            #expect(done == 0 && total == 0 && written == 0)
            let nested = androidCall("device-inspect", #"{"files":[]}"#, nil, nil, nil)
            events.nested = String(cString: nested)
            androidFree(nested)
        }, nil, Unmanaged.passUnretained(events).toOpaque())
        androidFree(result)
        #expect(events.stage == "检查")
        let response = try JSON.parse(Data(events.nested.utf8), name: "nested")
        #expect(try response["error"]["code"].text == "busy")
        #expect(try reply("device-inspect", #"{"files":[]}"#) == #"{"ok":{"files":[]}}"#)
        #expect(events.calls == 1)
    }

    @Test func archiveCancellation() throws {
        let fixture = try DeviceFixture()
        let file = fixture.root.appendingPathComponent("songs.zip")
        try androidMixedArchive.write(to: file)
        var stage = ""
        let work = AndroidWork(progress: { name, _, _, _ in stage = name }, cancelled: { !stage.isEmpty })
        let start = ProcessInfo.processInfo.systemUptime
        let error = #expect(throws: ModKitError.self) {
            try work.run {
                try fixture.library.importSource(file, available: .max, media: fixture.media, imported: "now",
                                                  progress: AndroidWork.report, cancelled: AndroidWork.cancelled)
            }
        }
        #expect(ProcessInfo.processInfo.systemUptime - start < 2)
        #expect(error?.message == "已取消")
        #expect(stage == "解包")
        #if DEBUG
        let request: JSON = [
            "source": .string(file.path), "base": .string(fixture.root.appendingPathComponent("DeviceBase").path),
            "mods": .string(fixture.mods.path), "media": .string(fixture.media.path), "imported": .string("now"),
            "available": .int(0),
        ]
        for (source, code) in [(JSON.array([]), "invalid"), (.string(file.path + ".missing"), "io")] {
            let input = try request.merging(["source": source]).canonical()
            let response = try reply("device-import", String(decoding: input, as: UTF8.self))
            let error = try JSON.parse(Data(response.utf8), name: "source")
            #expect(try error["error"]["code"].text == code)
        }
        let first = try reply("device-import", String(decoding: request.canonical(), as: UTF8.self))
        let noSpace = try JSON.parse(Data(first.utf8), name: "space")
        #expect(try noSpace["error"]["code"].text == "space")
        // P03 按解开后的实际字节报数。
        #expect(try noSpace["error"]["message"].text.contains("可用 0 字节"))
        let json = try String(decoding: request.merging(["available": .int(.max)]).canonical(), as: UTF8.self)
        let events = Events()
        let response = androidCall("device-import", json, { context, stage, _, _, _ in
            let events = Unmanaged<Events>.fromOpaque(context!).takeUnretainedValue()
            events.stage = String(cString: stage!)
        }, { context in
            let events = Unmanaged<Events>.fromOpaque(context!).takeUnretainedValue()
            return events.stage == "解包" ? 1 : 0
        }, Unmanaged.passUnretained(events).toOpaque())
        defer { androidFree(response) }
        let result = try JSON.parse(Data(String(cString: response).utf8), name: "cancel")
        #expect(try result["error"]["code"].text == "cancelled")
        #expect(events.stage == "解包")
        #endif
        #expect(try inventory(fixture.mods.path).isEmpty)
        #expect(try FileManager.default.contentsOfDirectory(atPath: fixture.mods.appendingPathComponent("tmp").path).isEmpty)
    }

    #if DEBUG
    @Test func waitAtImportStage() throws {
        let fixture = try DeviceFixture()
        let root = fixture.root
        let zip = root.appendingPathComponent("test.zip")
        try androidMixedArchive.write(to: zip)
        let source = try fixture.pack("Sample", charts: [1])
        let marker = fixture.mods.appendingPathComponent("tmp/debug-stage")
        for stage in ["解包", "转制", "入库"] {
            let request: JSON = [
                "source": .string((stage == "解包" ? zip : source).path),
                "stage": .string(stage), "seconds": .int(3), "available": .int(8 << 30),
                "mods": .string(fixture.mods.path), "base": .string(root.appendingPathComponent("DeviceBase").path),
                "media": .string(fixture.media.path), "imported": .string("now"),
            ]
            var observed: TimeInterval?
            let work = AndroidWork(cancelled: {
                guard (try? String(contentsOf: marker, encoding: .utf8)) == stage else { return false }
                observed = ProcessInfo.processInfo.systemUptime
                return true
            })
            let raw = try androidResponse("debug-wait", request.canonical(), work: work)
            let response = try JSON.parse(raw, name: stage)
            let when = try #require(observed)
            #expect(ProcessInfo.processInfo.systemUptime - when < 2)
            #expect(try response["error"]["code"].text == "cancelled")
            #expect(try inventory(fixture.mods.path).isEmpty)
        }
        #expect(androidOperations["debug-trap"] != nil)
    }
    #endif

    private func source(_ fixture: DeviceFixture) throws -> URL {
        let root = fixture.root.appendingPathComponent("source-packs")
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        for (id, variant) in [("first", 1), ("second", 2)] {
            let folder = try fixture.pack(id, charts: [variant], first: 100 + variant) // S06，验两首各自发号，用不同原号。
            try FileManager.default.moveItem(at: folder, to: root.appendingPathComponent(id))
        }
        return root
    }

    @Test func stagedImport() throws {
        let fixture = try DeviceFixture()
        let folder = try source(fixture)
        var staged = 0
        let result = try fixture.library.importSource(folder, available: .max, media: fixture.media, imported: "now",
            progress: { stage, _, _, _ in
                if stage == "入库" {
                    staged += 1
                    #expect(!FileManager.default.fileExists(atPath: fixture.mods.appendingPathComponent("Packs").path))
                }
            })
        #expect(staged == 2)
        #expect(try result["packs"].items.map { try $0["result"].text } == ["imported", "imported"])
        let packs = try fixture.library.list()["packs"].items
        let slots = try packs.map { try $0["songs"].items[0]["slot"].integer }
        #expect(Set(slots).count == 2)
    }

    @Test func cancelBeforePublish() throws {
        let fixture = try DeviceFixture()
        let old = try fixture.pack("old", charts: [3])
        _ = try fixture.library.importSource(old, available: .max, media: fixture.media, imported: "old")
        let before = try payloadFiles(fixture.mods.path)
        let folder = try source(fixture)
        var staged = 0
        let error = #expect(throws: ModKitError.self) {
            try fixture.library.importSource(folder, available: .max, media: fixture.media, imported: "now",
                progress: { stage, _, _, _ in if stage == "入库" { staged += 1 } }, cancelled: { staged == 2 })
        }
        #expect(error?.message == "已取消")
        #expect(staged == 2)
        #expect(try before.matches(payloadFiles(fixture.mods.path)))
        #expect(try FileManager.default.contentsOfDirectory(atPath: fixture.mods.appendingPathComponent("tmp").path).isEmpty)
    }

    @Test func fixtureBoundaries() throws {
        let fixture = try DeviceFixture()
        let base = fixture.root.appendingPathComponent("DeviceBase")
        let request: JSON = ["base": .string(base.path), "mods": .string(fixture.mods.path)]
        let input = try String(decoding: request.canonical(), as: UTF8.self)
        let response = try JSON.parse(Data(reply("device-list", input).utf8), name: "list")
        #if DEBUG
        #expect(try response["ok"]["packs"].items.isEmpty)
        try Data("{}".utf8).write(to: base.appendingPathComponent("files/assets.json"))
        let altered = try JSON.parse(Data(reply("device-list", input).utf8), name: "changed")
        #expect(try altered["error"]["code"].text == "invalid")
        #else
        #expect(try response["error"]["code"].text == "invalid")
        #endif
    }

    @Test func cancelApply() throws {
        let f = try DeviceFixture()
        for (id, n) in [("first", 1), ("second", 2)] {
            _ = try f.library.importSource(f.pack(id, charts: [n]), available: .max, media: f.media, imported: id)
            if n == 1 { try f.library.apply(mounted: []) }
        }
        let before = try payloadFiles(f.mods.path)
        // U11，新结果已写齐，还没有发布。
        var stage = ""
        let work = AndroidWork(progress: { name, _, _, _ in stage = name }, cancelled: {
            let tmp = f.mods.appendingPathComponent("tmp")
            let folders = try? FileManager.default.contentsOfDirectory(at: tmp, includingPropertiesForKeys: nil)
            return folders?.contains { folder in
                FileManager.default.fileExists(atPath: folder.appendingPathComponent("commit/data/applied/2/result.json").path)
            } == true
        })
        let error = #expect(throws: ModKitError.self) {
            try work.run { try f.library.apply(mounted: []) }
        }
        #expect(error?.message == "已取消")
        #expect(stage == "应用")
        #expect(try before.matches(payloadFiles(f.mods.path)))
        #expect(try FileManager.default.contentsOfDirectory(atPath: f.mods.appendingPathComponent("tmp").path).isEmpty)
    }

    @Test func chunkCancellation() throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        try Data(count: 4 << 20).write(to: root)
        var polls = 0, times = [TimeInterval]()
        let work = AndroidWork(progress: { _, _, _, _ in times.append(ProcessInfo.processInfo.systemUptime) },
                               cancelled: { polls += 1; return polls == 2 })
        let error = #expect(throws: ModKitError.self) {
            try work.run {
                for n in 0..<1000 { AndroidWork.report("检查", n, 1000, n) }
                Thread.sleep(forTimeInterval: 0.11)
                AndroidWork.report("检查", 1000, 1000, 1000)
                _ = try digest(root.path)
            }
        }
        #expect(error?.message == "已取消")
        #expect(times.count >= 2)
        #expect(zip(times, times.dropFirst()).allSatisfy { $1 - $0 >= 0.099 })
        #expect(!AndroidWork.cancelled())
        #expect(polls == 2)
    }
}
