import CArchive
#if canImport(Android)
import Android
#endif
import Foundation

package func discoverInbox(_ mods: URL, scratch: URL) throws -> [JSON] {
    try require(checkPlain(mods.path), "歌曲输入目录无效：\(mods.path)")
    let names = try FileManager.default.contentsOfDirectory(atPath: mods.path)
    var entries = [(String,URL)]()
    for name in names.sorted(by: { $0.utf8.lexicographicallyPrecedes($1.utf8) }) {
        if [".DS_Store", ".gitkeep", "__MACOSX"].contains(name) || name.hasPrefix("._") { continue }
        let entry = mods.appendingPathComponent(name), suffix = entry.pathExtension.lowercased()
        let directory = try checkPlain(entry.path)
        if suffix == "dll" { throw try ModKitError(dllMessage([name], name)) }
        if directory {
            entries.append((name, entry))
        } else {
            try require(["zip", "7z", "rar"].contains(suffix), "\(name) 需要先解压成完整歌曲包目录")
            let label = androidPackageName(entry, root: entry, name: name, archive: true)
            let folder = scratch.appendingPathComponent("archives/" + label)
            try FileManager.default.createDirectory(at: folder.deletingLastPathComponent(), withIntermediateDirectories: true)
            try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: false)
            try extractArchive(entry, to: folder)
            entries.append((name, folder))
        }
    }
    return try discoverPackages(entries)
}

package func extractArchive(_ file: URL, to root: URL, movies: Bool = false,
                    member: (Int?, Int) throws -> Void = { _, _ in }) throws {
    _ = try readArchive(file, to: root, skip: {
        $0.hasPrefix("__MACOSX/") || (!movies && $0.lowercased().hasSuffix(".usm"))
    }, member: member)
}

func androidArchiveSize(_ file: URL) throws -> Int {
    try readArchive(file, to: nil, skip: androidOmit) { _, _ in try AndroidWork.check() }
}

func androidExtractArchive(_ file: URL, to root: URL, omitted: (String) -> Void = { _ in },
                           member: (Int?, Int) throws -> Void = { _, _ in }) throws {
    _ = try readArchive(file, to: root, skip: { path in
        guard androidOmit(path) else { return false }
        omitted(path)
        return true
    }, member: member)
}

// P03。预检与解包共用格式、路径和过滤规则。只有成员没声明大小时才要逐块读取计数。
private func readArchive(_ file: URL, to root: URL?, skip: (String) -> Bool,
                         member: (Int?, Int) throws -> Void) throws -> Int {
    let input = try FileHandle(forReadingFrom: file)
    defer { try? input.close() }
    let data = try input.read(upToCount: 65536) ?? Data()
    let reader = archive_read_new()!
    defer { archive_read_free(reader) }
    var paths: [String]?
    if data.starts(with: [80,75]) {
        try require(!data.starts(with: [80,75,7,8]), "不支持 ZIP 分卷包，请导入解压后的文件夹")
        paths = try zipNames(input)
        archive_read_support_format_zip_seekable(reader)
        archive_read_set_format_option(reader, "zip", "mac-ext", nil)
    } else if data.starts(with: [0x37,0x7a,0xbc,0xaf,0x27,0x1c]) {
        archive_read_support_format_7zip(reader)
    } else if data.starts(with: [82,97,114,33,26,7,0]) {
        try require(data.count > 10, "RAR4 主头不完整")
        try require(data[10] & 1 == 0, "不支持 RAR4 分卷包，请导入解压后的文件夹")
        try require(data[10] & 0x80 == 0, "不支持 RAR4 加密包")
        archive_read_support_format_rar(reader)
    } else if data.starts(with: [82,97,114,33,26,7,1,0]) {
        try checkRAR5Header(data)
        archive_read_support_format_rar5(reader)
    } else {
        throw ModKitError("无法识别压缩包 \(file.lastPathComponent)")
    }
    func readError() -> ModKitError {
        let detail = archive_error_string(reader).map { String(cString: $0) } ?? "读取失败"
        return ModKitError(archive: file, detail: detail)
    }
    try input.seek(toOffset: 0)
    guard archive_read_open_fd(reader, input.fileDescriptor, 65536) == ARCHIVE_OK else { throw readError() }
    var index = 0, written = 0, entry: OpaquePointer?
    var block = [UInt8](repeating: 0, count: 65536)
    while true {
        let status = archive_read_next_header(reader, &entry)
        try member(status == ARCHIVE_EOF ? nil : Int(archive_filter_bytes(reader, -1)), written)
        if status == ARCHIVE_EOF { break }
        guard let entry else { throw readError() }
        try require(archive_entry_is_encrypted(entry) == 0, "不支持加密包 \(file.lastPathComponent)")
        guard status == ARCHIVE_OK else { throw readError() }
        let name: String
        if let paths {
            try require(index < paths.count, "ZIP 中央目录与成员不符")
            name = paths[index]
        } else {
            guard let raw = archive_entry_pathname_utf8(entry) else { throw readError() }
            name = String(cString: raw)
        }
        index += 1
        let mode = archive_entry_filetype(entry)
        try require(mode != S_IFLNK && archive_entry_hardlink(entry) == nil, "不支持链接 \(name)")
        try require(mode == S_IFREG || mode == S_IFDIR, "不支持设备或特殊文件 \(name)")
        let directory = mode == S_IFDIR
        let relative = try safeRelative(directory && (name.hasSuffix("/") || name.hasSuffix("\\")) ? String(name.dropLast()) : name)
        if directory || skip(relative) { continue }
        let size = Int(archive_entry_size(entry)), start = written
        if root == nil, archive_entry_size_is_set(entry) != 0 {
            try require(size >= 0 && size <= Int.max - written, "\(relative)：解包大小超出范围")
            written += size
            continue
        }
        let target = root?.appendingPathComponent(relative)
        let out = try target.map { try openStagedFile($0, name: relative, size: size) }
        while true {
            let length = archive_read_data(reader, &block, block.count)
            guard length >= 0 else { throw readError() }
            if length == 0 { break }
            if let out, let target {
                try AndroidWork.write(block[..<length], to: out, target: target,
                                      remaining: max(length, size - (written - start)))
            }
            let before = written
            written += length
            if written >> 20 != before >> 20 {
                try member(Int(archive_filter_bytes(reader, -1)), written)
            }
        }
        try out?.close()
    }
    if let paths { try require(index == paths.count, "ZIP 中央目录与成员不符") }
    return written
}

func openStagedFile(_ target: URL, name: String, size: Int) throws -> FileHandle {
    try FileManager.default.createDirectory(at: target.deletingLastPathComponent(), withIntermediateDirectories: true)
    let fd = open(target.path, O_WRONLY | O_CREAT | O_EXCL, 0o666)
    guard fd >= 0 else {
        let code = errno
        if code == ENOSPC && AndroidWork.active {
            throw AndroidWork.space(at: target.deletingLastPathComponent(), remaining: size)
        }
        throw AndroidWork.fileError(name, code)
    }
    return FileHandle(fileDescriptor: fd, closeOnDealloc: true)
}

// RAR may report a clean end after the first volume. Read the main header's
// volume flag before extraction. Only the low bits of each vint are needed.
private func checkRAR5Header(_ bytes: Data) throws {
    var offset = 12
    func field() throws -> UInt8 {
        let start = offset
        repeat {
            try require(offset < bytes.count, "RAR5 主头不完整")
            offset += 1
        } while bytes[offset-1] & 0x80 != 0
        return bytes[start] & 0x7f
    }
    _ = try field()
    let type = try field()
    try require(type != 4, "不支持 RAR5 加密包")
    let flags = try field()
    if flags & 1 != 0 { _ = try field() }
    try require(field() & 1 == 0, "不支持 RAR5 分卷包，请导入解压后的文件夹")
}
