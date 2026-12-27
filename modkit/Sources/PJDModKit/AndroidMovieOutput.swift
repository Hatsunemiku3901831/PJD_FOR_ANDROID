#if canImport(Android)
import Android
#endif
import Foundation

// 暂存文件与成品同目录。最后一次取消检查通过才改名，失败时不碰上次的结果。
func writeMovie(_ parts: [Data], to out: URL, replacing: Bool) throws {
    try AndroidWork.check()
    let folder = out.deletingLastPathComponent(), fm = FileManager.default
    if replacing { try fm.createDirectory(at: folder, withIntermediateDirectories: true) }
    let staged = folder.appendingPathComponent(".movie-" + UUID().uuidString)
    var remaining = parts.reduce(0) { $0 + $1.count }
    let fd = open(staged.path, O_WRONLY | O_CREAT | O_EXCL, 0o666)
    guard fd >= 0 else {
        let code = errno
        if code == ENOSPC && AndroidWork.active { throw AndroidWork.space(at: folder, remaining: remaining) }
        throw AndroidWork.fileError(out.path, code)
    }
    defer { try? fm.removeItem(at: staged) }
    let file = FileHandle(fileDescriptor: fd, closeOnDealloc: true)
    let chunk = 1 << 20
    for part in parts {
        for at in stride(from: part.startIndex, to: part.endIndex, by: chunk) {
            try AndroidWork.check()
            let bytes = part[at..<min(at + chunk, part.endIndex)]
            try autoreleasepool { try AndroidWork.write(bytes, to: file, target: out, remaining: remaining) }
            remaining -= bytes.count
        }
    }
    try file.close()
    try AndroidWork.check()
    // USM 换封装原本会重写目标，原样复制 MP4 则只允许创建新文件。
    if replacing {
        if rename(staged.path, out.path) != 0 { throw AndroidWork.fileError(out.path, errno) }
    } else {
        try fm.moveItem(at: staged, to: out)
    }
}
