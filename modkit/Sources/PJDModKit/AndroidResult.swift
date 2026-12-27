import Foundation

// U11。写入本次事务的暂存区，所有相对路径均按发布后的 applied/<序号>/ 计算。
struct AndroidResult {
    static let tables = ["tables/roster.tsv", "tables/names.tsv", "tables/font.tsv"]
    private let cache: URL?
    private let root: URL, out: URL, base: String, packs: [String]
    // 运行层按 UTF-8 字节区分路径，不能用 Swift 字符串的等价归一化合并两个名字。
    private var rows = [Data: (owner: String, line: String)]()
    private var directories = [Data: String]()
    private var sizes = [Data: (String, Int)]()

    init(root: URL, out: URL, base: String, packs: [String], cache: URL? = nil) throws {
        self.cache = cache
        self.root = root.standardizedFileURL
        self.out = out
        self.base = base
        self.packs = packs
        try require(Set(packs).count == packs.count, "应用的包身份重复")
        try FileManager.default.createDirectory(at: out.appendingPathComponent("tables"),
                                                withIntermediateDirectories: true)
    }

    mutating func add(_ path: String, from file: URL, owner: String) throws {
        try AndroidWork.check()
        try require(!packs.isEmpty, "空方案不能写入 \(path)")
        try require(path.hasPrefix("/") && path.utf8.count <= 768, "游戏路径无效 \(path)")
        try Self.checkPath(String(path.dropFirst()))
        let key = Data(path.utf8)
        try claim(key, path: path, owner: owner)
        let bytes = try size(file, owner: owner)
        let target: String
        if let saved = try stored(file) {
            target = saved
        } else {
            target = "out" + path
            try copy(file, to: target)
        }
        sizes[Data(target.utf8)] = (target, bytes)
        rows[key] = (owner, "\(path)\t\(target)\t\(bytes)\n")
    }

    mutating func table(_ name: String, from file: URL) throws {
        try AndroidWork.check()
        let target = "tables/" + name, key = Data(target.utf8)
        try require(Self.tables.contains(target) && sizes[key] == nil, "未知或重复的表 \(name)")
        let bytes = try size(file, owner: name)
        try require(!packs.isEmpty || bytes == 0, "空方案的 \(name) 应为空")
        try copy(file, to: target)
        sizes[key] = (target, bytes)
    }

    mutating func finish() throws {
        try AndroidWork.check()
        for name in Self.tables where sizes[Data(name.utf8)] == nil {
            try Data().writeFile(out.appendingPathComponent(name))
            sizes[Data(name.utf8)] = (name, 0)
        }
        if !packs.isEmpty {
            var map = Data()
            for key in rows.keys.sorted(by: { $0.lexicographicallyPrecedes($1) }) {
                map.append(contentsOf: rows[key]!.line.utf8)
            }
            try map.writeFile(out.appendingPathComponent("files.map"))
            sizes[Data("files.map".utf8)] = ("files.map", map.count)
        }
        let doc: JSON = [
            "format": .string("pjdfa-result/1"), "base": .string(base), "packs": .strings(packs),
            "map": packs.isEmpty ? .null : .string("files.map"), "tables": .strings(Self.tables),
            "files": .object(sizes.values.map { ($0.0, JSON.int($0.1)) }),
        ]
        try AndroidWork.check()
        try doc.save(out.appendingPathComponent("result.json").path)
    }

    private static func checkPath(_ path: String) throws {
        try require(!path.contains("\\") && path.rangeOfCharacter(from: .controlCharacters) == nil,
                    "路径含反斜线或控制字符 \(path)")
        _ = try safeRelative(path)
    }

    // 不允许同一条路径既是文件又是目录，无论生成步骤按什么顺序调用。
    private mutating func claim(_ key: Data, path: String, owner: String) throws {
        let parents = key.indices.filter { $0 > 0 && key[$0] == 47 }.map { key.prefix($0) }
        if let other = rows[key]?.owner ?? directories[key] ?? parents.compactMap({ rows[$0]?.owner }).first {
            throw ModKitError("《\(other)》和《\(owner)》写入的路径冲突 \(path)")
        }
        for parent in parents { directories[parent] = owner }
    }

    private func stored(_ file: URL) throws -> String? {
        let path = file.standardizedFileURL.path, prefix = root.path + "/"
        guard path.utf8.starts(with: prefix.utf8) else { return nil }
        let actual = String(path.dropFirst(prefix.count))
        let relative: String
        if let cache, path.utf8.starts(with: (cache.path + "/").utf8) {
            relative = "cache/" + cache.lastPathComponent + String(path.dropFirst(cache.path.count))
        } else {
            guard actual.hasPrefix("files/") || actual.hasPrefix("cache/") else { return nil }
            relative = actual
        }
        try require(prefix.utf8.count + relative.utf8.count <= 1023, "库文件路径太长 \(relative)")
        try Self.checkPath(relative)
        _ = try checkedFile(root.path, actual)
        return "../../" + relative
    }

    private func size(_ file: URL, owner: String) throws -> Int {
        guard let info = try? file.resourceValues(forKeys: [.isRegularFileKey, .fileSizeKey]),
              info.isRegularFile == true, let count = info.fileSize else {
            throw ModKitError("《\(owner)》的文件不完整 \(file.lastPathComponent)，请重新导入")
        }
        return count
    }

    private func copy(_ file: URL, to relative: String) throws {
        let target = out.appendingPathComponent(relative)
        try FileManager.default.createDirectory(at: target.deletingLastPathComponent(), withIntermediateDirectories: true)
        try FileManager.default.copyItem(at: file, to: target)
    }
}

extension AndroidResult {
    // 表是游戏实际打开的路径。清单和表缺任意一边、长度不同，都不能据此清理。
    static func checkMap(_ folder: URL, files: [Data: Int]) throws {
        let path = try checkedFile(folder.path, "files.map")
        let bytes = try Data(contentsOf: URL(fileURLWithPath: path))
        try require(bytes.isEmpty || bytes.last == 10, "files.map 缺行尾")
        var games = Set<Data>(), used = Set(tables.map { Data($0.utf8) })
        used.insert(Data("files.map".utf8))
        var previous = Data()
        let rows = bytes.isEmpty ? [] : bytes.dropLast().split(separator: 10, omittingEmptySubsequences: false)
        for (i, row) in rows.enumerated() {
            let line = "files.map 第 \(i + 1) 行"
            let fields = row.split(separator: 9, omittingEmptySubsequences: false)
            guard fields.count == 3, let game = String(data: fields[0], encoding: .utf8),
                  game.hasPrefix("/"), game.utf8.count <= 768, previous.lexicographicallyPrecedes(fields[0]),
                  let target = String(data: fields[1], encoding: .utf8),
                  target.hasPrefix("out/") || target.hasPrefix("../../files/") || target.hasPrefix("../../cache/"),
                  let size = files[fields[1]], size >= 0, String(size).utf8.elementsEqual(fields[2]) else {
                throw ModKitError(line)
            }
            try checkPath(String(game.dropFirst()))
            try checkPath(target.hasPrefix("../../") ? String(target.dropFirst(6)) : target)
            for slash in fields[0].indices where fields[0][slash] == 47 {
                try require(!games.contains(fields[0].prefix(upTo: slash)), line)
            }
            games.insert(fields[0])
            previous = fields[0]
            used.insert(fields[1])
        }
        try require(used == Set(files.keys), "files.map 与清单不符")
    }
}
