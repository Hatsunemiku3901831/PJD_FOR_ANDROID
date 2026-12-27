import Foundation
import zlib
@testable import PJDModKit

// 只写自制小样本。默认逐文件存储，容量测试另用 ZIP 的 Deflate 方法。
struct AndroidArchiveFixture {
    private let files: [(String, Data)]

    init(_ folder: URL) throws {
        files = try inventory(folder.path).map { ($0, try Data(contentsOf: folder.appendingPathComponent($0))) }
    }

    var bytes: Int { files.reduce(0) { $0 + $1.1.count } }
    var zip: Data { Self.zip(files.map { (Data($0.utf8), $1) }, flags: 0x800) }

    func deflatedZip() throws -> Data {
        // farcGzip 写固定的 10 字节头和 8 字节尾，中间即 ZIP 方法 8 所需的裸流。
        let packed = try files.map { Data(try farcGzip($0.1).dropFirst(10).dropLast(8)) }
        return Self.zip(files.map { (Data($0.utf8), $1) }, flags: 0x800, packed: packed)
    }

    static func zip(_ files: [(Data, Data)], flags: Int, packed: [Data]? = nil) -> Data {
        var body = Data(), records = Data()
        let method = packed == nil ? 0 : 8
        for (i, entry) in files.enumerated() {
            let (name, data) = entry
            let content = packed?[i] ?? data
            var local = Data(count: 30), central = Data(count: 46)
            let fields = [checksum(data), content.count, data.count, name.count]
            local.put(0, [0x04034b50, 20 | flags << 16, method])
            local.put(14, fields)
            central.put(0, [0x02014b50, 0x00140314, flags | method << 16, 0] + fields)
            central.put(38, [0o100644 << 16, body.count])
            records.append(central + name)
            body.append(local + name + content)
        }
        let count = files.count
        let end = Data.words([0x06054b50, 0, count | count << 16, records.count, body.count]) + Data(count: 2)
        return body + records + end
    }

    var seven: Data {
        // 每个文件一条 Copy 流。样本长度和文件名表只需一到两个字节表示。
        func size(_ n: Int) -> Data {
            n < 128 ? Data([UInt8(n)]) : Data([0x80 | UInt8(n >> 8), UInt8(n & 255)])
        }
        let count = UInt8(files.count)
        var body = Data(), sizes = Data(), sums = Data(), names = Data([0])
        var header = Data([1, 4, 6, 0, count, 9])
        for (path, data) in files {
            body.append(data)
            sizes.append(size(data.count))
            sums.append(Data.words([Self.checksum(data)]))
            names.append((path + "\0").data(using: .utf16LittleEndian)!)
        }
        header.append(sizes + Data([0, 7, 11, count, 0]))
        for _ in files { header.append(Data([1, 1, 0])) }
        header.append(Data([12]) + sizes + Data([10, 1]) + sums)
        header.append(Data([0, 8, 0, 0, 5, count, 17]) + size(names.count) + names + Data([0, 0]))
        let start = Data.words([body.count, 0, header.count, 0, Self.checksum(header)])
        return Data([0x37, 0x7a, 0xbc, 0xaf, 0x27, 0x1c, 0, 4])
            + Data.words([Self.checksum(start)]) + start + body + header
    }

    var rar4: Data {
        func block(_ header: Data) -> Data {
            Data.words([Self.checksum(header)]).prefix(2) + header
        }
        var out = Data([82, 97, 114, 33, 26, 7, 0]) + block(Data([0x73, 0, 0, 13]) + Data(count: 7))
        for (path, data) in files {
            let name = Data(path.replacingOccurrences(of: "/", with: "\\").utf8)
            var header = Data([0x74, 0, 0x82, UInt8(32 + name.count), 0])
            header.append(Data.words([data.count, data.count]) + Data([2]))
            header.append(Data.words([Self.checksum(data), 0x210000]))
            header.append(Data([20, 0x30, UInt8(name.count), 0, 32, 0, 0, 0]) + name)
            out.append(block(header) + data)
        }
        return out + block(Data([0x7b, 0, 0, 7, 0]))
    }

    var rar5: Data {
        func size(_ n: Int) -> Data {
            n < 128 ? Data([UInt8(n)]) : Data([0x80 | UInt8(n & 127), UInt8(n >> 7)])
        }
        func block(_ header: Data) -> Data {
            let bytes = size(header.count) + header
            return Data.words([Self.checksum(bytes)]) + bytes
        }
        var out = Data([82, 97, 114, 33, 26, 7, 1, 0]) + block(Data([1, 0, 0]))
        for (path, data) in files {
            let name = Data(path.utf8), n = size(data.count)
            var header = Data([2, 2]) + n + Data([4]) + n + Data([32])
            header.append(Data.words([Self.checksum(data)]))
            header.append(Data([0, 0]) + size(name.count) + name)
            out.append(block(header) + data)
        }
        return out + block(Data([5, 0, 0]))
    }

    private static func checksum(_ data: Data) -> Int {
        data.withUnsafeBytes { Int(crc32(0, $0.bindMemory(to: UInt8.self).baseAddress, UInt32($0.count))) }
    }
}
