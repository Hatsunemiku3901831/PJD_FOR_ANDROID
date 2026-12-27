// K12。纯 Swift 样本与期望，独立于内核、文件系统和配置解析器。路径列表只枚举自制包会出现的位置。
struct UpdateExpectations {
    static let sound = "rom/sound/demo.farc", song = "rom/mod_pv_db.txt"
    static let text = "rom/lang2/mod_str_array.toml", field = "rom/mod_pv_field.txt", chart = "rom/script/reused.dsc"

    struct File: Equatable {
        let path: String
        let edit: Int

        // 每个版本和位置有独立的内容。新歌表只引用同一份谱。
        var body: String {
            let tag = "#\(edit)/\(path)\n"
            return path.hasSuffix("/" + song) ? "pv_3100.difficulty.easy.0.script_file_name=\(chart)\n" + tag : tag
        }
    }

    struct Patch {
        let roots: [String]
        let files: [File]
    }

    let path: String
    var original: Patch {
        let names = ["a", "a/rom_switch", "a/rom_steam_cn", "b", "c"].map { $0 + "/" + path }
        return Patch(roots: ["a", "b"], files: (names + ["c/" + Self.field, "c/" + Self.chart]).map { File(path: $0, edit: 0) })
    }

    var sequences: [[Patch]] {
        func patches(_ edit: Int) -> [Patch] {
            var result = [Patch]()
            for (roots, outside) in [(["b", "a"], "c"), (["new"], "a"), (["c", "a", "b"], "other"), (["b"], "a")] {
                let last = roots.last!
                for dir in [last, outside, last + "/rom_steam_cn"] {
                    result.append(Patch(roots: roots, files: [File(path: dir + "/" + path, edit: edit)]))
                }
                result.append(Patch(roots: roots, files: []))
            }
            return result
        }
        let second = patches(2) + [Patch(roots: [], files: [])]
        var all = patches(1).flatMap { first in second.map { [first, $0] } }
        // a 的新版未选中。b 的补丁覆盖了生效的旧 a，不能连 a 的新版一起丢掉。
        all.append([Patch(roots: ["new"], files: [File(path: "a/" + path, edit: 1)]),
                    Patch(roots: ["b"], files: [File(path: "b/" + path, edit: 2)]),
                    Patch(roots: ["a", "b"], files: [])])
        return all.map { $0 + [$0.last!] }
    }

    struct Image: Equatable {
        var copies = [String: File]()   // 每个物理位置最近一次收到的内容，包括未选中的文件。
        var order = [String: [File]]()  // 上次配置实际选到的内容。可以与同位置的新文件不同。

        var hasTable: Bool { order[song] != nil || order[field] != nil || order[text] != nil }
    }

    // 按每个逻辑位置单独算。丢掉旧件只限于被覆盖的一组，不让新根序改变追加段。
    func overlay(_ patch: Patch, on prior: Image) -> Image {
        let incoming = Dictionary(uniqueKeysWithValues: patch.files.map { ($0.path, $0) })
        var next = Image(copies: prior.copies)
        for key in [path, Self.field, Self.chart] {
            let scan = patch.roots.flatMap { root in
                let prefix = root + "/"
                return key == Self.text ? [prefix + key] : [prefix + "rom_steam_cn/" + key,
                                                            prefix + "rom_switch/" + key, prefix + key]
            }
            let previous = prior.order[key, default: []]
            let offered = scan.compactMap { incoming[$0] }
            if !offered.isEmpty {
                for file in previous where next.copies[file.path] == file { next.copies[file.path] = nil }
                for name in scan { next.copies[name] = nil }
                next.order[key] = offered
            } else if !scan.isEmpty {
                let kept = scan.compactMap { prior.copies[$0] } + previous.filter { !scan.contains($0.path) }
                if !kept.isEmpty { next.order[key] = kept }
            }
        }
        for file in patch.files { next.copies[file.path] = file }
        return next
    }

    func apply(_ patch: Patch, to prior: Image) -> (branch: String, image: Image) {
        let fresh = overlay(patch, on: Image())
        let both = overlay(patch, on: prior)
        if fresh.order[Self.song] != nil && fresh.order[Self.chart] == nil && both.order[Self.chart] != nil {
            return ("U04", both)
        }
        if !fresh.hasTable && both.hasTable { return ("U05", both) }
        return (patch.roots.isEmpty ? "空根" : "整包", fresh)
    }
}
