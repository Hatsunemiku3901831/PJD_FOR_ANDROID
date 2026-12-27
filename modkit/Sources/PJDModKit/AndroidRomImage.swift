import Foundation

/// 常驻目录和文件范围。数据区只读取调用者需要的片段。
package struct AndroidRomImage {
    package let bytes: Int, index: String, paths: [String]
    private let source: ImageFile
    private let files: [Data: (start: Int, size: Int, damaged: Bool)]
    private let directories: [Data: [String]]

    package init(_ url: URL, bytes expectedBytes: Int? = nil, index expectedIndex: String? = nil) throws {
        let source = try ImageFile(url)
        self.source = source
        bytes = source.length
        if let expectedBytes {
            try require(bytes == expectedBytes, "\(source.name) 大小不符，需要 \(expectedBytes) 字节，实际 \(bytes)")
        }
        let head = try source.read(0, 32)
        try require(head.starts(with: "DMROMFS1".utf8), "\(source.name) 镜像头标识不符")
        let start = try head.imageNumber(8, source.name), size = try head.imageNumber(16, source.name)
        let count = try head.imageNumber(24, source.name)
        try require(start >= 32 && size == bytes - start && count > 0 && count <= size / 24,
                    "\(source.name) 索引越界，偏移 \(start)，大小 \(size)，条目 \(count)")
        let raw = try source.read(start, size)
        index = sha256(head + raw)
        if let expectedIndex {
            try require(index == expectedIndex, "\(source.name) 索引摘要不符，需要 \(expectedIndex)，实际 \(index)")
        }
        let table = try ImageTable(raw, count: count, end: start, name: source.name)
        paths = table.paths.sorted { $0.utf8.lexicographicallyPrecedes($1.utf8) }
        files = table.files
        directories = table.directories
    }

    package func list(_ directory: String = "") throws -> [String] {
        guard let names = directories[Data(directory.utf8)] else {
            throw ModKitError("\(source.name) 没有目录 \(directory)")
        }
        return names
    }

    package func size(_ path: String) throws -> Int {
        try file(path).size
    }

    package func read(_ path: String) throws -> Data {
        let span = try file(path)
        return try source.read(span.start, span.size)
    }

    package func read(_ path: String, offset: Int, count: Int) throws -> Data {
        let span = try file(path)
        try require(offset >= 0 && count >= 0 && count <= span.size - offset,
                    "\(source.name) \(path) 读取越界，偏移 \(offset)，大小 \(count)，文件长度 \(span.size)")
        return try source.read(span.start + offset, count)
    }

    private func file(_ path: String) throws -> (start: Int, size: Int) {
        guard let item = files[Data(path.utf8)] else { throw ModKitError("\(source.name) 没有文件 \(path)") }
        try require(!item.damaged, "\(source.name) \(path) 已标记为损坏")
        return (item.start, item.size)
    }
}

private struct ImageFile {
    let name: String, length: Int
    let handle: FileHandle

    init(_ url: URL) throws {
        name = url.lastPathComponent
        do {
            handle = try FileHandle(forReadingFrom: url)
            length = Int(try handle.seekToEnd())
        } catch {
            throw ModKitError("\(name) 无法打开镜像，\(error.localizedDescription)")
        }
    }

    func read(_ offset: Int, _ count: Int) throws -> Data {
        if count == 0 { return Data() }
        try AndroidWork.check()
        let bytes: Data
        do {
            try handle.seek(toOffset: UInt64(offset))
            bytes = try handle.read(upToCount: count) ?? Data()
        } catch {
            throw ModKitError("\(name) 读取失败，偏移 \(offset)，\(error.localizedDescription)")
        }
        try require(bytes.count == count, "\(name) 镜像截断，偏移 \(offset)，需要 \(count) 字节，读到 \(bytes.count)")
        return bytes
    }
}

private struct ImageTable {
    var paths = [String]()
    var files = [Data: (start: Int, size: Int, damaged: Bool)]()
    var directories = [Data: [String]]()

    init(_ raw: Data, count: Int, end: Int, name: String) throws {
        var names = [""]
        try require(raw[20] == 0 && raw[21] == 0 && raw[22] == 0, "\(name) 首项不是空名根目录")
        for i in 0..<count {
            try require(i < names.count, "\(name) 索引第 \(i) 项没有父目录")
            let path = names[i], entry = i * 24
            let start = try raw.imageNumber(entry, name), size = try raw.imageNumber(entry + 8, name)
            let kind = raw[entry + 22], flags = raw[entry + 23]
            let key = Data(path.utf8)
            if kind == 1 {
                try require(start >= 32 && size <= end - start && flags <= 1,
                            "\(name) 索引第 \(i) 项 \(path) 文件数据越界或标志无效")
                paths.append(path)
                files[key] = (start, size, flags == 1)
            } else {
                // 子项必须从下一条未分配的编号开始，既不能回指祖先，也不能重用另一目录的条目。
                try require(kind == 0 && flags == 0 && start == names.count && size <= count - start,
                            "\(name) 索引第 \(i) 项 \(path) 目录有环或子项越界")
                let children = try raw.imageNames(start..<(start + size), pool: count * 24, name: name)
                directories[key] = children
                for child in children { names.append(path.isEmpty ? child : path + "/" + child) }
            }
        }
    }
}

private extension Data {
    func imageNumber(_ offset: Int, _ name: String) throws -> Int {
        let value = withUnsafeBytes { UInt64(littleEndian: $0.loadUnaligned(fromByteOffset: offset, as: UInt64.self)) }
        guard let number = Int(exactly: value) else { throw ModKitError("\(name) 偏移 \(offset) 的数值越界") }
        return number
    }

    func imageNames(_ range: Range<Int>, pool: Int, name: String) throws -> [String] {
        var previous = Data(), result = [String]()
        for i in range {
            let entry = i * 24, offset = try word(entry + 16)
            let length = Int(self[entry + 20]) | Int(self[entry + 21]) << 8
            try require((1...768).contains(length) && length <= count - pool - offset,
                        "\(name) 索引第 \(i) 项名称越界")
            let raw = self[(pool + offset)..<(pool + offset + length)]
            guard !raw.contains(0), !raw.contains(47), previous.lexicographicallyPrecedes(raw),
                  let text = String(data: raw, encoding: .utf8), text != ".", text != ".." else {
                throw ModKitError("\(name) 索引第 \(i) 项名称或顺序无效")
            }
            result.append(text)
            previous = raw
        }
        return result
    }
}
