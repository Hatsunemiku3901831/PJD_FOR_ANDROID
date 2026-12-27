import Foundation
import Testing
@testable import PJDModKit
@testable import PJDKit

#if DEBUG
struct AndroidSpaceTests {
    @Test func fullDuringImport() throws {
        let fixture = try DeviceFixture()
        let old = try fixture.pack("original", charts: [3])
        _ = try fixture.library.importSource(old, available: .max, media: fixture.media, imported: "old")
        let before = try payloadFiles(fixture.mods.path)
        let archive = fixture.root.appendingPathComponent("test.zip")
        try androidMixedArchive.write(to: archive)
        let folder = try fixture.pack("movie", charts: [1])
        let movie = DeviceMovieTests().mp4()
        try movie.writeFile(folder.appendingPathComponent("rom/movie/pv_101.mp4"))
        let temp = fixture.mods.appendingPathComponent("tmp")
        // 压缩包的第一个文件解压后是 24 字节。影片写满要上报，不能按坏片退回封面。
        // R08 导入时只在库中的原相对路径写一次影片成品。
        for (source, file, size) in [(archive, "config.toml", 24), (folder, "pv_101.mp4", movie.count)] {
            let request: JSON = [
                "source": .string(source.path), "base": .string(fixture.root.appendingPathComponent("DeviceBase").path),
                "mods": .string(fixture.mods.path), "media": .string(fixture.media.path), "imported": .string("now"),
                "available": .int(.max),
            ]
            let work = AndroidWork()
            var failed = false
            work.beforeWrite = { target in
                if target.lastPathComponent == file {
                    failed = true
                    if source == archive { throw POSIXError(.ENOSPC) }
                    throw CocoaError(.fileWriteOutOfSpace)
                }
            }
            let response = try androidResponse("device-import", request.canonical(), work: work)
            let result = try JSON.parse(response, name: file)
            #expect(failed)
            #expect(try result["error"]["code"].text == "space")
            let message = try result["error"]["message"].text
            #expect(message.contains("需要 \(size) 字节"))
            #expect(message.contains(#/可用 [0-9]+ 字节/#))
            #expect(try before.matches(payloadFiles(fixture.mods.path)))
            #expect(try FileManager.default.contentsOfDirectory(atPath: temp.path).isEmpty)
        }
    }
}
#endif
