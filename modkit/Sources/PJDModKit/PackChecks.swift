import Foundation

let packRules = try! tables["fixed"]
let reviewed = try! tables["review"]
let capabilities = try! packRules["CAPABILITIES"].strings
let longLyric = try! packRules["LONG_LYRIC"].text
let jpTarget = try! packRules["TARGET"]
let packTarget = try! packRules["PACK_TARGET"]
let policy = try! reviewed["POLICY"].fields
let byPack = try! reviewed["BY_PACK"].fields
let controlsByHash = try! reviewed["CONTROLS"].fields
let geometryRevisions = Set(try! reviewed["REVISIONS"].strings)
private let xRevisions = Set(try! reviewed["X_REVISIONS"].strings)
private let xReview = Set(try! reviewed["X_REVIEW"].strings)
private let mismatch = try! packRules["MISMATCH"].text
let allowedFiles = Dictionary(uniqueKeysWithValues: try! packRules["ALLOWED"].pairs.map { role, spec in
    (role, try (suffix: spec.items[0].text, limit: spec.items[1].integer))
})

// E01。DML 与旧预制包可以共用成绩 id，预制包的改造证明和专用谱面要求不随 id 继承。
package struct PackReview {
    static let maker = "pjdios.song_import/1"
    static let dml = PackReview(imported: true, method: nil, capability: nil)
    let imported: Bool
    let method: String?, capability: String?

    static func forSong(_ id: String, declaration: JSON? = nil) -> PackReview {
        if id.hasPrefix("mods-") { return .dml }
        if case .string(maker) = declaration?.get("maker") { return .dml }
        return PackReview(imported: false, method: byPack[id], capability: policy[id])
    }
}

package func safeFile(_ value: JSON) throws -> String {
    guard case .string(let path) = value,
          let match = path.wholeMatch(of: #/([a-z]+)\/[a-z0-9_][a-z0-9_-]*\.[a-z0-9]+/#) else {
        throw ModKitError("unsafe path \(value.pythonRepr)")
    }
    let role = String(match.1)
    guard let allowed = allowedFiles[role], path.hasSuffix(allowed.suffix) else {
        throw ModKitError("unsupported content: \(path)")
    }
    return role
}

func needsLongLyrics(_ fields: SongFields) -> Bool {
    fields.contains { $0.key.hasPrefix("lyric.") && $0.value.utf8.count > 75 }
}

package func analyzeCharts(_ entries: Properties, files: [String: URL], name: String, longLyrics: Bool = false,
                           geometry: Bool = false, controls: Bool = false, relaxed: Bool = false,
                           review: PackReview? = nil) throws -> JSON {
    let pack = review ?? .forSong(String(name.prefix { $0 != "/" }))
    let xCover = try pack.method == reviewed["X_COVER"].text
    var lyrics = Set<Int>()
    for (key, text) in entries where key.hasPrefix("lyric.") {
        guard let match = key.wholeMatch(of: #/lyric\.([0-9]{3})/#) else {
            throw ModKitError("\(name): non-canonical lyric \(key)")
        }
        let id = Int(match.1)!
        try require(id < 150 && text.utf8.count <= (longLyrics ? 255 : 75),
                    "\(name): JP lyric \(id) exceeds the original index or byte limit")
        lyrics.insert(id)
    }
    let song = Dictionary(uniqueKeysWithValues: entries)
    var charts = [(String, JSON)]()
    for (key, ref) in entries where key.hasSuffix(".script_file_name") && !disabledScript(song, key) {
        let stem = String(key.dropLast("script_file_name".count))
        guard let format = song[stem+"script_format"], let declared = Int(format.dropFirst(2), radix: 16),
              let path = files[ref] else { throw ModKitError("\(name): missing chart or format \(ref)") }
        let data = try Data(contentsOf: path)
        let source = "\(name)/\(ref)"
        let info = song[stillKey] != nil ? try inspectStill(data, declared, source: source)
            : pack.imported ? try inspectImport(data, declared, source: source)
            : try inspectDSC(data, declared, source: source, movieOnly: true)
        let revision = sha256(data)
        if xCover { try require(xRevisions.contains(revision), "\(name): X chart not in the reviewed output set") }
        if controls { try require(controlsByHash[revision] != nil, "\(name): unreviewed control revision") }
        if geometry { try require(geometryRevisions.contains(revision), "\(name): unknown geometry revision") }
        let accepted = info.review.allSatisfy { notice in
            notice.hasSuffix(": " + mismatch) || info.approved.contains(notice) ||
                (geometry && notice.hasSuffix(": " + geometryNotice)) ||
                (controls && notice.hasSuffix(": " + controlsByHash[revision]!)) ||
                (xCover && xReview.contains(notice.components(separatedBy: ": ").last!)) ||
                (relaxed && relaxedNotices.contains(notice.components(separatedBy: ": ").last!))
        }
        try require(accepted, "\(name) \(ref): \(JSON.strings(info.review).pythonString)")
        try require(lyrics.isSuperset(of: info.lyrics), "unresolved lyrics: \(ref)")
        guard let edition = Int(song[stem+"edition"] ?? "") else { throw ModKitError("missing edition: \(ref)") }
        let entry: JSON = [
            "header": .int(info.header), "declared_format": .int(declared), "targets": .int(info.targets),
            "music_ticks": .int(info.music), "movie_ticks": .array(info.movies.map(JSON.int)), "end_ticks": .int(info.end),
            "difficulty": .string(key.components(separatedBy: ".")[1]), "edition": .int(edition),
            "revision": .string(revision), "review": .bool(!info.review.isEmpty),
        ]
        charts.append((ref,entry))
    }
    try require(!charts.isEmpty, "\(name): no active chart")
    return .object(charts)
}

func chartEnd(_ charts: JSON) throws -> Int {
    try charts.pairs.map { try $0.1["end_ticks"].integer }.max()!
}

package func audioInfo(_ song: SongFields, files: [String: URL], official: [String: String] = [:]) throws -> JSON {
    try .object(alternateFiles(song).map { name in
        if let path = official[name] { return (name, ["official": .string(path)]) }
        guard let path = files[name] else { throw ModKitError("missing audio: \(name)") }
        let data = try Data(contentsOf: path)
        return (name, try ["sha256": .string(sha256(data)), "duration": .string(audioDuration(data).description)])
    })
}
