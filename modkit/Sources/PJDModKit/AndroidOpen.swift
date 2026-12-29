import Foundation

// 只由工作进程的开库操作进入。列表和短编辑不清理其他任务的暂存。
extension DeviceLibrary {
    // 换底只重合已发布版本。包索引可能已经更新或删除，选择快照仍引用旧原件。
    package func reapply(mounted: [String]) throws -> String {
        let current = try AndroidCurrent(self, changingBase: true)
        let rows = try current.packs.map { try selectedPackage($0, enabled: true) }
        return try apply(mounted: mounted, preview: AndroidPreview(self, restoring: rows))
    }

    package static func open(mods: URL, base: URL, mounted: [String], busy: Bool, kit: String?,
                             limits: SceneLimits = SceneLimits(), movieLimits: MovieLimits = MovieLimits()) throws -> JSON {
        if busy || !mounted.isEmpty { return ["state": .string("busy"), "result": .null] }
        do {
            _ = try AndroidDisk.library(mods)
            try AndroidDisk.finish(mods)
            var library = try DeviceLibrary(mods: mods, base: base)
            library.kernelVersion = kit
            library.sceneLimits = limits
            library.movieLimits = movieLimits
            return try library.openIdle()
        } catch let error as ModKitError {
            try AndroidWork.propagate(error)
            return ["state": .string("base"), "result": .null, "messages": .strings([error.message])]
        }
    }

    private func openIdle() throws -> JSON {
        _ = try ledger()
        if exists(root.appendingPathComponent("boot-error.txt")) {
            return ["state": .string("base"), "result": .null, "messages": .strings([AndroidDisk.result])]
        }
        try cleanStagedBases(base.files.deletingLastPathComponent().deletingLastPathComponent())
        let state = try plans()
        var references = AndroidReferences(root: root, ids: Set(state.order))
        var current: AndroidCurrent?
        do {
            if exists(root.appendingPathComponent("current")) { current = try AndroidCurrent(self) }
            let healthy = try references.inspect(self, state: state, applied: current?.packs ?? [])
            if let count = current?.packs.count, healthy.count < count {
                // 重选、转换与登记按同一次正常应用发布。仅排除上次生效的坏包，不读取新方案的选择。
                let preview = try AndroidPreview(self, restoring: healthy)
                _ = try apply(mounted: [], preview: preview)
                if preview.plan.numbers.shortage > 0 {
                    references.messages.append("曲号用完了，\(preview.plan.numbers.shortage) 首歌待用")
                }
                current = try AndroidCurrent(self)
            }
            if let current { try references.keepResult(current) }
        } catch {
            try AndroidWork.propagate(error)
            references.messages.append("\(AndroidDisk.result)（\(importReason(error))）")
            return ["state": .string("base"), "result": .null, "messages": .strings(references.messages)]
        }
        // 无法读全库中引用时不猜哪些文件还能删。失效包的剩余原件仍可供玩家重新导入。
        if references.unavailable.isEmpty { try references.clean() }
        return ["state": .string("ready"), "result": current.map { .string($0.result) } ?? .null,
                "messages": .strings(references.messages), "unavailable": .strings(references.unavailable.sorted())]
    }

    // 清单已经给出身份。单个记录读不出时仍保留它在各方案的位置和开关，完整重导可直接替换。
    func installedRecord(_ id: String) throws -> JSON {
        let path = "Packs/\(id)/pack.json"
        do {
            let doc = try JSON.readRecord(root.appendingPathComponent(path).path)
            try checkPackRecord(doc, id: id, file: path)
            return doc
        } catch {
            try AndroidWork.propagate(error)
            let name = try AndroidDisk.titles(root)[id] ?? id
            return ["id": .string(id), "name": .string(name), "songs": .array([]),
                    "reason": .string("\(path) 读不出来，请重新导入")]
        }
    }
}

// 先核实游戏会读的路径表、三张表和转换件。原件由下面的包检查区分版本。
private struct AndroidCurrent {
    let result: String, key: String, packs: [JSON]
    let originals: [Data: Int]

    init(_ library: DeviceLibrary, changingBase: Bool = false) throws {
        let root = library.root
        let current = try JSON.read(root.appendingPathComponent("current").path)
        let result = try current["result"].text
        let key = try current["cache"].text
        self.result = result
        self.key = key
        try require(result.wholeMatch(of: #/applied/[0-9]+/result\.json/#) != nil &&
                    key.wholeMatch(of: #/[0-9a-f]{64}/#) != nil, "current")
        let file = root.appendingPathComponent(result)
        let folder = file.deletingLastPathComponent()
        let doc = try JSON.read(file.path)
        let base = try androidBaseKey(images: library.base.doc["images"].text, kit: library.base.doc["kit"].text)
        let prior = try doc["base"].text
        try require(doc["format"].text == "pjdfa-result/1" &&
                    (prior == base || (changingBase && prior.wholeMatch(of: #/[0-9a-f]{64}/#) != nil)), result)
        let ids = try doc["packs"].strings
        try require(Set(ids).count == ids.count && doc["tables"].strings == AndroidResult.tables, result)
        let files = try Dictionary(uniqueKeysWithValues: doc["files"].pairs.map { (Data($0.0.utf8), try $0.1.integer) })
        if ids.isEmpty {
            try require(doc["map"].matches(.null) && files == Dictionary(uniqueKeysWithValues:
                AndroidResult.tables.map { (Data($0.utf8), 0) }), result)
        } else {
            try require(doc["map"].text == "files.map", result)
            try AndroidResult.checkMap(folder, files: files)
        }
        var raw = [Data: Int]()
        for (bytes, size) in files {
            let name = String(decoding: bytes, as: UTF8.self)
            let path: String
            if name.hasPrefix("../../files/") {
                raw[Data(name.utf8.dropFirst(6))] = size
                continue
            } else if name.hasPrefix("../../") {
                try require(name.hasPrefix("../../cache/\(key)/"), name)
                path = try checkedFile(root.path, String(name.dropFirst(6)))
            } else {
                path = try checkedFile(folder.path, name)
            }
            try require(validResultFile(path, expected: size), name)
        }
        originals = raw
        packs = try AndroidCache(root.appendingPathComponent("cache/" + key), ids: ids).packs
    }
}

private struct AndroidReferences {
    let root: URL
    let ids: Set<String>
    var kept = Set<Data>()
    var cache = Set<String>()
    var unavailable = Set<String>()
    var messages = [String]()

    mutating func inspect(_ library: DeviceLibrary, state: AndroidPlans, applied: [JSON]) throws -> [JSON] {
        let selected = try Dictionary(uniqueKeysWithValues: applied.map { (try $0["id"].text, try $0["input"].text) })
        var inspected = Set<String>(), removed = Set<String>()
        for id in state.order {
            let doc = try library.installedRecord(id)
            let input = try doc.get("input")?.text
            let old = selected[id]
            if input == nil || input == old { inspected.insert(id) }
            do {
                if input == nil { throw ModKitError(try doc["reason"].text) }
                try keep(AndroidPack(doc, library: library))
            } catch {
                try AndroidWork.propagate(error)
                unavailable.insert(id)
                if inspected.contains(id) { removed.insert(id) }
                let version = old != nil && !inspected.contains(id) ? "未应用的新版" : ""
                messages.append(try "《\(displayName(doc))》的\(version)文件不完整，请重新导入（\(importReason(error))）")
            }
        }
        // 已删除或已更新时，旧版仍由现用选择引用。旧版损坏不要求重新导入已删包。
        for doc in applied {
            let id = try doc["id"].text
            if inspected.contains(id) { continue }
            do {
                try keep(AndroidPack(doc, library: library))
            } catch {
                try AndroidWork.propagate(error)
                removed.insert(id)
                let reason = importReason(error).replacingOccurrences(of: "，请重新导入", with: "")
                messages.append(try "《\(displayName(doc))》已应用的旧版文件不完整（\(reason)）")
            }
        }
        return try applied.filter { try !removed.contains($0["id"].text) }
    }

    mutating func keepResult(_ current: AndroidCurrent) throws {
        for (name, size) in current.originals {
            let path = String(decoding: name, as: UTF8.self)
            let checked = try checkedFile(root.path, path)
            try require(kept.contains(name) && validResultFile(checked, expected: size), path)
        }
        cache.insert(current.key)
    }

    private mutating func keep(_ pack: AndroidPack) throws {
        let prefix = String(pack.data.path.dropFirst(root.path.count + 1))
        let key = try pack.doc["input"].text
        kept.insert(Data("files/\(key)/index.json".utf8))
        // files 按实物位置列出普通原件、成品和更新后沿用的旧件。
        for (path, _) in try pack.files.pairs { kept.insert(Data((prefix + "/" + path).utf8)) }
    }

    func clean() throws {
        let fm = FileManager.default
        try DeviceLibrary.removeUnusedLayers(mods: root, mounted: [])
        for (dir, keep) in [("tmp", Set<String>()), ("cache", cache), ("Packs", ids)] {
            let folder = root.appendingPathComponent(dir)
            guard exists(folder) else { continue }
            for name in try fm.contentsOfDirectory(atPath: folder.path) where !keep.contains(name) {
                try fm.removeItem(at: folder.appendingPathComponent(name))
            }
        }
        if exists(root.appendingPathComponent("files")) { _ = try prune("files") }
    }

    // 以文件为单位计引用。旧输入目录可能只有一个仍被新包沿用的影片。
    private func prune(_ name: String) throws -> Bool {
        let fm = FileManager.default
        let file = root.appendingPathComponent(name)
        if kept.contains(Data(name.utf8)) { return true }
        if try checkPlain(file.path) {
            var used = false
            for child in try fm.contentsOfDirectory(atPath: file.path) {
                if try prune(name + "/" + child) { used = true }
            }
            if used { return true }
        }
        try fm.removeItem(at: file)
        return false
    }
}

func validResultFile(_ path: String, expected: Int) -> Bool {
    let actual = try? URL(fileURLWithPath: path).resourceValues(forKeys: [.fileSizeKey, .isRegularFileKey])
    return actual?.isRegularFile == true && actual?.fileSize == expected
}
