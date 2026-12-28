import Foundation

typealias SceneResult = (part: JSON, rows: JSON, counts: [(SceneKind, Int)])

// G02。归属由本包实际带谱的原号决定，被其他包盖住的歌也在其中。
struct SceneRequest {
    let files: DevicePackFiles
    let originals: Set<Int>
    let songs: [SceneSong]
    let source: String
    let out: URL?

    init(_ pack: DevicePackFiles, songs: [SceneSong], out: URL?) {
        files = pack
        originals = Set(songs.map(\.original))
        self.songs = songs.filter(\.isScene)
        source = ""
        self.out = out
    }

    init(_ input: AndroidInput, doc: JSON, songs: [SceneSong], out: URL?) throws {
        files = input.files
        originals = try Set(doc["songs"].items.compactMap { row in
            guard row.get("charts") != nil else { return nil }
            return try row["original"].integer
        })
        self.songs = songs.filter(\.isScene)
        source = try doc["input"].text
        self.out = out
    }

    func owns(_ name: String) -> Bool {
        isOwnSceneName(name, originals: originals)
    }
}

func isOwnSceneName(_ name: String, originals: Set<Int>) -> Bool {
    guard !originals.isEmpty else { return false }
    return name.matches(of: #/[Pp][Vv]_?([0-9]+)/#).contains {
        Int($0.1).map(originals.contains) == true
    }
}

// 已有整库缓存仍由 AndroidPreview 管理。换序时只从上一份已应用的场景目录复用转换件。
struct SceneReuse {
    let previous: URL?
    let version: String

    init(_ preview: AndroidPreview) throws {
        let library = preview.library
        let kit = try library.kernelVersion.map(JSON.string) ?? library.base.doc["kit"]
        version = try fingerprint(["base": .string(library.catalog.manifest), "kit": kit])
        previous = try preview.prior?.get("cache").map { key in
            let path = try checkedFile(library.root.path, "cache/" + key.text + "/ready/scenes")
            return URL(fileURLWithPath: path, isDirectory: true)
        }
    }
}

// G04。保留名称的字节长度，先给短名分配代号，附带的网格、文件和机关沿用同一个前缀。
struct SceneNames {
    private var used: Set<String>

    init(_ facts: SceneFacts) {
        used = Set(facts.names.values.flatMap { $0 }.map { $0.uppercased() })
    }

    mutating func keep(_ name: String) -> Bool {
        used.insert(name).inserted
    }

    mutating func reserve(_ names: SongFields, retained: SongFields) throws -> SongFields {
        var aliases = retained.filter { names[$0.key]?.uppercased() != $0.value }
        let order = names.keys.sorted {
            let a = $0.utf8, b = $1.utf8
            return a.count == b.count ? a.lexicographicallyPrecedes(b) : a.count < b.count
        }
        for name in order where retained[name] == nil {
            let current = names[name]!.uppercased()
            var target = current
            if !aliases.isEmpty, let prefix = aliases.keys.filter({ name.hasPrefix($0 + "_") }).max(by: { $0.count < $1.count }) {
                target = aliases[prefix]! + current.dropFirst(prefix.count)
            }
            if used.contains(target) { target = try available(target) }
            used.insert(target)
            if target != current { aliases[name] = target }
        }
        return aliases
    }

    private func available(_ original: String) throws -> String {
        let bytes = Array(original.utf8)
        let numeric = original.hasPrefix("AET_GAM_EFF") || original.hasPrefix("SPR_GAM_EFF")
        for index in 0..<65536 {
            let suffix = String(index, radix: numeric ? 10 : 36, uppercase: true)
            guard suffix.utf8.count <= bytes.count else { break }
            let prefix = bytes.dropLast(suffix.utf8.count)
            guard let start = String(bytes: prefix, encoding: .utf8) else { continue }
            let target = start + suffix
            if !used.contains(target) { return target }
        }
        throw ModKitError("同名素材《\(original)》没有可用代号")
    }
}
