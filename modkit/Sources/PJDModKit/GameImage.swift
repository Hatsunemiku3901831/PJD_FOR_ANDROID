#if canImport(CryptoKit)
import CryptoKit
#endif
import Foundation

struct GameMemory: GameBytes {
    let data: Data
    var size: Int { data.count }
    func read(_ at: Int, into out: UnsafeMutableRawBufferPointer) throws {
        data.copyBytes(to: out, from: at..<(at + out.count))
    }
}

func gameStream(_ pieces: [() throws -> GameBytes], _ sink: (UnsafeRawBufferPointer) throws -> Void) throws -> String {
    let room = UnsafeMutableRawBufferPointer.allocate(byteCount: 4 << 20, alignment: 16384)
    defer { room.deallocate() }
    var hash = SHA256(), used = 0
    func flush() throws {
        let ready = UnsafeRawBufferPointer(rebasing: room[..<used])
        hash.update(bufferPointer: ready)
        try sink(ready)
        used = 0
    }
    for piece in pieces {
        let source = try piece()
        var at = 0
        while at < source.size {
            let count = min(source.size - at, room.count - used)
            try source.read(at, into: room.slice(used..<(used + count)))
            (at, used) = (at + count, used + count)
            if used == room.count { try flush() }
        }
    }
    try flush()
    return hash.finalize().map { String(format: "%02x", $0) }.joined()
}

// The registered hashes require the same breadth-first layout as romfs_image.py.
struct GameImage {
    let size: Int
    private let files: [GameNode], head: Data, index: Data

    init(_ root: GameNode) {
        var nodes = [root], files = [GameNode](), index = Data(), names = Data(), at = 32, i = 0
        func put<T: FixedWidthInteger>(_ value: T, _ out: inout Data) {
            withUnsafeBytes(of: value.littleEndian) { out += $0 }
        }
        while i < nodes.count {
            let node = nodes[i], file = node.open != nil, name = i == 0 ? [] : node.name
            node.children.sort { $0.name.lexicographicallyPrecedes($1.name) }
            put(UInt64(file ? at : nodes.count), &index)
            put(UInt64(file ? node.size : node.children.count), &index)
            put(UInt32(names.count), &index)
            put(UInt16(name.count), &index)
            put(UInt16(file ? 1 : 0), &index)
            names += name
            if file { files.append(node); at += node.size }
            nodes += node.children
            i += 1
        }
        index += names
        var head = Data("DMROMFS1".utf8)
        for value in [at, index.count, nodes.count] { put(UInt64(value), &head) }
        (self.files, self.head, self.index, size) = (files, head, index, at + index.count)
    }

    func stream(_ sink: (UnsafeRawBufferPointer) throws -> Void) throws -> String {
        let head = GameMemory(data: head), index = GameMemory(data: index)
        return try gameStream([{ head }] + files.map { $0.open! } + [{ index }], sink)
    }
}
