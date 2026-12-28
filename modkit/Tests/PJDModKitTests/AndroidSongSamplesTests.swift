import Foundation
import Testing
@testable import PJDModKit

func inspectedPack(_ folder: URL, official: [String: String] = [:]) throws -> AndroidInput {
    let config = try toml(Data(contentsOf: resolve([folder], "config.toml")))
    let index = try JSON.object(inventory(folder.path).map { ($0, [:]) })
    let view = try AndroidUpdate(folder: folder, config: config, index: index) { _ in folder }
    return try AndroidInput(view, name: folder.lastPathComponent, originals: folder, official: official)
}

struct AndroidSongSamplesTests {
    // 直接读每份原件，保留歌表给出的全部行，不经过应用、排序或发号。
    @Test func inspectSources() throws {
        let fixture = try DeviceFixture()
        let pack = try fixture.pack("sample", charts: [1], fields: ["song_name_reading=A", "date=1", "bpm=120"])
        let sample = try inspectedPack(pack)
        let selected = try sample.songRows { _ in }
        #expect(try selected[0]["revision"].text == "e9f272ab37845220ee974babaa9e85006b429b8e1af51acafc7136782e2fa818")
        guard let path = ProcessInfo.processInfo.environment["PJD_SONG_CASE"] else { return }
        let out = URL(fileURLWithPath: path)
        let request = try JSON.read(out.appendingPathComponent("request.json").path)
        let mods = try URL(fileURLWithPath: request["mods"].text)
        for name in try request["folders"].strings {
            let source = mods.appendingPathComponent(name)
            let output = out.appendingPathComponent(name + ".json")
            do {
                let pack = try inspectedPack(source)
                let rows: [JSON]
                if pack.core != nil {
                    // K6 仍逐号核实原始登记。K15 的入库断言另外要求零歌。
                    let tracks = try songRegistrations(pack.config, prefix: pack.id, included: pack.roots.includes,
                                                       index: pack.files, invalidID: nil)
                    rows = try tracks.map { try AndroidInput.songRow($0, files: pack.files) }
                } else {
                    rows = try pack.songRows { _ in }
                }
                try JSON.array(rows).save(output.path)
            } catch {
                try JSON.object([("error", .string(importReason(error)))]).save(output.path)
            }
        }
    }
}
