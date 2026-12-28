import Foundation

// P03。逐文件取大值。解包前的估算已含每份原件，换封装后只需再预留增加量。
struct AndroidBudget {
    private(set) var bytes = 0, extra = 0

    mutating func include(_ file: JSON) throws {
        let kept = try file["bytes"].integer
        let original = try file.get("originalBytes")?.integer ?? kept
        let increase = max(0, kept - original)
        bytes += original + increase
        extra += increase
    }
}

// R08。库中的相对路径始终使用原名，影片是否已换封装由记录决定。
struct AndroidOriginals {
    let files: JSON
    let budget: AndroidBudget
    var bytes: Int { budget.bytes }
    let hash: String
    let omitted: [String]

    init(merged: AndroidUpdate, omitted: [String]) throws {
        files = try merged.index
        hash = try fingerprint(files)
        var total = AndroidBudget()
        for item in merged.originals { try total.include(item.row) }
        budget = total
        self.omitted = omitted
    }

    init(folder: URL, into staged: URL, skipChildren: [URL], skippedInArchive: [String] = [], move: Bool = false,
         step: (Int) throws -> Void = { _ in }) throws {
        let prefix = folder.path + "/"
        let children = skipChildren.filter { $0.path.hasPrefix(prefix) }.map { String($0.path.dropFirst(prefix.count)) + "/" }
        var entries = [(String, JSON)](), skipped = [String](), total = AndroidBudget()
        try FileManager.default.createDirectory(at: staged, withIntermediateDirectories: true)
        // 归档中已略过的成员也按同一份子包边界归属，不能算到外层。
        for name in try inventory(folder.path) + skippedInArchive {
            if children.contains(where: name.hasPrefix) { continue }
            if androidOmit(name) {
                skipped.append(name)
                continue
            }
            let source = folder.appendingPathComponent(name), target = staged.appendingPathComponent(name)
            try AndroidWork.check()
            let file = try autoreleasepool {
                try Self.stage(source, to: target, move: move) { try step(total.bytes + $0) }
            }
            entries.append((name, file))
            let before = total.extra
            try total.include(file)
            if total.extra > before { try step(total.bytes) }
        }
        files = .object(entries)
        budget = total
        hash = try fingerprint(files)
        omitted = skipped
    }

    private static func stage(_ source: URL, to target: URL, move: Bool,
                              step: (Int) throws -> Void) throws -> JSON {
        let fm = FileManager.default
        try fm.createDirectory(at: target.deletingLastPathComponent(), withIntermediateDirectories: true)
        var movie: JSON?, failure: String?
        if ["usm", "mp4", "webm"].contains(source.pathExtension.lowercased()) {
            do {
                movie = try deviceMovie(source, to: target)
            } catch let error as ModKitError {
                try AndroidWork.propagate(error)
                failure = error.message
            }
        }

        let copy = !move && movie == nil
        let size = try source.resourceValues(forKeys: [.fileSizeKey]).fileSize!
        let output = try copy ? openStagedFile(target, name: source.lastPathComponent, size: size) : nil
        let original = try hashFile(source.path) { data, count in
            if let output {
                try AndroidWork.write(data, to: output, target: target, remaining: size - count + data.count)
            }
            try step(count)
        }
        try output?.close()
        try AndroidWork.check()
        let raw: JSON = ["bytes": .int(original.bytes), "sha256": .string(original.sha256)]
        if move && movie == nil { try fm.moveItem(at: source, to: target) }
        guard movie != nil || failure != nil else { return raw }
        var fields: [(String, JSON)] = [
            ("originalBytes", .int(original.bytes)), ("originalSha256", .string(original.sha256)),
        ]
        if let movie {
            fields.append(("movie", movie))
            return try .object(record(target.path).pairs + fields)
        }
        fields.append(("movieError", .string(failure!)))
        return try .object(raw.pairs + fields)
    }
}
