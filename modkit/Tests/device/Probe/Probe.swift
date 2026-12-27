import Foundation
#if canImport(Android)
import Android
#endif
import PJDModKit
import PJDFCases

// 只编入试验动态库。返回的首字节对应命令行退出码，其余是标准输出或错误输出。
@_cdecl("pjdfa_probe")
public func probe(_ bytes: UnsafePointer<UInt8>, _ length: Int, _ count: UnsafeMutablePointer<Int>) -> UnsafeMutableRawPointer {
    let data = Data(bytes: bytes, count: length)
    var answer = Data()
    do {
        guard let newline = data.firstIndex(of: 10) else { throw ModKitError("缺少命令名") }
        let name = String(decoding: data.prefix(newline), as: UTF8.self)
        if name == "crash" { answer.append(probeBounds(length)) }
        guard name == "device-check" else { throw ModKitError("unknown operation \(name)") }
        let request = try JSON.parse(Data(data.dropFirst(newline + 1)), name: "stdin")
        let result = try deviceCheck(request).canonical()
        answer.append(0)
        answer.append(result)
    } catch {
        let message = (error as? ModKitError)?.message ?? error.localizedDescription
        answer.append(1)
        answer.append(contentsOf: (message + "\n").utf8)
    }
    count.pointee = answer.count
    let output = malloc(answer.count)!
    answer.copyBytes(to: output.assumingMemoryBound(to: UInt8.self), count: answer.count)
    return output
}

@inline(never)
private func probeBounds(_ index: Int) -> UInt8 {
    let bytes: [UInt8] = [1]
    return bytes[index]
}
