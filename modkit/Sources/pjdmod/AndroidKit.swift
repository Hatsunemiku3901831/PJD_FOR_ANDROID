import CKitSupport
import Foundation
import PJDModKit

package typealias Operation = (JSON) throws -> JSON
package let androidOperations = Dictionary(uniqueKeysWithValues:
    [["game-keys": storeGameKeys, "game-scan": scanGame, "game-import": importGame],
     deviceCommands, libraryCommands, overlayCommands, resourceCommands, costumeCommands, debugCommands].flatMap { $0 })

package func androidResponse(_ name: String, _ input: Data, work: AndroidWork = AndroidWork()) -> Data {
    do {
        return try work.run {
            guard let operation = androidOperations[name] else { return failure("invalid", "不支持这项操作") }
            guard let request = try? JSON.parse(input, name: "请求"), case .object = request else {
                return failure("invalid", "请求必须是有效的 JSON 对象")
            }
            try AndroidWork.check()
            do {
                let result: JSON = try ["ok": operation(request)]
                return try result.canonical()
            } catch where AndroidFailure.noSpace(error) {
                let target = (try? request.url("mods")) ?? (try? request.url("out")) ?? (try? request.url("scratch"))
                guard let target else { throw error }
                let folder = FileManager.default.fileExists(atPath: target.path) ? target : target.deletingLastPathComponent()
                throw AndroidWork.space(at: folder)
            }
        }
    } catch AndroidFailure.busy {
        return failure("busy", "内核正在处理另一项请求")
    } catch AndroidFailure.space(let message) {
        return failure("space", message)
    } catch {
        if work.stopped { return failure("cancelled", "已取消") }
        if let detail = (error as? ModKitError)?.message {
            let chinese = detail.unicodeScalars.contains { (0x4e00...0x9fff).contains($0.value) }
            return failure("invalid", chinese ? detail : "输入内容不正确，请检查文件或参数")
        }
        if AndroidFailure.noSpace(error) {
            return failure("space", "剩余空间不足，请腾出空间后重试")
        }
        return failure("io", "文件读写失败，请检查文件是否存在并确认可用空间")
    }
}

private func failure(_ code: String, _ message: String) -> Data {
    let result: JSON = ["error": ["code": .string(code), "message": .string(message)]]
    return try! result.canonical()
}

@_cdecl("pjd_call")
public func androidCall(_ operation: UnsafePointer<CChar>?, _ json: UnsafePointer<CChar>?,
                        _ progress: pjd_progress_fn?, _ cancelled: pjd_cancelled_fn?,
                        _ context: UnsafeMutableRawPointer?) -> UnsafeMutablePointer<CChar> {
    let work = AndroidWork(progress: { stage, done, total, written in
        progress?(context, stage, Int64(done), Int64(total), Int64(written))
    }, cancelled: { (cancelled?(context) ?? 0) != 0 })
    let name = operation.flatMap { String(validatingCString: $0) } ?? ""
    let input = json.map { Data(bytes: $0, count: strlen($0)) } ?? Data()
    let bytes = androidResponse(name, input, work: work)
    let buffer = UnsafeMutablePointer<CChar>.allocate(capacity: bytes.count + 1)
    bytes.copyBytes(to: UnsafeMutableRawBufferPointer(start: buffer, count: bytes.count))
    buffer[bytes.count] = 0
    return buffer
}

@_cdecl("pjd_free")
public func androidFree(_ response: UnsafeMutablePointer<CChar>?) {
    response?.deallocate()
}

@_cdecl("pjd_kit_version")
public func androidVersion() -> UnsafePointer<CChar>? { pjdfa_build_id() }
