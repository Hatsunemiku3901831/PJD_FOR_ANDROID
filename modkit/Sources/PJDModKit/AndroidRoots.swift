import Foundation

// R01–R05。include 的先后顺序高于语言根。配置只影响首次启用，重导沿用方案里的开关。
struct AndroidRoots {
    let enabled: Bool
    var includes = [URL](), notes = [String]()

    init(_ folder: URL, config: JSON, directories: Set<String>? = nil) throws {
        if case .bool(false) = config.get("enabled") { enabled = false } else { enabled = true }
        guard let field = config.get("include") else { return }
        guard case .array(let entries) = field else {
            notes.append("include 不是数组，没有读取内容目录")
            return
        }
        for (index, item) in entries.enumerated() {
            let prefix = "已跳过 include 第 \(index + 1) 项"
            guard case .string(let name) = item, !name.isEmpty else {
                notes.append(prefix + "，需要非空目录名")
                continue
            }
            let root: URL
            if name == "." {
                root = folder
            } else {
                guard let relative = try? safeRelative(name) else {
                    notes.append(prefix + "，路径越出包或格式不正确")
                    continue
                }
                let found: URL?
                if let directories {
                    found = directories.contains(relative.lowercased()) ? folder.appendingPathComponent(relative) : nil
                } else {
                    found = try existingFile([folder], name, directory: nil).first
                }
                guard let found else {
                    notes.append(prefix + "，找不到目录 \(name)")
                    continue
                }
                guard try directories != nil || checkPlain(found.path) else {
                    notes.append(prefix + "，\(name) 不是目录")
                    continue
                }
                root = found
            }
            if !includes.contains(where: { $0.path.lowercased() == root.path.lowercased() }) { includes.append(root) }
        }
    }

    static func names(chinese: Bool = true) -> [String] {
        let localized = chinese ? ["rom_steam_cn/rom", "rom_switch_cn/rom"] : []
        return localized + ["rom_steam/rom", "rom_switch/rom", "rom"]
    }

    // R03、P30。同一物理目录只读一次。兼有语言目录和普通根两种身份时，文字表按普通根的次序生效。
    static func selected<T>(_ roots: [URL], chinese: Bool = true,
                            entries: (URL, String) throws -> [(String, T)]) rethrows
        -> (items: [(String, T)], notes: [String]) {
        let ordinary = roots.map { $0.path.lowercased() + "/rom" }
        var seen = Set<String>(), text = [String: [(String, T)]]()
        var items = [(String, T)](), notes = [String]()
        for (i, root) in roots.enumerated() {
            for name in names(chinese: chinese) {
                let dir = root.path.lowercased() + "/" + name
                guard seen.insert(dir).inserted else { continue }
                for (path, file) in try entries(root, name) {
                    if path.split(separator: "/").contains(where: { $0.hasPrefix(".") || $0 == "__MACOSX" }) { continue }
                    if path.lowercased() == "lang2/mod_str_array.toml" {
                        if ordinary.contains(dir) { text[dir, default: []].append((path, file)) }
                        else { notes.append("文字表请放在 rom/lang2 下") }
                    } else { items.append((path, file)) }
                }
            }
            items += text.removeValue(forKey: ordinary[i]) ?? []
        }
        return (items, notes)
    }

    static func content(_ roots: [URL], chinese: Bool = true) throws -> [URL] {
        let names = names(chinese: chinese)
        var seen = Set<Data>(), result = [URL]()
        for root in roots {
            for name in names {
                if let dir = try existingFile([root], name, directory: true).first,
                   seen.insert(Data(dir.path.utf8)).inserted {
                    result.append(dir)
                }
            }
        }
        return result
    }
}
