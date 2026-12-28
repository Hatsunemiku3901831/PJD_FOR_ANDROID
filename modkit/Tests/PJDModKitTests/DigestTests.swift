import Foundation
import Testing
@testable import PJDModKit

struct DigestTests {
    @Test func nistSHA256() throws {
        for (data, expected) in [
            (Data(), "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"),
            (Data("abc".utf8), "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"),
            (Data("abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq".utf8),
             "248d6a61d20638b8e5c026930c3e6039a33ce45964ff2167f6ecedd419db06c1"),
            (Data(repeating: 97, count: 1_000_000), "cdc76e5c9914fb9281a1c7e284d73e67f1809a48a497200e046d39ccc7112cd0"),
        ] {
            #expect(sha256(data) == expected)
            let file = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
            defer { try? FileManager.default.removeItem(at: file) }
            try data.write(to: file)
            #expect(try digest(file.path) == expected)
        }
    }

    #if !canImport(CryptoKit)
    @Test func fragmentedSHA256() {
        // 包括短块、恰好补齐、跨块、未对齐输入和空写入。
        let data = Data((0..<1025).map { UInt8(truncatingIfNeeded: $0) })
        for width in [1, 55, 56, 63, 64, 65, 127, 128, 129, 511, 1025] {
            let hash = SHA256()
            for start in stride(from: 0, to: data.count, by: width) {
                hash.update(data: data[start..<min(start + width, data.count)])
                hash.update(data: Data())
            }
            let result = hash.finalize().map { String(format: "%02x", $0) }.joined()
            #expect(result == "b3981d93eeb64aa900f3e48cfcd48e9bbc89b77732c49ea201c93656c62b6a09")
        }

        // 起点与分块宽度分别变化。长度由固定种子 1546 抽取，摘要先用 Python hashlib 算好。
        let bytes = Data((0..<32_000).map { UInt8(truncatingIfNeeded: $0) })
        for (offset, length, width, expected) in [
            (1, 8878, 64, "657ff9c2a878fd54d0f239656e1e3587c66ac9e433dc231a70e9318fd45d0295"),
            (3, 28231, 79, "2744250f96cd6bb3a2a815fb1af6b9e9f73f5feb1b1b796b48b7d2f61ca8b2e3"),
            (7, 24443, 255, "57b19c9bbbad3eecedc050e6bf680120d91262fcfff4abb46af6c88d89074836"),
            (15, 31902, 4097, "f41c0aa4ced72a8928a54d5878dfa08e228ba29b8a3b4bd499cff309f164176a"),
        ] {
            let hash = SHA256()
            let end = offset + length
            for start in stride(from: offset, to: end, by: width) {
                hash.update(data: bytes[start..<min(start + width, end)])
            }
            let result = hash.finalize().map { String(format: "%02x", $0) }.joined()
            #expect(result == expected)
        }
    }
    #endif
}
