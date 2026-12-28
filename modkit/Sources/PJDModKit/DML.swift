import Foundation

private let plugins = try! tables["features"].items
private let enabledFeatures = try! tables["active"].strings
let enabledMods = Set(try! tables["mods"].strings)

package func dependency(_ value: JSON, enabled: Set<String>) throws {
    guard case .string(let name) = value else { throw ModKitError("无效的 DML 依赖 \(value.pythonString)") }
    for plugin in plugins {
        let key = try plugin["id"].text
        for (provided, version) in try plugin["provides"].fields {
            if name == provided || name == "\(provided) \(version)" {
                try require(enabled.contains(provided), "DML 依赖 \(name) 由未启用的插件 \(key) 提供")
                return
            }
        }
    }
    throw ModKitError("未知 DML 依赖 \(name)，现有插件 \(enabledFeatures.joined(separator: ", "))")
}

package func dllMessage(_ names: [String], _ package: String) throws -> String {
    func token(_ text: String) -> String {
        String(decoding: text.lowercased().utf8.filter { (97...122).contains($0) || (48...57).contains($0) }, as: UTF8.self)
    }
    let candidates = Set((names + [package]).map { token(($0 as NSString).lastPathComponent.deletingSuffix) })
    let start = "\(package) 含 PC 插件 \(JSON.strings(names).pythonString)，"
    for plugin in plugins {
        let aliases = try plugin["replaces"].strings
        if aliases.contains(where: { candidates.contains(token($0)) }) {
            let status = try plugin["enabled"].boolean ? "已启用" : "未启用"
            return try start + "由内置 \(plugin["id"].text) 替代（\(status)），请移出 MODS"
        }
    }
    return start + "没有已登记的原生替代，请移出 MODS"
}

private extension String {
    var deletingSuffix: String {
        guard let dot = lastIndex(of: "."), dot != startIndex, index(after: dot) != endIndex else { return self }
        return String(self[..<dot])
    }
}

func identityLowercase(_ identity: String) -> String {
    // Locale-aware case conversion stops at NUL on macOS. The name/author separator is significant.
    identity.utf8.split(separator: 0, omittingEmptySubsequences: false)
        .map { String(decoding: $0, as: UTF8.self).lowercased(with: Locale(identifier: "en_US_POSIX")) }
        .joined(separator: "\0")
}

func identityPrefix(_ identity: String) -> String {
    let lowercase = identityLowercase(identity)
    var stem = [UInt8](), separator = false
    for c in lowercase.utf8 {
        if (97...122).contains(c) || (48...57).contains(c) {
            if separator && !stem.isEmpty { stem.append(45) }
            stem.append(c)
            separator = false
        } else { separator = true }
    }
    let name = stem.isEmpty ? "pack" : String(decoding: stem.prefix(32), as: UTF8.self)
    return "mods-\(name)-\(sha256(Data(identity.utf8)).prefix(8))"
}

func dllNames(_ folder: URL, _ config: JSON) throws -> [String] {
    let dll = config.get("dll") ?? .array([])
    var names: [String]
    if case .string(let name) = dll { names = [name] } else { names = try dll.strings }
    if let files = FileManager.default.enumerator(at: folder, includingPropertiesForKeys: nil) {
        for case let url as URL in files where url.lastPathComponent.lowercased().hasSuffix(".dll") {
            names.append(url.lastPathComponent)
        }
    }
    return names
}

package func sources(_ folder: URL, config parsed: JSON? = nil, device: Bool = false) throws -> (JSON, [URL]) {
    try checkPlain(folder.path)
    let config = try parsed ?? toml(Data(contentsOf: resolve([folder], "config.toml")))
    if !device {
        let names = try dllNames(folder, config)
        if !names.isEmpty {
            throw try ModKitError(dllMessage(names, config.get("name")?.pythonString ?? folder.lastPathComponent))
        }
        for key in ["dependencies", "depends", "dependency"] {
            guard let dependencies = config.get(key) else { continue }
            guard case .array(let values) = dependencies else {
                throw ModKitError("\(folder.path): invalid \(key)=\(dependencies.pythonString)")
            }
            for name in values { try dependency(name, enabled: enabledMods) }
        }
    }
    let roots = try AndroidRoots(folder, config: config).includes
    return (config, roots)
}

func existingFile(_ roots: [URL], _ name: String, directory expected: Bool? = false) throws -> [URL] {
    let parts = try safeRelative(name).components(separatedBy: "/")
    return try roots.compactMap { root in
        var path = root.path, directory: ObjCBool = true
        for part in parts {
            guard directory.boolValue else { return nil }
            let names = try FileManager.default.contentsOfDirectory(atPath: path)
            let match = names.first { $0.utf8.elementsEqual(part.utf8) }
                ?? names.filter { $0.caseInsensitiveCompare(part) == .orderedSame }
                    .min { $0.utf8.lexicographicallyPrecedes($1.utf8) }
            guard let match else { return nil }
            path = try checkedFile(path, match)
            guard FileManager.default.fileExists(atPath: path, isDirectory: &directory) else { return nil }
        }
        if let expected, expected != directory.boolValue { return nil }
        return URL(fileURLWithPath: path, isDirectory: directory.boolValue)
    }
}

func resolve(_ roots: [URL], _ name: String) throws -> URL {
    let found = try existingFile(roots, name)
    guard let first = found.first else { throw ModKitError("missing dependency: \(name)") }
    return first
}

package struct DMLSong {
    package let pid: String, pv: Int
    package let song: SongFields
    let config: JSON, roots: [URL], sourceHash: String, fragment: Data, keys: [String]
    var audio: SongAudio?
    var inspection: JSON?
    var indexed: DevicePackFiles?
}

func packagePrefix(_ folder: URL, config: JSON) -> String {
    func setting(_ key: String, _ fallback: String) -> String {
        guard let value = config.get(key), value.truth else { return fallback }
        return value.pythonString
    }
    let name = setting("name", folder.lastPathComponent.precomposedStringWithCanonicalMapping)
    let identity = setting("id", name + "\0" + setting("author", ""))
    return identityPrefix(identity)
}

// E01 只按配置中的作者和原曲号认出固定歌。包身份仍由 packagePrefix 决定。
func androidSongID(pack: String, author: JSON?, original: Int) -> String {
    if case .string("Eden Project Team") = author, let row = AndroidNumbers.eden[original] {
        return row.id
    }
    return "\(pack)-\(original)"
}

package func discoverSongs(_ folder: URL, metadata: (JSON,String)? = nil, device: Bool = false,
                           included known: [URL]? = nil, invalidID: ((String) -> Void)? = nil) throws -> [DMLSong] {
    let config: JSON, included: [URL]
    if let metadata, let known {
        (config, included) = (metadata.0, known)
    } else {
        (config, included) = try sources(folder, config: metadata?.0, device: device)
    }
    let prefix = metadata?.1 ?? packagePrefix(folder, config: config)
    return try songRegistrations(config, prefix: prefix, included: included,
                                 index: DevicePackFiles(folder, config: config, roots: included), invalidID: invalidID)
}

// R06。先按根序收齐同号登记。仅有冲突时才需在列歌阶段读谱，普通文件沿用 R05 的整包索引。
func songRegistrations(_ config: JSON, prefix: String, included: [URL],
                       index: @autoclosure () throws -> DevicePackFiles, selected: [Int: Int] = [:],
                       report: @escaping (String) -> Void = { _ in },
                       invalidID: ((String) -> Void)?) throws -> [DMLSong] {
    let lookup = try index()
    let roots = try lookup.originals == nil ? AndroidRoots.content(included).map { $0.deletingLastPathComponent() } : []
    let files = lookup.registrations["mod_pv_db.txt"] ?? []
    try require(!files.isEmpty, "missing rom/mod_pv_db.txt")
    var order = [Int](), groups = [Int: [DMLSong]]()
    for file in files {
        try checkPlain(file.path)
        let data = try Data(contentsOf: file)
        let parsed = try parsePV(data, file.lastPathComponent, invalidID: invalidID, report: report)
        let hash = sha256(data)
        let rows = Dictionary(grouping: parsed.rows, by: \.number)
        for pv in parsed.songs.keys.sorted() {
            let pvRows = rows[pv]!, pvName = try pvName(pv)
            var fragment = Data()
            for row in pvRows {
                fragment.append(contentsOf: "\(pvName).\(row.key)=\(row.value)".utf8)
                fragment.append(row.eol)
            }
            let id = androidSongID(pack: prefix, author: config.get("author"), original: pv)
            if groups[pv] == nil { order.append(pv) }
            groups[pv, default: []].append(DMLSong(pid: id, pv: pv, song: parsed.songs[pv]!, config: config,
                                                  roots: roots, sourceHash: hash, fragment: fragment, keys: uniqueKeys(pvRows),
                                                  indexed: lookup.originals == nil ? nil : lookup))
        }
    }
    return try order.map { pv in
        let candidates = groups[pv]!
        if let registration = selected[pv] {
            try require(candidates.indices.contains(registration), "原号 \(pv) 的歌表登记已经变化")
            return candidates[registration]
        }
        guard candidates.count > 1 else { return candidates[0] }
        return try AndroidInput.firstValid(candidates, files: lookup, report: report)
    }
}

func uniqueKeys(_ rows: [PVRow]) -> [String] {
    var seen = Set<String>()
    return rows.compactMap { seen.insert($0.key).inserted ? $0.key : nil }
}
