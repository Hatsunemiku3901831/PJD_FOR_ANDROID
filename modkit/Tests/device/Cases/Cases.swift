import Foundation
import PJDModKit

// 命令行与试验应用共用一套输入。所有文件都相对于各自的测试目录。
package func deviceCheck(_ request: JSON) throws -> JSON {
    let kind = try request["kind"].text
    switch kind {
    case "json":
        let value = try request["value"]
        return try ["value": value, "hash": .string(fingerprint(value))]
    case "digest":
        return try ["hash": .string(digest(request["path"].text))]
    case "archive":
        let file = try URL(fileURLWithPath: request["path"].text)
        let output = URL(fileURLWithPath: "out").appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: output) }
        try extractArchive(file, to: output)
        return try ["files": payloadFiles(output.path)]
    case "farc":
        let (name, data) = try farcUnpack(read(request["path"]))
        return try ["name": .string(name), "data": .string(farcPack(name, data).base64EncodedString())]
    case "chart":
        let chart = try backgroundChart(read(request["path"]), movie: request["movie"].boolean)
        return ["data": .string(chart.base64EncodedString())]
    case "catalog":
        let merged = try extendPV(read(request["path"]), request["parts"].items.map(read))
        return ["data": .string(merged.base64EncodedString())]
    case "relative":
        return try ["path": .string(safeRelative(request["path"].text))]
    default:
        throw ModKitError("未知试验 \(kind)")
    }
}

private func read(_ path: JSON) throws -> Data {
    try Data(contentsOf: URL(fileURLWithPath: path.text))
}
