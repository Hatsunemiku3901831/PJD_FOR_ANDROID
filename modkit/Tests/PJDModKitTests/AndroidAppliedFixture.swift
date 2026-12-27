import Foundation
import Testing
@testable import PJDModKit

func appliedFolder(_ mods: URL) throws -> URL {
    let path = try JSON.read(mods.appendingPathComponent("current").path)["result"].text
    let file = mods.appendingPathComponent(path)
    try #require(file.lastPathComponent == "result.json" && exists(file))
    return file.deletingLastPathComponent()
}

func appliedFile(_ mods: URL, _ gamePath: String) throws -> URL {
    let folder = try appliedFolder(mods)
    let map = try String(contentsOf: folder.appendingPathComponent("files.map"), encoding: .utf8)
    let rows: [[Substring]] = map.split(separator: "\n").map { $0.split(separator: "\t") }
    let key = "/" + gamePath
    let matches = rows.filter { $0.count == 3 && String($0[0]) == key }
    try #require(matches.count == 1)
    let file = folder.appendingPathComponent(String(matches[0][1])).standardizedFileURL
    let size = try file.resourceValues(forKeys: [.fileSizeKey]).fileSize
    try #require(size == Int(matches[0][2]))
    return file
}
