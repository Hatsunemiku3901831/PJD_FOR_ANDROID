#if canImport(Android)
import Android
#endif
import Foundation

extension JSON {
    package func url(_ key: String) throws -> URL { try URL(fileURLWithPath: self[key].text) }

    package var output: URL {
        get throws { try url("out") }
    }
}

package enum AndroidFailure: Error {
    case busy
    case space(String)

    package static func noSpace(_ error: Error) -> Bool {
        (error as? POSIXError)?.code == .ENOSPC || (error as? CocoaError)?.code == .fileWriteOutOfSpace
    }
}

// 回调只在执行操作的线程有效。读文件和解包也可在大文件的分块间检查取消。
package final class AndroidWork {
    private static let key = "dev.pjdfa.kit.call"
    private static var current: AndroidWork? { Thread.current.threadDictionary[key] as? AndroidWork }
    private let progress: DeviceProgress
    private let poll: () -> Bool
    #if DEBUG
    var beforeWrite: ((URL) throws -> Void)?
    #endif
    private var next: TimeInterval = 0
    package private(set) var stopped = false

    package init(progress: @escaping DeviceProgress = { _, _, _, _ in }, cancelled: @escaping () -> Bool = { false }) {
        self.progress = progress
        self.poll = cancelled
    }

    package func run<T>(_ body: () throws -> T) throws -> T {
        let thread = Thread.current.threadDictionary
        guard thread[Self.key] == nil else { throw AndroidFailure.busy }
        thread[Self.key] = self
        defer { thread.removeObject(forKey: Self.key) }
        return try body()
    }

    static var active: Bool { current != nil }

    static func fileError(_ path: String, _ code: Int32) -> Error {
        if active { return POSIXError(POSIXErrorCode(rawValue: code) ?? .EIO) }
        return ModKitError("\(path): \(String(cString: strerror(code)))")
    }

    static func write<Bytes: DataProtocol>(_ bytes: Bytes, to file: FileHandle,
                                           target: URL, remaining: Int) throws {
        do {
            #if DEBUG
            try current?.beforeWrite?(target)
            #endif
            try file.write(contentsOf: bytes)
        } catch where active && AndroidFailure.noSpace(error) {
            throw space(at: target.deletingLastPathComponent(), remaining: remaining)
        }
    }

    package static func space(at folder: URL, remaining: Int? = nil) -> AndroidFailure {
        var fs = statvfs()
        guard statvfs(folder.path, &fs) == 0 else {
            return .space("剩余空间不足，无法读取存储空间")
        }
        let free = UInt64(fs.f_bavail) * UInt64(fs.f_frsize)
        let needed = remaining.map { "本次写入需要 \($0) 字节" } ?? "至少需要再分配 \(fs.f_frsize) 字节"
        return .space("剩余空间不足，\(needed)，可用 \(free) 字节")
    }

    static func propagate(_ error: Error) throws {
        if case AndroidFailure.space = error { throw error }
        if (error as? ModKitError)?.message == "已取消" { throw error }
        if current?.stopped == true { throw ModKitError("已取消") }
        if active && AndroidFailure.noSpace(error) { throw error }
    }

    package static func report(_ stage: String, _ done: Int, _ total: Int, _ written: Int) {
        guard let call = current, !call.stopped else { return }
        let now = ProcessInfo.processInfo.systemUptime
        if now >= call.next {
            call.next = now + 0.1
            call.progress(stage, done, total, written)
        }
    }

    package static func cancelled() -> Bool {
        guard let call = current else { return false }
        if !call.stopped { call.stopped = call.poll() }
        return call.stopped
    }

    package static func check() throws {
        if cancelled() { throw ModKitError("已取消") }
    }

    package static func step(_ stage: String, _ done: Int, _ total: Int, _ written: Int) throws {
        report(stage, done, total, written)
        try check()
    }
}
