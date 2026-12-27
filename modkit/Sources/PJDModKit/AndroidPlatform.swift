import Foundation
#if canImport(Android)
import Android
#endif

// Android 的 mmap 返回值不可选，Linux 的返回值可选。两边的 MAP_FAILED 都是 (void *)-1。
func anonymousMapping(_ size: Int) throws -> UnsafeMutableRawPointer {
    let pages: UnsafeMutableRawPointer? = mmap(nil, size, PROT_READ | PROT_WRITE, MAP_ANON | MAP_PRIVATE, -1, 0)
    guard let pages, Int(bitPattern: pages) != -1 else { throw ModKitError(String(cString: strerror(errno))) }
    return pages
}

#if !canImport(CryptoKit)
import CDigest

final class SHA256 {
    private let state = pjdfa_hash_create()!

    deinit { pjdfa_hash_destroy(state) }

    static func hash(data: Data) -> [UInt8] {
        let hash = SHA256()
        hash.update(data: data)
        return hash.finalize()
    }

    func update(data: Data) {
        data.withUnsafeBytes { bytes in
            pjdfa_hash_update(state, bytes.bindMemory(to: UInt8.self).baseAddress, bytes.count)
        }
    }

    func finalize() -> [UInt8] {
        var result = [UInt8](repeating: 0, count: 32)
        pjdfa_hash_finish(state, &result)
        return result
    }
}
#endif

#if !canImport(ObjectiveC)
func autoreleasepool<T>(invoking body: () throws -> T) rethrows -> T {
    try body()
}
#endif

#if !canImport(AVFoundation)
package func verifyMedia(_ movie: URL, _ ogg: URL, _ ticks: @autoclosure () throws -> Int) throws -> JSON {
    throw ModKitError("本平台没有影片解码检查")
}

package func prepareMovie(_ cover: URL, ogg: URL, endTicks: Int, out: URL, repeatStill: Bool) throws -> JSON {
    throw ModKitError("本平台没有静态影片编码")
}
#endif
