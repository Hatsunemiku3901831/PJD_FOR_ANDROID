import Foundation

let maxSourcePV = try! featureMods["SongIDPatch"]["maxSourcePV"].integer
let edenPacks = try! baseTables["EDEN"].items

// P04。外部包只从 config.toml 取得身份，pack.json 只供内部成品读取。
private func inspectFolder(_ folder: URL, name: String, nested: Bool) throws -> [JSON] {
    let (raw, included) = try sources(folder)
    if nested {
        let roots = try AndroidRoots.content(included)
        if try existingFile(roots, "mod_pv_db.txt").isEmpty { return [] }
    }
    let config = try raw.get("name")?.truth == true ? raw : raw.merging(["name": .string(name)])
    let prefix = packagePrefix(folder, config: config)
    return try discoverSongs(folder, metadata: (config, prefix), included: included).map {
        ["pid": .string($0.pid), "pack": .string(prefix), "pv": .int($0.pv), "song": .fields($0.song)]
    }
}

package func discoverPackages(_ entries: [(String,URL)]) throws -> [JSON] {
    var pending = [JSON](), previous = [String:String]()
    for (title, root) in entries {
        let packages = try androidFolders(root, name: title)
        let suffix = (title as NSString).pathExtension.lowercased()
        let archive = title != root.lastPathComponent && ["zip", "7z", "rar"].contains(suffix)
        for folder in packages {
            let label = title + folder.path.dropFirst(root.path.count)
            let songs: [JSON]
            do {
                let name = androidPackageName(folder, root: root, name: title, archive: archive)
                let nested = androidNested(folder, among: packages)
                songs = try inspectFolder(folder, name: name, nested: nested)
                if nested && songs.isEmpty { continue }
                try require(!songs.isEmpty, "歌曲包没有可导入的歌曲")
            } catch {
                let reason = (error as? ModKitError)?.message ?? error.localizedDescription
                throw ModKitError("\(label) 无法读取歌曲包，\(reason)")
            }
            for song in songs {
                let pv = try song["pv"], id = try song["pid"].text
                guard case .int(let n) = pv, n > 0 && n <= maxSourcePV else {
                    throw ModKitError("\(label) 封面编号无效 PV\(pv.pythonString)")
                }
                if let first = previous[id] { throw ModKitError("同一歌曲重复放入 \(first) 与 \(label)，PV\(n)") }
                previous[id] = label
                pending.append(try song.merging(["label": .string(String(label)), "folder": .string(folder.path)]))
            }
        }
    }
    return pending
}

package func convertReady(_ folder: URL, pid: String, root: URL, slot: Int, lock: String) throws -> JSON {
    let target = root.appendingPathComponent("ready/songs/" + pid)
    try FileManager.default.createDirectory(at: target, withIntermediateDirectories: true)
    let files = FileManager.default.enumerator(atPath: folder.path)!
    for case let path as String in files {
        let name = (path as NSString).lastPathComponent
        let source = folder.appendingPathComponent(path)
        let directory = try source.resourceValues(forKeys: [.isDirectoryKey]).isDirectory == true
        if name == ".DS_Store" || name.hasPrefix("._") {
            if directory { files.skipDescendants() }
            continue
        }
        let dest = target.appendingPathComponent(path)
        if directory {
            try FileManager.default.createDirectory(at: dest, withIntermediateDirectories: false)
        } else {
            try FileManager.default.copyItem(at: source, to: dest)
        }
    }
    return ["id": .string(pid), "slot": .int(slot), "lock": .string(lock)]
}

package func songPlan(_ pending: [(String,JSON)], previous: [JSON], preset: String, occupied: Set<Int>, artSpace: Int)
    throws -> (plan: JSON, notices: [String]) {
    let fromJP = preset == "jp"
    let space = fromJP ? artSpace : wideCapacity - edenSets
    var bindings = [(String,JSON)](), songs = [String:JSON]()
    var candidates = [AndroidNumber]()
    for (id, item) in pending {
        let label = try item["label"].text, pv = try item["pv"].integer
        let fields = try item["song"].pairs.map { ($0.0, try $0.1.text) }
        let refs = try costumeBindings(fields, source: "\(label) PV\(pv)")
        if refs.truth { bindings.append((id, refs)) }
        songs[id] = ["id": .string(id), "original": .int(pv), "source": .string(label)]
        candidates.append(try AndroidNumber(song: id, pack: item.get("pack")?.text, original: pv))
    }
    let previews = fromJP && !bindings.isEmpty ? previewGroups.count : 0
    var book = try AndroidLedger(songs: previous)
    let result = try book.numberSongs(candidates, installed: Set(candidates.map(\.pack)),
                                      occupied: occupied, artSpace: space - previews)
    let rows = try result.assigned.sorted { $0.value < $1.value }.map {
        try songs[$0.key]!.merging(["slot": .int($0.value)])
    }
    let capacity = result.remaining + rows.count
    let bits = wideSprites(rows.count + previews, fromJP: fromJP) ? 13 : 12
    let notices = candidates.compactMap { song -> String? in
        guard let reason = result.notices[song.id] ?? result.invalid[song.id] else { return nil }
        return "\(song.id)：\(reason)"
    }
    var plan: JSON = [
        "format": .string("pjdios-mods-plan/3"), "preset": .string(preset),
        "parent": .string(fromJP ? baseHash : edenManifest), "capacity": .int(capacity), "spriteSetBits": .int(bits),
        "songs": .array(rows), "moduleBindings": .object(bindings.filter { result.assigned[$0.0] != nil }),
        "deferred": .strings(result.deferred), "shortage": .int(result.shortage), "functionMods": featureMods,
    ]
    if songs.isEmpty && fromJP {
        plan = try plan.merging(["customSongs": .int(0), "previousSongs": .array(previous)])
    }
    return (plan, notices)
}
