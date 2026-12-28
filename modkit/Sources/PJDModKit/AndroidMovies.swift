import Foundation

extension AndroidUpdate {
    // 当前有效根中的第一件胜出。更新包引用的旧文件仍取索引记录的实物。
    var movieFiles: [String: File] {
        var movies = [String: File]()
        for hit in active where hit.file.row.get("originalSha256") != nil && movies[hit.key] == nil {
            movies[hit.key] = hit.file
        }
        return movies
    }
}

// S15。翻唱、同号、发号都确定后选片。列表、3D 预览和应用读同一份结果。
func selectMovies(_ packs: [JSON], library: DeviceLibrary) throws -> [JSON] {
    let storage = AndroidStorage(library)
    var files = [String: [String: AndroidUpdate.File]](), order = [String]()
    for pack in packs where try pack["enabled"].boolean && pack.get("movies") != nil {
        let id = try pack["id"].text
        order.append(id)
        files[id] = try storage.load(pack["input"].text).movieFiles
    }
    var providers = Set<String>()
    let selection = try packs.map { pack -> JSON in
        guard try pack["enabled"].boolean && pack.get("reason") == nil else { return pack }
        let songs = try pack["songs"].items.map { song -> JSON in
            guard try song["status"].text == "ok", let paths = song.get("moviePaths") else { return song }
            let owner = try song.get("rewrite")?.text ?? pack["id"].text
            let stock = try song.get("movieStock")?.fields ?? [:]
            var notes = [String]()
            let hit = try MediaSource.find(paths.strings, preferring: owner, order: order, official: stock) { id, path in
                guard let file = files[id]?[path] else { return false }
                guard let why = try library.movieLimits.refusal(file) else { return true }
                let note = "影片放不了：" + why
                if !notes.contains(note) { notes.append(note) }
                return false
            }
            let background = try song["pv"]
            guard let hit else {
                let fallback = try background.merging(["base": .string("cover"), "movie": .strings(notes)])
                return try song.merging(["pv": fallback])
            }
            var movie: JSON = ["path": .string(hit.path)]
            if let provider = hit.owner {
                providers.insert(provider)
                movie = try movie.merging(["owner": .string(provider), "info": files[provider]![hit.path]!.row["movie"]])
            }
            let pv = try background.merging(["base": .string("movie"), "movie": .strings([])])
            return try song.merging(["pv": pv, "selectedMovie": movie])
        }
        return try pack.merging(["songs": .array(songs)])
    }
    // 只有实际提供了影片的纯媒体包才参与本次应用，供合表和开库恢复核对原件。
    return try selection.map { pack in
        guard pack.get("reason") != nil, try providers.contains(pack["id"].text) else { return pack }
        return try JSON.object(pack.pairs.filter { $0.0 != "reason" })
    }
}
