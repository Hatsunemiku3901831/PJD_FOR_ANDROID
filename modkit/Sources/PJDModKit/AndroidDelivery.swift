import Foundation

extension DeviceLibrary {
    package func importSource(_ source: URL, available: Int, media: URL, imported: String,
                              supplied: JSON? = nil, progress: DeviceProgress = { _,_,_,_ in },
                              cancelled: () -> Bool = { false }) throws -> JSON {
        let name = source.lastPathComponent, work = try temporary()
        defer { try? FileManager.default.removeItem(at: work) }
        let directory: Bool, folder: URL, packages: [URL], origin: JSON
        var written = 0, skipped = [String]()
        let size: Int
        do {
            directory = try checkPlain(source.path)
            size = try directory ? bytesToKeep(source) : androidArchiveSize(source)
            try checkCapacity(size, available)
            if directory {
                folder = source
            } else {
                let packed = try deviceSize(source, directory: false)
                folder = work.appendingPathComponent("archive")
                try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: false)
                try androidExtractArchive(source, to: folder, omitted: { skipped.append($0) }) { bytes, count in
                    written = count
                    progress("解包", min(bytes ?? packed, packed), packed, count)
                    try require(!cancelled(), "已取消")
                }
            }
            packages = try androidFolders(folder, name: name, omitted: skipped)
            origin = try ["name": .string(name), "bytes": .int(directory ? size : deviceSize(source, directory: false)),
                          "sha256": directory ? .null : .string(digest(source.path))]
        } catch let error as ModKitError {
            try AndroidWork.propagate(error)
            return ["source": .string(name), "rejected": .string(error.message), "packs": .array([])]
        }
        var batch = try AndroidIntake(self)
        var required = size
        // 先收齐同身份的原始清单。配置读不出的那份也占住报告位置。
        var pending = [(title: String, folder: String, item: Result<AndroidSubmission, ModKitError>)]()
        for package in packages {
            try require(!cancelled(), "已取消")
            let title = androidPackageName(package, root: folder, name: name, archive: !directory)
            let relative = package.path == folder.path ? "." : String(package.path.dropFirst(folder.path.count + 1))
            let payload = work.appendingPathComponent(UUID().uuidString)
            do {
                let data = payload.appendingPathComponent("data")
                let prefix = relative == "." ? "" : relative + "/"
                let excluded = skipped.filter { $0.hasPrefix(prefix) }.map { String($0.dropFirst(prefix.count)) }
                let original = try AndroidOriginals(folder: package, into: data, skipChildren: packages,
                                                    skippedInArchive: excluded, move: !directory) { count in
                    progress("收包", count, size, written + (directory ? count : 0))
                    try require(!cancelled(), "已取消")
                }
                if directory { written += original.bytes }
                required += original.budget.extra
                let item = try batch.register(original, payload: payload, name: title, nested: androidNested(package, among: packages))
                pending.append((title, relative, .success(item)))
            } catch let error as ModKitError {
                try AndroidWork.propagate(error)
                pending.append((title, relative, .failure(error)))
            }
        }
        try checkCapacity(required, available)
        let repeats = try batch.replays()
        for (title, relative, value) in pending {
            try require(!cancelled(), "已取消")
            do {
                let item = try value.get()
                // 上次收下的那份之后，各份首次面对的就是库里现有内容，照普通导入重新判定。
                let replay = repeats[item.id].flatMap { item.number <= $0 ? $0 : nil }
                let choice = try batch.prepare(item, replay: replay)
                let input = try AndroidInput(choice.view, name: title, originals: choice.view.folder,
                                             official: catalog.facts().paths)
                if replay == nil { try choice.original.files.save(item.payload.appendingPathComponent("index.json").path) }
                try batch.accept(input, choice: choice, item: item, replay: replay, supplied: supplied,
                                 imported: imported, folder: relative, origin: origin) {
                    stage, done, total, bytes in
                    progress(stage, done, total, written + bytes)
                    try require(!cancelled(), "已取消")
                }
            } catch let error as ModKitError {
                try AndroidWork.propagate(error)
                batch.reports.append(["name": .string(title), "folder": .string(relative),
                                      "result": .string("rejected"), "reason": .string(error.message)])
            }
        }
        try require(!cancelled(), "已取消")
        try batch.publish()
        return ["source": .string(name), "rejected": .null, "packs": .array(batch.reports), "notes": .strings(batch.notes)]
    }
}

private func bytesToKeep(_ root: URL) throws -> Int {
    try inventory(root.path).filter { !androidOmit($0) }.reduce(0) {
        try $0 + deviceSize(root.appendingPathComponent($1), directory: false)
    }
}

func checkCapacity(_ size: Int, _ available: Int) throws {
    if available < size {
        let message = "剩余空间不足，需要 \(size) 字节，可用 \(available) 字节"
        if AndroidWork.active { throw AndroidFailure.space(message) }
        throw ModKitError(message)
    }
}
