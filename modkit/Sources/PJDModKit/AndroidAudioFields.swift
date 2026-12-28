import Foundation

// 转制包内部使用规范别名，保留实际来源。另唱共用原件时，映射仍可用两个不同的别名。
struct SongAudio {
    var files = [String: URL]()
    var official = [String: String]()
    var providers = [URL: (id: String, root: URL)]()

    init(_ fields: inout SongFields, pv: String, files local: DevicePackFiles,
         selection: [JSON]?, sources: AndroidSources?, movie: JSON?) throws {
        let tracks = try selection ?? AudioLibrary().select(
            AudioLibrary.declaration(fields, files: local, notes: []), owner: local.id
        ).rows
        let alternates = fields.filter { $0.key.hasPrefix("another_song.") }
        fields = fields.filter { !$0.key.hasPrefix("another_song.") }
        if !alternates.isEmpty {
            fields["another_song.length"] = String(tracks.count)
            for (key, value) in alternates where key.hasPrefix("another_song.0.") && !key.hasSuffix(".song_file_name") {
                fields[key] = value
            }
            if fields["another_song.0.name", default: ""].isEmpty { fields["another_song.0.name"] = fields["song_name"] }
        }
        for (target, track) in tracks.enumerated() {
            let index = try track["index"].integer
            let stem = "another_song.\(target)."
            let suffix = target == 0 ? "" : target == 1 ? "_alt" : "_alt_\(target)"
            let alias = "rom/sound/song/\(pv)\(suffix).ogg"
            if target != 0 {
                let source = "another_song.\(index)."
                for (key, value) in alternates where key.hasPrefix(source) {
                    fields[stem + key.dropFirst(source.count)] = value
                }
                if fields[stem + "name", default: ""].isEmpty { fields[stem + "name"] = "另唱 \(index)" }
            }
            fields[(target == 0 ? "" : stem) + "song_file_name"] = alias
            let path = try track["path"].text
            guard let owner = try track.get("owner")?.text else {
                official[alias] = path
                continue
            }
            let origin = owner == local.id ? local : sources?[owner]?.input.files
            guard let file = origin?.files[path]?.url else { throw ModKitError("没有找到音轨 \(path)") }
            files[alias] = file
            if owner != local.id, let root = origin?.originals { providers[file] = (owner, root) }
        }
        if let movie {
            let alias = "rom/movie/\(pv).mp4", path = try movie["path"].text
            guard let owner = try movie.get("owner")?.text else {
                official[alias] = path
                return
            }
            guard let origin = sources?[owner]?.input.files, let file = origin.files[path]?.url else {
                throw ModKitError("没有找到影片 \(path)")
            }
            files[alias] = file
            if owner != local.id, let root = origin.originals { providers[file] = (owner, root) }
        }
    }
}

extension DMLSong {
    // S12。曲号、原谱引用和所有难度字段留在原包，其余声明只读生效的那一个翻唱。
    func presented(by cover: DMLSong) -> DMLSong {
        let difficulty = song.filter { $0.key.hasPrefix("difficulty.") }
        let fields = cover.song.filter { !$0.key.hasPrefix("difficulty.") }.merging(difficulty) { _, new in new }
        return DMLSong(pid: pid, pv: pv, song: fields, config: config, roots: roots,
                       sourceHash: cover.sourceHash, fragment: cover.fragment, keys: cover.keys)
    }
}
