import Foundation

// 只由工作进程的开库操作进入。列表和短编辑不清理其他任务的暂存。
extension DeviceLibrary {
    package static func open(mods: URL, base: URL, mounted: [String], busy: Bool, kit: String?) throws -> JSON {
        if busy || !mounted.isEmpty { return ["state": .string("busy"), "result": .null] }
        do {
            _ = try AndroidDisk.library(mods)
            try AndroidDisk.finish(mods)
            var library = try DeviceLibrary(mods: mods, base: base)
            library.kernelVersion = kit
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
        var references = AndroidReferences(root: root)
        var unavailable = Set<String>(), messages = [String]()
        for id in state.order {
            let path = root.appendingPathComponent("Packs/\(id)/pack.json")
            let doc = try JSON.read(path.path)
            do {
                try references.keep(AndroidPack(doc, library: self))
            } catch {
                try AndroidWork.propagate(error)
                unavailable.insert(id)
                messages.append(try "《\(displayName(doc))》的文件不完整，请重新导入（\(importReason(error))）")
            }
        }

        let current = root.appendingPathComponent("current")
        if exists(current), !unavailable.isSubset(of: state.disabled) {
            // 只重做已生效的同一选择。未应用的排序和开关仍由玩家决定。
            if let preview = try? AndroidPreview(self), !preview.pending {
                let healthy = try AndroidPreview(self, unavailable: unavailable)
                _ = try apply(mounted: [], preview: healthy)
            }
        }
        var result = JSON.null
        if exists(current) {
            do {
                let key = try androidBaseKey(images: base.doc["images"].text, kit: base.doc["kit"].text)
                result = try references.keepResult(key)
            } catch {
                try AndroidWork.propagate(error)
                messages.append("\(AndroidDisk.result)（\(importReason(error))）")
                return ["state": .string("base"), "result": .null, "messages": .strings(messages)]
            }
        }
        // 无法读全引用时不猜哪些文件还能删。失效包的剩余原件仍可供用户重新导入。
        if unavailable.isEmpty { try references.clean() }
        return ["state": .string("ready"), "result": result, "messages": .strings(messages),
                "unavailable": .strings(unavailable.sorted())]
    }
}

private struct AndroidReferences {
    let root: URL
    var kept = Set<Data>()
    var cache = Set<String>()

    mutating func keep(_ pack: AndroidPack) throws {
        let prefix = String(pack.data.path.dropFirst(root.path.count + 1))
        let key = try pack.doc["input"].text
        kept.insert(Data("files/\(key)/index.json".utf8))
        // files 按实物位置列出普通原件、成品和更新后沿用的旧件。
        for (path, _) in try pack.files.pairs { kept.insert(Data((prefix + "/" + path).utf8)) }
    }

    mutating func keepResult(_ key: String) throws -> JSON {
        let current = try JSON.read(root.appendingPathComponent("current").path)
        let result = try current["result"].text
        try require(result.wholeMatch(of: #/applied/[0-9]+/result\.json/#) != nil, "current")
        let file = root.appendingPathComponent(result)
        let folder = file.deletingLastPathComponent()
        let doc = try JSON.read(file.path)
        try require(doc["format"].text == "pjdfa-result/1" && doc["base"].text == key, result)
        let files = try doc["files"]
        let empty = try doc["packs"].strings.isEmpty
        let tables = try doc["tables"].strings
        try require(tables == ["tables/roster.tsv", "tables/names.tsv", "tables/font.tsv"], result)
        for table in tables { _ = try files[table].integer }
        if empty {
            try require(doc["map"].matches(.null), result)
        } else {
            try require(doc["map"].text == "files.map" && files["files.map"].integer >= 0, result)
        }
        cache.insert(try current["cache"].text)
        for (name, size) in try files.pairs {
            let path: String
            if name.hasPrefix("../../") {
                let relative = String(name.dropFirst(6))
                try require(relative.hasPrefix("files/") || relative.hasPrefix("cache/"), name)
                path = try checkedFile(root.path, relative)
                kept.insert(Data(relative.utf8))
                if relative.hasPrefix("cache/") { cache.insert(String(relative.split(separator: "/")[1])) }
            } else {
                path = try checkedFile(folder.path, name)
            }
            try require(validResultFile(path, expected: size.integer), name)
        }
        return .string(result)
    }

    func clean() throws {
        let fm = FileManager.default
        try DeviceLibrary.removeUnusedLayers(mods: root, mounted: [])
        for dir in ["tmp", "cache"] {
            let folder = root.appendingPathComponent(dir)
            guard exists(folder) else { continue }
            for name in try fm.contentsOfDirectory(atPath: folder.path) where dir == "tmp" || !cache.contains(name) {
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
