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
    }
    #endif
}
