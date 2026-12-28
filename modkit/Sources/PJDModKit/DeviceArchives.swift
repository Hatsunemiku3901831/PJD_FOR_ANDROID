import Foundation
import zlib

private let incompleteArchive = ModKitError("归档不完整")
private typealias ArchiveEntry = (name: String, offset: Int, packed: Int, size: Int)

struct DeviceArchive {
    let kind: String, names: [String]
    private let members: [(packed: Data, size: Int)]

    init(_ blob: Data) throws {
        let (kind, entries) = try Self.directory(blob, size: blob.count)
        self.kind = kind
        names = entries.map(\.name)
        members = try entries.map { (try blob.part($0.offset, $0.packed), $0.size) }
    }

    static func memberNames(size: Int, read: (Int, Int) throws -> Data) throws -> [String] {
        var header = try read(0, min(size, 4096))
        guard let word = try? header.word(4) else { throw incompleteArchive }
        let end = Int(UInt32(word).byteSwapped) + 8
        guard end <= size else { throw incompleteArchive }
        if end > header.count { header.append(try read(header.count, end - header.count)) }
        return try directory(header, size: size).1.map(\.name)
    }

    private static func directory(_ blob: Data, size: Int) throws -> (String, [ArchiveEntry]) {
        guard let kind = ["FArC", "FArc", "FARC"].first(where: { blob.starts(with: $0.utf8) }) else {
            throw ModKitError("不是 farc 归档")
        }
        if kind == "FARC" {
            guard let flags = try? blob.word(8) else { throw incompleteArchive }
            try require(UInt32(flags).byteSwapped & 4 == 0, "归档是加密的")
        }
        let entries: [ArchiveEntry]
        do { entries = try archiveDirectory(blob, kind) }
        catch { throw incompleteArchive }
        for entry in entries {
            let limit = max(entry.size, entry.packed)
            try require(limit <= 256 << 20, "归档成员 \(entry.name) 有 \(limit >> 20) MB，超过 256 MB")
            guard entry.offset + entry.packed <= size else { throw incompleteArchive }
        }
        return (kind, entries)
    }

    func data(_ index: Int) throws -> Data {
        let member = members[index]
        if member.size == 0 { return member.packed }
        do { return try farcInflate(member.packed, member.size) }
        catch { throw incompleteArchive }
    }

    // 原样保留已经核对过的 gzip 成员，重编模型时无需重压贴图。
    func stored(_ index: Int) -> (packed: Data, size: Int) { members[index] }

    func member(_ name: String) throws -> Data {
        let key = name.lowercased().utf8
        guard let index = names.lastIndex(where: { $0.lowercased().utf8.elementsEqual(key) }) else {
            throw ModKitError("归档里没有 \(name)")
        }
        return try data(index)
    }
}

private func archiveDirectory(_ blob: Data, _ kind: String) throws -> [ArchiveEntry] {
    let start = kind == "FARC" ? 32 : 12
    let end = Int(UInt32(try blob.word(4)).byteSwapped) + 8
    let table = try blob.part(start, end - start)
    let columns = kind == "FArc" ? 2 : kind == "FArC" ? 3 : 4
    var entries = [ArchiveEntry](), offset = 0
    while offset < table.count {
        let name = try table.text(offset)
        offset += name.utf8.count + 1
        let fields = try table.words(offset, columns).map { Int(UInt32($0).byteSwapped) }
        let compressed = kind == "FArC" || (kind == "FARC" && fields[3] & 2 != 0)
        entries.append((name, fields[0], fields[1], compressed ? fields[2] : 0))
        offset += 4 * columns
    }
    return entries
}

func archiveHeader(_ names: [String], compressed: Bool) -> Int {
    names.reduce(12) { $0 + $1.utf8.count + (compressed ? 13 : 9) }
}

// 场景预览先算上界。沿用正文的成员已有实际长度，无需估算。
func archiveSize(_ members: [(String, [Data])], compressed: Bool, stored: [Int: Int], upperBound: Bool) throws -> Int {
    var size = archiveHeader(members.map(\.0), compressed: compressed)
    for (i, entry) in members.enumerated() {
        let parts = entry.1
        let length = parts.reduce(0) { $0 + $1.count }
        if compressed && stored[i] == nil {
            size += try upperBound ? archiveBound(length) : deflateParts(parts, to: nil)
        } else { size += length }
    }
    return size
}

func writeArchive(_ members: [(String, [Data])], to file: URL, compressed: Bool, stored: [Int: Int] = [:]) throws {
    let length = archiveHeader(members.map(\.0), compressed: compressed)
    try Data(count: length).writeFile(file)
    let out = try FileHandle(forWritingTo: file)
    try out.seek(toOffset: UInt64(length))
    var header = Data((compressed ? "FArC" : "FArc").utf8)
    func append(_ value: Int) {
        withUnsafeBytes(of: UInt32(value).bigEndian) { header.append(contentsOf: $0) }
    }
    append(length - 8)
    append(1)
    var offset = length
    for (i, entry) in members.enumerated() {
        let (name, parts) = entry
        let size = parts.reduce(0) { $0 + $1.count }
        let packed: Int
        if compressed && stored[i] == nil {
            packed = try deflateParts(parts, to: out)
        } else {
            for part in parts {
                try autoreleasepool { try out.write(contentsOf: part) }
            }
            packed = size
        }
        header.append(contentsOf: name.utf8)
        header.append(0)
        append(offset)
        append(packed)
        if compressed { append(stored[i] ?? size) }
        offset += packed
    }
    try out.seek(toOffset: 0)
    try autoreleasepool { try out.write(contentsOf: header) }
    try out.close()
}

private func startDeflater(_ stream: inout z_stream) throws {
    guard deflateInit2_(&stream, 6, Z_DEFLATED, 31, 8, Z_DEFAULT_STRATEGY, ZLIB_VERSION,
                        Int32(MemoryLayout<z_stream>.size)) == Z_OK else {
        throw ModKitError("gzip initialization failed")
    }
}

func archiveBound(_ length: Int) throws -> Int {
    var stream = z_stream()
    try startDeflater(&stream)
    defer { deflateEnd(&stream) }
    return Int(deflateBound(&stream, UInt(length)))
}

// Feed each part separately so a large atlas never needs a contiguous copy.
private func deflateParts(_ parts: [Data], to out: FileHandle?) throws -> Int {
    var stream = z_stream()
    try startDeflater(&stream)
    defer { deflateEnd(&stream) }
    var buffer = [UInt8](repeating: 0, count: 1 << 18)
    func run(_ flush: Int32) throws {
        repeat {
            let count = buffer.withUnsafeMutableBufferPointer { output in
                stream.next_out = output.baseAddress
                stream.avail_out = UInt32(output.count)
                deflate(&stream, flush)
                return output.count - Int(stream.avail_out)
            }
            if let out { try autoreleasepool { try out.write(contentsOf: buffer[..<count]) } }
        } while stream.avail_out == 0
    }
    for part in parts {
        try part.withUnsafeBytes { input in
            stream.next_in = UnsafeMutablePointer(mutating: input.bindMemory(to: UInt8.self).baseAddress)
            stream.avail_in = UInt32(input.count)
            try run(Z_NO_FLUSH)
        }
    }
    try run(Z_FINISH)
    return Int(stream.total_out)
}
