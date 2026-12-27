import Foundation

// R01–R05。include 的先后顺序高于语言根。配置只影响首次启用，重导沿用方案里的开关。
struct AndroidRoots {
    let enabled: Bool
    var includes = [URL](), notes = [String]()

    init(_ folder: URL, config: JSON) throws {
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
                guard (try? safeRelative(name)) != nil else {
                    notes.append(prefix + "，路径越出包或格式不正确")
                    continue
                }
                guard let found = try existingFile([folder], name, directory: nil).first else {
                    notes.append(prefix + "，找不到目录 \(name)")
                    continue
                }
                guard try checkPlain(found.path) else {
                    notes.append(prefix + "，\(name) 不是目录")
                    continue
                }
                root = found
            }
            if !includes.contains(where: { $0.path.utf8.elementsEqual(root.path.utf8) }) { includes.append(root) }
        }
    }

    static func content(_ roots: [URL], chinese: Bool = true) throws -> [URL] {
        let localized = chinese ? ["rom_steam_cn/rom", "rom_switch_cn/rom"] : []
        let names = localized + ["rom_steam/rom", "rom_switch/rom", "rom"]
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
