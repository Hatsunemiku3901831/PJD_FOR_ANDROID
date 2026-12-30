import Foundation

/// 摘要只包含表头和实际选择的行。首行为本体，其余按十进制编号升序，每行以 LF 结束。
package struct AndroidImages {
    package let images: [(name: String, image: AndroidRomImage)]
    package let digest: String

    package init(_ directory: URL, manifest: URL, selected: [String]) throws {
        let rows = try GameRecord.selected(manifest, names: selected)
        let canonical = ([GameRecord.header] + rows.map(\.line)).joined(separator: "\n") + "\n"
        digest = sha256(Data(canonical.utf8))
        images = try rows.map { row in
            let file = row.url(directory)
            return (row.name, try AndroidRomImage(file, bytes: row.bytes, index: row.index))
        }
    }
}

struct GameRecord {
    static let header = "name\ttitle\tversion\tbytes\tsha256\tindex\tlabel\tsongs"
    let line: String, name: String, number: Int, bytes: Int, index: String

    let title: String, label: String, version: Int, sha256: String

    func url(_ game: URL) -> URL {
        game.appendingPathComponent(name == "romfs" ? "romfs.img" : "aoc/\(name).img")
    }

    static func read(_ file: URL) throws -> [String: Self] {
        let label = file.lastPathComponent
        let lines: [Data]
        do {
            lines = try Data(contentsOf: file).lines()
        } catch {
            throw ModKitError("\(label) 无法读取镜像清单，\(error.localizedDescription)")
        }
        try require(lines.first == Data(header.utf8), "\(label) 镜像清单表头不符")
        var rows = [String: Self]()
        for (i, bytes) in lines.dropFirst().enumerated() {
            let row = try Self(bytes, source: "\(label) 第 \(i + 2) 行")
            try require(rows[row.name] == nil, "\(label) 重复的镜像 \(row.name)")
            rows[row.name] = row
        }
        return rows
    }

    static func selected(_ file: URL, names: [String]) throws -> [Self] {
        let rows = try read(file), label = file.lastPathComponent
        var selected = Set(names)
        try require(selected.count == names.count, "\(label) 选中的镜像编号有重复")
        selected.insert("romfs")
        return try selected.map { name in
            guard let row = rows[name] else { throw ModKitError("\(label) 未登记镜像 \(name)") }
            return row
        }.sorted { $0.number < $1.number }
    }

    init(_ data: Data, source: String) throws {
        guard let text = String(data: data, encoding: .utf8) else { throw ModKitError("\(source) 不是 UTF-8") }
        let fields = text.split(separator: "\t", omittingEmptySubsequences: false)
        guard fields.count == 8, UInt64(fields[1], radix: 16) != nil, let revision = Int(fields[2]),
              let size = Int(fields[3]), size > 0,
              fields[4].wholeMatch(of: #/[0-9a-f]{64}/#) != nil, fields[5].wholeMatch(of: #/[0-9a-f]{64}/#) != nil
        else { throw ModKitError("\(source) 镜像清单字段不符") }
        line = text
        name = String(fields[0])
        title = String(fields[1])
        version = revision
        label = String(fields[6])
        sha256 = String(fields[4])
        bytes = size
        index = String(fields[5])
        if name == "romfs" {
            number = 0
        } else {
            guard let id = Int(name), id > 0, String(id) == name else {
                throw ModKitError("\(source) 镜像编号无效 \(name)")
            }
            number = id
        }
    }
}
