import Foundation

struct AndroidCodePage {
    private let values: [UInt16]

    init(_ base64: String) {
        let data = Data(base64Encoded: base64, options: .ignoreUnknownCharacters)!
        values = data.withUnsafeBytes { $0.bindMemory(to: UInt16.self).map(UInt16.init(littleEndian:)) }
    }

    func decode(_ bytes: Data) -> String? {
        var result = [UInt16]()
        var input = bytes.makeIterator()
        while let first = input.next() {
            var value = values[Int(first)]
            // 代理区不表示单个字符，表中借它保存双字节首码对应的行号。
            if (0xd800...0xdfff).contains(value) {
                guard let second = input.next() else { return nil }
                value = values[Int(value - 0xd800) * 256 + Int(second)]
            }
            guard value != .max else { return nil }
            result.append(value)
        }
        return String(decoding: result, as: UTF16.self)
    }
}
