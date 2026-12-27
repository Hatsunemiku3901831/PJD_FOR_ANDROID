import Foundation
import Testing
@testable import PJDModKit

final class AndroidArchiveTests {
    private let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)

    deinit { try? FileManager.default.removeItem(at: root) }

    private func unpack(_ base64: String) throws -> URL {
        let file = root.appendingPathComponent("sample")
        let out = root.appendingPathComponent("out")
        try Data(base64Encoded: base64)!.writeFile(file)
        try extractArchive(file, to: out)
        return out
    }

    @Test(arguments: [zip, seven, rar4, rar5])
    func unicodePaths(_ archive: String) throws {
        let out = try unpack(archive)
        let path = "中文目录/日本語カナ.txt"
        #expect(try inventory(out.path) == [path])
        #expect(try digest(out.appendingPathComponent(path).path) ==
                "e0b832534ed889ebf67993b8b8fc0304b3e95ccc1e23af1bcc63d90d2913f1bd")
    }

    @Test(arguments: [badFlag, badFlagWithUnicodeExtra])
    func utf8Flag(_ archive: String) throws {
        let error = #expect(throws: ModKitError.self) { try unpack(archive) }
        #expect(error?.message.hasPrefix("无效 ZIP UTF-8 文件名 ") == true)
    }

    #if !canImport(Darwin)
    @Test(arguments: [bzZip, bzSeven])
    func bzip2(_ archive: String) throws {
        let error = #expect(throws: ModKitError.self) { try unpack(archive) }
        #expect(error?.message == "压缩方式不支持，请解压后重新打包")
    }
    #endif
}

// 自制单文件包，内容是 "archive sample\n"。ZIP 用 Python zipfile，其余按格式写入存储块。
private let zip = "UEsDBBQAAAgAAAAAIQAs/BsoDwAAAA8AAAAgAAAA5Lit5paH55uu5b2VL+aXpeacrOiqnuOCq+ODii50eHRhcmNoaXZlIHNhbXBsZQpQSwECFAMUAAAIAAAAACEALPwbKA8AAAAPAAAAIAAAAAAAAAAAAAAAgAEAAAAA5Lit5paH55uu5b2VL+aXpeacrOiqnuOCq+ODii50eHRQSwUGAAAAAAEAAQBOAAAATQAAAAAA"
private let seven = "N3q8ryccAASsq4FPDwAAAAAAAABAAAAAAAAAAFZBRihhcmNoaXZlIHNhbXBsZQoBBAYAAQkPAAcLAQABAQAMDwoBLPwbKAAIAAAFAREfAC1Oh2XudlVfLwDlZSxnnoqrMMowLgB0AHgAdAAAAAAA"
private let rar4 = "UmFyIRoHAM+QcwAADQAAAAAAAABXenQAgkAADwAAAA8AAAACLPwbKAAAIQAUMCAAIAAAAOS4reaWh+ebruW9lVzml6XmnKzoqp7jgqvjg4oudHh0YXJjaGl2ZSBzYW1wbGUKBLB7AAAHAA=="
private let rar5 = "UmFyIRoHAQDFGjMyAwEAAKHz8bAtAgIPBA8gLPwbKAAAIOS4reaWh+ebruW9lS/ml6XmnKzoqp7jgqvjg4oudHh0YXJjaGl2ZSBzYW1wbGUKGbI6NQMFAAA="

// 名为 CP932 的「あ.txt」，强制置位 0x800。第二份另有 CRC 正确的 0x7075 字段。
private let badFlag = "UEsDBBQAAAgAAAAAIQAs/BsoDwAAAA8AAAAGAAAAgqAudHh0YXJjaGl2ZSBzYW1wbGUKUEsBAhQDFAAACAAAAAAhACz8GygPAAAADwAAAAYAAAAAAAAAAAAAAIABAAAAAIKgLnR4dFBLBQYAAAAAAQABADQAAAAzAAAAAAA="
private let badFlagWithUnicodeExtra = "UEsDBBQAAAgAAAAAIQAs/BsoDwAAAA8AAAAGACkAgqAudHh0dXAlAAG81QYx5Lit5paH55uu5b2VL+aXpeacrOiqnuOCq+ODii50eHRhcmNoaXZlIHNhbXBsZQpQSwECFAMUAAAIAAAAACEALPwbKA8AAAAPAAAABgApAAAAAAAAAAAAgAEAAAAAgqAudHh0dXAlAAG81QYx5Lit5paH55uu5b2VL+aXpeacrOiqnuOCq+ODii50eHRQSwUGAAAAAAEAAQBdAAAAXAAAAAAA"

// 同一文件用 Python bz2 压缩，分别写入 ZIP 方法 12 和 7z 编码器 0x040202。
private let bzZip = "UEsDBC4AAAgMAAAAIQAs/BsoNQAAAA8AAAAgAAAA5Lit5paH55uu5b2VL+aXpeacrOiqnuOCq+ODii50eHRCWmg5MUFZJlNZ42gJWAAAAdGAABBAACpmWQAgACKYAZCAaAH8FGG8OlAeF3JFOFCQ42gJWFBLAQIuAy4AAAgMAAAAIQAs/BsoNQAAAA8AAAAgAAAAAAAAAAAAAACAAQAAAADkuK3mlofnm67lvZUv5pel5pys6Kqe44Kr44OKLnR4dFBLBQYAAAAAAQABAE4AAABzAAAAAAA="
private let bzSeven = "N3q8ryccAAT1F7jaNQAAAAAAAABCAAAAAAAAAD7Bg6dCWmg5MUFZJlNZ42gJWAAAAdGAABBAACpmWQAgACKYAZCAaAH8FGG8OlAeF3JFOFCQ42gJWAEEBgABCTUABwsBAAEDBAICDA8KASz8GygACAAABQERHwAtTodl7nZVXy8A5WUsZ56KqzDKMC4AdAB4AHQAAAAAAA=="
