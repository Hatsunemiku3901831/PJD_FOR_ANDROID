#if canImport(Android)
import Android
#endif
import Foundation

// K13。调用者只把完整的暂存目录换成 publishing。此前可取消，此后只剩可重复的落位步骤。
enum AndroidDisk {
    static let format = "pjdfa-library/1"
    static let broken = "MOD 库读不出来，请重新导入 MOD。成绩不受影响"
    static let version = "版本更新了，请重新导入 MOD。成绩不受影响"
    static let result = "MOD 结果不完整，重新应用就好"

    static func replace(_ from: URL, _ to: URL) throws {
        if rename(from.path, to.path) != 0 { throw AndroidWork.fileError(to.path, errno) }
        try sync(to.deletingLastPathComponent())
    }

    static func sync(_ file: URL) throws {
        let fd = open(file.path, O_RDONLY)
        guard fd >= 0 else { throw AndroidWork.fileError(file.path, errno) }
        defer { close(fd) }
        if fsync(fd) != 0 { throw AndroidWork.fileError(file.path, errno) }
    }

    static func flush(_ file: URL) throws {
        try AndroidWork.check()
        if try checkPlain(file.path) {
            for name in try FileManager.default.contentsOfDirectory(atPath: file.path) {
                try flush(file.appendingPathComponent(name))
            }
        }
        try sync(file)
    }

    static func library(_ root: URL) throws -> [String]? {
        let file = root.appendingPathComponent("library.json")
        guard exists(file) else {
            // 全新空库没有清单。先前已发布的库丢了清单时不能按空库清理。
            if exists(root.appendingPathComponent("mods.json")), !exists(root.appendingPathComponent("publishing")) {
                throw ModKitError(broken)
            }
            return nil
        }
        guard let doc = try? JSON.read(file.path), let kind = try? doc["format"].text else {
            throw ModKitError(broken)
        }
        try require(kind == format, version)
        guard let registered = try? doc["registered"].boolean,
              let ids = try? doc["packs"].strings, Set(ids).count == ids.count,
              ids.allSatisfy({ !$0.contains("/") && (try? safeRelative($0)) == $0 }) else {
            throw ModKitError(broken)
        }
        if registered, !exists(root.appendingPathComponent("ledger.json")) {
            throw ModKitError("ledger.json 登记文件缺失，无法加载 MOD")
        }
        return ids
    }

    // 包记录丢失时还要点名。开关和排序只读原有名称表，不重读每个包。
    static func titles(_ root: URL) throws -> [String: String] {
        let path = root.appendingPathComponent("library.json")
        guard exists(path), let names = try JSON.read(path.path).get("names") else { return [:] }
        return try Dictionary(uniqueKeysWithValues: names.pairs.map { ($0.0, try $0.1.text) })
    }

    static func ready(_ root: URL) throws {
        if exists(root.appendingPathComponent("publishing")) { throw AndroidFailure.busy }
    }

    // 只在提交者和空闲开库时调用。旧目录若已移除，待放入项仍在。若已改名，来源消失。
    @discardableResult
    static func finish(_ root: URL) throws -> Bool {
        let fm = FileManager.default
        let tx = root.appendingPathComponent("publishing")
        guard exists(tx) else { return true }
        let doc = try JSON.read(tx.appendingPathComponent("install.json").path)
        let removed = try doc["remove"].strings.map(safeRelative)
        let written = try doc["write"].strings.map(safeRelative)
        // 发布目录排他。长导入和另一队列的短操作可能都读取过旧方案。
        // mods.json 已落位时来源不存在，说明这次核对已通过。
        if exists(tx.appendingPathComponent("data/mods.json")) {
            let previous = root.appendingPathComponent("mods.json")
            let current: JSON = try exists(previous) ? .string(fingerprint(JSON.read(previous.path))) : .null
            if try !current.matches(doc["prior"]) {
                try retire(tx, in: root)
                return false
            }
        }
        for name in written {
            let staged = tx.appendingPathComponent("data/" + name)
            let target = root.appendingPathComponent(name)
            if !exists(staged) {
                try require(exists(target), "提交缺少 \(name)")
                continue
            }
            let folder = target.deletingLastPathComponent()
            try fm.createDirectory(at: folder, withIntermediateDirectories: true)
            if exists(target), try checkPlain(target.path) { try fm.removeItem(at: target) }
            try replace(staged, target)
            try sync(staged.deletingLastPathComponent())
            if folder != root { try sync(folder.deletingLastPathComponent()) }
        }
        for name in removed {
            let item = root.appendingPathComponent(name)
            if exists(item) {
                try fm.removeItem(at: item)
                try sync(item.deletingLastPathComponent())
            }
        }
        try retire(tx, in: root)
        return true
    }

    private static func retire(_ tx: URL, in root: URL) throws {
        // 先移走整个提交记录，避免中断在删除 install.json 和删除目录之间。
        let done = root.appendingPathComponent("tmp/" + UUID().uuidString)
        try replace(tx, done)
        try sync(root)
        try FileManager.default.removeItem(at: done)
    }
}

extension DeviceUpdate {
    // 同一编辑内部读自己的登记，其他调用在生效前仍读原文件。
    @TaskLocal static var draft: URL?
    var folder: URL { work.appendingPathComponent("commit") }

    // 同一份原件可能同时被新包、旧结果和运行中的游戏引用。重导只换缺件和坏件。
    mutating func originals(_ payload: URL, to name: String) throws {
        let current = root.appendingPathComponent(name)
        if !exists(current) {
            try move(payload, to: name)
            return
        }
        for path in try inventory(payload.path) {
            let old = current.appendingPathComponent(path), fresh = payload.appendingPathComponent(path)
            if exists(old), try digest(old.path) == digest(fresh.path) { continue }
            try move(fresh, to: safeRelative(name + "/" + path))
        }
    }

    mutating func save(_ state: AndroidPlans) throws {
        plans = state
        try save(state.doc, as: "mods.json")
    }

    mutating func publish() throws {
        guard !changes.isEmpty else { return }
        let data = folder.appendingPathComponent("data")
        var writes = [String](), removed = Set<String>()
        for (target, source) in changes {
            let name = String(target.path.dropFirst(root.path.count + 1))
            if source == work { removed.insert(name) }
            else { writes.append(name) }
        }
        if let plans {
            let ids = plans.order.sorted()
            let registered = writes.contains("ledger.json") || exists(root.appendingPathComponent("ledger.json"))
            let known = try AndroidDisk.titles(root).merging(titles) { _, new in new }
            let names = JSON.object(ids.compactMap { id in known[id].map { (id, .string($0)) } })
            let index: JSON = ["format": .string(AndroidDisk.format), "packs": .strings(ids),
                               "registered": .bool(registered), "names": names]
            try index.save(data.appendingPathComponent("library.json").path)
            writes.append("library.json")
        }
        if writes == ["ledger.json"] && removed.isEmpty {
            let ledger = data.appendingPathComponent("ledger.json")
            try AndroidDisk.flush(ledger)
            try AndroidDisk.replace(ledger, root.appendingPathComponent("ledger.json"))
            return
        }
        let prior = try plans?.source.map { JSON.string(try fingerprint($0)) } ?? .null
        let install: JSON = ["write": .strings(writes), "remove": .strings(removed.subtracting(writes).sorted()),
                             "prior": prior]
        try install.save(folder.appendingPathComponent("install.json").path)
        try AndroidDisk.flush(folder)
        try AndroidWork.check()
        try AndroidDisk.ready(root)
        let marker = root.appendingPathComponent("publishing")
        if rename(folder.path, marker.path) != 0 { throw AndroidWork.fileError(marker.path, errno) }
        try AndroidDisk.sync(root)
        try require(AndroidDisk.finish(root), "方案已经改变，本次操作未生效")
    }
}

#if PJD_CUTS
// 只编进电脑端的中断试验。自制底走实际的写文件、校验、落盘和目录发布。
extension DeviceLibrary {
    package func cutFixture(_ out: URL, makeBase: Bool) throws {
        if makeBase {
            try cleanStagedBases(out)
            let doc = base.doc
            let inputs = try doc["files"].pairs.map { name, _ in (name, try Data(contentsOf: base.files.appendingPathComponent(name))) }
            try publishBase(out.appendingPathComponent("sample")) { staged in
                try DeviceBase.write(staged, sources: inputs, occupied: Set(doc["occupied"].items.map { try $0.integer }),
                                     romfs: doc["romfs"].strings, kit: doc["kit"].text, images: doc["images"].text)
            }
        } else {
            var book = try ledger()
            let song = AndroidNumber(id: "mods-new-01234567-102", pack: "mods-new-01234567", original: 102)
            _ = try book.assign(.song, order: [983], candidates: [song], installed: [song.pack])
            try edit { try book.save(to: &$0) }
        }
    }
}
#endif
