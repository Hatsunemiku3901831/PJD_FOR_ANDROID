import Foundation

// 当前批次共用号池。先收回上次仍有引用的组，之后按最小空位补发。
final class SceneNumberPool {
    private var used = [String: IndexSet]()

    init(_ taken: [JSON]) throws {
        for ranges in taken {
            for (kind, range) in try ranges.pairs {
                let pair = try range.items.map { try $0.integer }
                used[kind, default: []].insert(integersIn: pair[0]..<pair[1])
            }
        }
    }

    func keep(_ kind: String, _ range: Range<Int>) -> Bool {
        guard used[kind]?.intersects(integersIn: range) != true else { return false }
        used[kind, default: []].insert(integersIn: range)
        return true
    }

    func grant(_ kind: String, from start: Int, count: Int) throws -> Int {
        var next = start
        for range in used[kind, default: []].rangeView {
            if next + count <= range.lowerBound { break }
            next = max(next, range.upperBound)
        }
        if kind == "sets" {
            try require(next + count <= 65536, "模型组号 \(next + count - 1) 超过 65535")
        }
        if kind == "codes" { try require(next + count <= 36 * 36, "场景代号已经用完") }
        used[kind, default: []].insert(integersIn: next..<next + count)
        return next
    }
}

// G07。上次结果中的号和名称仅在相同内核、相同底时可沿用。转换件另核来源、引用和实物摘要。
final class SceneHistory {
    private static let format = "pjdfa-scene-reuse/1"
    private let version: String
    private let source: String
    private let folder: URL?
    private let previous: Previous?

    // 源名可达数万项。每次只读一份表并按名建索引，不能给每个号都顺序搜索整份清单。
    private struct Previous {
        let ids: [String: [String: JSON]]
        let names: SongFields, aliases: SongFields
        let pieces: [String: JSON], files: [String: JSON]

        init?(_ folder: URL, version: String) throws {
            let part = try JSON.read(checkedFile(folder.path, "part.json"))
            guard let reuse = part.get("reuse"), reuse.get("format")?.pythonString == SceneHistory.format,
                  reuse.get("version")?.pythonString == version, reuse.get("source") != nil else { return nil }
            ids = try Dictionary(uniqueKeysWithValues: reuse["ids"].pairs).mapValues {
                try Dictionary(uniqueKeysWithValues: $0.pairs)
            }
            names = try reuse["names"].fields
            aliases = try reuse["aliases"].fields
            pieces = try Dictionary(uniqueKeysWithValues: reuse["pieces"].pairs)
            files = try Dictionary(uniqueKeysWithValues: part["files"].pairs)
        }
    }
    private var assigned = [String: [String: Range<Int>]]()
    private var pieces = [String: JSON]()
    private var original = SongFields()
    private var retained = SongFields()

    init(_ request: SceneRequest, _ reuse: SceneReuse?) {
        source = request.source
        version = reuse?.version ?? ""
        folder = reuse?.previous?.appendingPathComponent(request.files.id)
        if let folder {
            previous = try? Previous(folder, version: version)
        } else {
            previous = nil
        }
    }

    func number(_ kind: String, source name: String, count: Int, start: Int,
                pool: SceneNumberPool, keeping: Bool) throws -> Int? {
        if let number = assigned[kind]?[name] { return number.lowerBound }
        let first: Int
        if keeping {
            let record = previous?.ids[kind]?[name]
            guard let pair = try? record?.items.map({ try $0.integer }), pair.count == 2, pair[1] == count,
                  pair[0] >= start, pair[0] <= Int.max - count, pool.keep(kind, pair[0]..<pair[0] + count) else {
                return nil
            }
            first = pair[0]
        } else {
            first = try pool.grant(kind, from: start, count: count)
        }
        assigned[kind, default: [:]][name] = first..<first + count
        return first
    }

    func extent(_ kind: String) -> JSON? {
        guard let ranges = assigned[kind]?.values, let first = ranges.map(\.lowerBound).min(),
              let end = ranges.map(\.upperBound).max() else { return nil }
        return .array([.int(first), .int(end)])
    }

    func keepNames(_ symbols: SongFields, names: inout SceneNames) {
        guard let previous else { return }
        for (name, target) in symbols where previous.names[name] == target {
            let value = previous.aliases[name] ?? target.uppercased()
            if names.keep(value) { retained[name] = value }
        }
    }

    func reserve(_ symbols: SongFields, names: inout SceneNames) throws -> SongFields {
        original = symbols
        return try names.reserve(symbols, retained: retained)
    }

    func record(_ aliases: SongFields) -> JSON? {
        guard !version.isEmpty && !assigned.isEmpty else { return nil }
        let ids = JSON.object(assigned.map { kind, values in
            (kind, .object(values.map { name, range in (name, .array([.int(range.lowerBound), .int(range.count)])) }))
        })
        return [
            "format": .string(Self.format), "version": .string(version), "source": .string(source),
            "ids": ids, "names": .fields(original), "aliases": .fields(aliases),
            "pieces": .object(pieces.map { ($0.key, $0.value) }),
        ]
    }

    var active: Bool { !version.isEmpty }
    var hasPrevious: Bool { previous != nil }

    private func descriptor(_ arguments: JSON, _ words: SongFields) throws -> JSON {
        let inputs = JSON.array([.string(version), .string(source), arguments, .fields(words)])
        return try ["key": .string(fingerprint(inputs)), "words": .fields(words)]
    }

    func remember(_ path: String, _ arguments: JSON, _ words: SongFields) throws {
        if active { pieces[path] = try descriptor(arguments, words) }
    }

    func reuse(_ path: String, _ arguments: JSON, rename: (String) -> String,
               output: inout SceneOutput) throws -> Bool {
        guard let folder, let entry = previous?.pieces[path],
              let record = previous?.files[path] else { return false }
        var mapping = try entry["words"].fields
        for name in mapping.keys { mapping[name] = rename(name) }
        let current = try descriptor(arguments, mapping)
        guard try current["key"].text == entry["key"].text else { return false }
        let source = try checkedFile(folder.path, "files/" + path)
        guard validResultFile(source, expected: try record["bytes"].integer) else { return false }
        if output.writing, try digest(source) != record["sha256"].text { return false }
        try output.copy(path, from: URL(fileURLWithPath: source), record: record)
        pieces[path] = current
        return true
    }
}
