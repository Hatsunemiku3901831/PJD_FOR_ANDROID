import Foundation

// 各转换器只负责自己的合表。库里已有的实物交给同一个路径表，跨层重名由写表器报错。
extension DeviceLibrary {
    func assemble(_ packs: [JSON], sources: AndroidSources, preview: AndroidPreview, out: URL, notes: inout [String: [String]]) throws -> JSON {
        let names = sources.packs.map { $0.input.id }
        let key = try androidBaseKey(images: base.doc["images"].text, kit: base.doc["kit"].text)
        var result = try AndroidResult(root: preview.library.root, out: out, base: key, packs: names, cache: root)
        let songs = try DeviceSelection(enabledSongs(packs))
        let scenes = try sceneSelection(packs, songs: songs.choices, limits: preview.library.sceneLimits)
        let work = out.deletingLastPathComponent()
        let music = work.appendingPathComponent("songs")
        var original = [String: AndroidPack](), owners = [String]()
        for pack in sources.packs {
            for song in try pack.doc["songs"].items where try song["status"].text == "ok" {
                original[try song["id"].text] = pack
            }
            if try pack.doc["songs"].items.contains(where: { try $0["status"].text == "ok" }) {
                owners.append(pack.input.files.title)
            }
        }
        try AndroidWork.step("应用", 0, 4, 0)
        let order = try packs.map { try FontSource($0, root: root) }
        if !songs.choices.isEmpty || order.contains(where: { !$0.names.isEmpty }) {
            let owner = owners.joined(separator: "、")
            let composed = try catalog.compose(root, out: music, choices: songs.choices, bindings: songs.bindings,
                                    labels: songs.labels, originals: original, order: order) { path, file in
                try result.add(path, from: file, owner: owner)
            }
            if !composed.missing.isEmpty, let i = order.firstIndex(where: { !$0.slots.isEmpty || !$0.names.isEmpty }) {
                let chars = String(String.UnicodeScalarView(composed.missing.sorted()))
                let id = try packs[i]["id"].text
                notes[id, default: []].append("还有 \(composed.missing.count) 个字只能显示为方框：\(chars)")
            }
        }
        try applyCore(sources, preview: preview, scenes: scenes, music: music, result: &result, notes: &notes)
        if exists(music) {
            try result.generated(music, owner: owners.isEmpty ? "素材库" : owners.joined(separator: "、"))
        }
        try AndroidWork.step("应用", 1, 4, 0)
        if !scenes.songs.isEmpty {
            let folder = work.appendingPathComponent("scenes")
            let database = music.appendingPathComponent("romfs/" + databasePath)
            let facts = try JSON.read(base.files.appendingPathComponent("scenes.json").path)
            _ = try sceneLayer(scenes, ready: root.appendingPathComponent("ready"), songs: sceneSongs(packs),
                               database: database, bones: facts["bones"].strings, out: folder,
                               base: catalog.manifest) { id, path, file, record in
                let pack = sources[id]!
                try result.add(path, from: pack.stored(record, or: file), owner: pack.input.files.title)
            }
            let ids = Set(scenes.keys.map(\.pack) + scenes.songs.map(\.pack))
            let owner = names.filter(ids.contains).map { sources[$0]!.input.files.title }.joined(separator: "、")
            try result.generated(folder, owner: owner)
        }
        try AndroidWork.step("应用", 2, 4, 0)
        try overlay("costumes", packs: packs, sources: sources, result: &result, work: work, selection: preview.selection)
        try AndroidWork.step("应用", 3, 4, 0)
        try overlay("resources", packs: packs, sources: sources, result: &result, work: work, selection: preview.selection)
        try result.finish()
        try AndroidWork.step("应用", 4, 4, deviceSize(out, directory: true))
        return try backgrounds(packs, scenes)
    }

    private func overlay(_ kind: String, packs: [JSON], sources: AndroidSources, result: inout AndroidResult,
                         work: URL, selection: AndroidSelection) throws {
        var costumes = [JSON](), names = [String]()
        for pack in packs where pack.get("parts")?.get(kind) != nil {
            let id = try pack["id"].text, owner = try displayName(pack)
            let folder = root.appendingPathComponent("ready/\(kind)/" + id)
            let part = try JSON.read(folder.appendingPathComponent("part.json").path)
            if kind == "costumes" { costumes.append(part); names.append(owner) }
            for (path, record) in try part["files"].pairs {
                // 仅普通替换按预览取首件。衣装生成件重名须交写表器报出双方，不能吞掉其中一份。
                if kind == "resources", let chosen = selection.resources[Data(path.utf8)], chosen != id { continue }
                let file = try sources[id]!.stored(record, or: folder.appendingPathComponent("files/" + path))
                try result.add(String(overlayROM.dropFirst(5)) + path, from: file, owner: owner)
            }
        }
        if !costumes.isEmpty {
            let folder = work.appendingPathComponent("costumes")
            _ = try costumeTables(costumes, out: folder)
            try result.generated(folder, owner: names.joined(separator: "、"))
        }
    }
}

private extension AndroidResult {
    mutating func generated(_ folder: URL, owner: String) throws {
        for path in try inventory(folder.path) {
            let file = folder.appendingPathComponent(path)
            if path.hasPrefix("romfs/") {
                try add(String(path.dropFirst(5)), from: file, owner: owner)
            } else if path.hasPrefix("tables/") {
                try table(file.lastPathComponent, from: file)
            }
        }
    }
}
