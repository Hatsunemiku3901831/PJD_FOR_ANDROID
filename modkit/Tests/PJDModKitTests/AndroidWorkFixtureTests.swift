import Foundation
import Testing
@testable import PJDModKit

struct AndroidWorkFixtureTests {
    @Test func exportsWorkFixture() throws {
        let fixture = try DeviceFixture()
        let folder = try fixture.pack("Sample", charts: [1])
        var stages = [String]()
        let report = try fixture.library.importSource(
            folder, available: 8 << 30, media: fixture.media, imported: "2026-12-27T00:00:00Z",
            progress: { stage, _, _, _ in stages.append(stage) })
        let pack = try #require(report["packs"].items.first)
        #expect(try pack["result"].text == "imported")
        #expect(try pack["name"].text == "Sample")
        let songs = try pack["songs"].items
        try #require(songs.count == 1)
        #expect(try songs[0]["status"].text == "ok")
        #expect(try songs[0]["original"].integer == 101)
        #expect(stages.contains("转制"))
        #expect(stages.contains("入库"))
        #expect(try fixture.library.list()["packs"].items.count == 1)

        // 电脑端验收脚本指定一个全新的临时目录。平时运行内核用例只做上面的导入检查。
        if let directory = ProcessInfo.processInfo.environment["PJD_WORK_FIXTURE_OUT"] {
            let out = URL(fileURLWithPath: directory)
            try FileManager.default.copyItem(at: fixture.root.appendingPathComponent("DeviceBase"),
                                             to: out.appendingPathComponent("base"))
            try FileManager.default.copyItem(at: folder, to: out.appendingPathComponent("Sample"))
            #if PJD_CUTS
            try DeviceMovieTests().vp9().write(to: out.appendingPathComponent("sample.usm"))
            // GROUP-ENABLE。停用种子、单份完整版、整批两份。由 Python 设置同一身份并控制重开时机。
            for (name, number, charts) in [("off", 42, [1]), ("only", 12, [1]), ("01", 40, [1, 2]), ("02", 41, [2])] {
                let sample = try fixture.pack(name, charts: charts, first: number)
                try FileManager.default.copyItem(at: sample, to: out.appendingPathComponent(name))
            }
            #endif
        }
    }
}
