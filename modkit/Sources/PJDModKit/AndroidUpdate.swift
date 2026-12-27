import Foundation

// 一个物理位置可以同时有未选中的新件和仍在生效的旧件。追加段直接记实物，不能用路径再查最新版。
struct AndroidUpdate {
    struct File {
        let path: String
        let url: URL
        let row: JSON
        let from: String?

        var record: JSON {
            get throws {
                if let from { return try row.merging(["from": .string(from)]) }
                return row
            }
        }
    }

    struct Hit {
        let name: String
        let file: File
        var key: String { name.lowercased() }
    }

    let folder: URL, config: JSON
    let roots: AndroidRoots
    let files: [String: File], inherited: [Hit], active: [Hit]

    // 直接指向 files/<摘要>/data，连续更新不会形成逐级开旧清单的链。
    init(folder: URL, config: JSON, index: JSON, owner: String? = nil, depot: (String) -> URL) throws {
        func read(_ path: String, _ row: JSON) throws -> File {
            let source = try row.get("from")?.text ?? owner
            let url = (source.map(depot) ?? folder).appendingPathComponent(path)
            return File(path: path, url: url, row: row, from: source)
        }
        let raw: JSON, tail: [Hit]
        if case .string("pjdfa-update/1") = index.get("format") {
            raw = try index["files"]
            tail = try index["inherited"].items.map {
                try Hit(name: $0["name"].text, file: read($0["path"].text, $0["file"]))
            }
        } else {
            raw = index
            tail = []
        }
        var entries = [String: File]()
        for (path, row) in try raw.pairs { entries[path] = try read(path, row) }
        try self.init(folder: folder, config: config, files: entries, inherited: tail)
    }

    private init(folder: URL, config: JSON, files: [String: File], inherited: [Hit]) throws {
        self.folder = folder
        self.config = config
        self.files = files
        self.inherited = inherited
        var directories = Set<String>()
        for path in files.keys {
            var name = ""
            for part in path.lowercased().split(separator: "/").dropLast() {
                name += (name.isEmpty ? "" : "/") + part
                directories.insert(name)
            }
        }
        var roots = try AndroidRoots(folder, config: config, directories: directories)
        let ordered = files.values.sorted { $0.path.utf8.lexicographicallyPrecedes($1.path.utf8) }
        let selected = AndroidRoots.selected(roots.includes) { root, name -> [(String, File)] in
            let rel = root.path == folder.path ? "" : String(root.path.dropFirst(folder.path.count + 1)).lowercased() + "/"
            let dir = rel + name
            guard directories.contains(dir) else { return [] }
            let prefix = dir + "/"
            return ordered.compactMap { file in
                guard file.path.lowercased().hasPrefix(prefix) else { return nil }
                return (String(file.path.dropFirst(prefix.count)), file)
            }
        }
        roots.notes += selected.notes
        self.roots = roots
        active = selected.items.map { Hit(name: $0, file: $1) } + inherited
    }

    var index: JSON {
        get throws { try manifest { try $0.record } }
    }

    // 比同批重导前后的内容时只忽略存储目录。位置、追加次序、原件和成品摘要仍须相同。
    func sameContents(as prior: AndroidUpdate) throws -> Bool {
        func content(_ file: File) throws -> JSON {
            try .object(file.row.pairs.filter { $0.0 != "from" })
        }
        return try manifest(content).matches(prior.manifest(content))
    }

    private func manifest(_ record: (File) throws -> JSON) throws -> JSON {
        let items = try JSON.object(files.values.map { ($0.path, try record($0)) })
        if inherited.isEmpty { return items }
        let tail: [JSON] = try inherited.map {
            try ["name": .string($0.name), "path": .string($0.file.path), "file": record($0.file)]
        }
        return ["format": .string("pjdfa-update/1"), "files": items, "inherited": .array(tail)]
    }

    // 追加段通常和物理位置表共用原件。只有同路径藏着新版时，两份才分别计入大小和引用。
    var originals: [File] {
        var seen = Set<URL>()
        return (Array(files.values) + inherited.map(\.file)).filter { seen.insert($0.url).inserted }
    }

    // U04、U05。物理位置按新配置重排，一组只要有选中的新件，就撤掉该组从前及本次选到的所有旧件。
    func overlay(_ old: AndroidUpdate) throws -> AndroidUpdate {
        let replacing = Set(active.map(\.key))
        let newNames = Set(files.keys.map { $0.lowercased() })
        var entries = old.files.filter { !newNames.contains($0.key.lowercased()) }
        entries.merge(files) { _, new in new }
        let scan = try AndroidUpdate(folder: folder, config: config, files: entries, inherited: [])
        guard !scan.roots.includes.isEmpty else { return self }
        var selected = Set<String>()
        for item in scan.active {
            selected.insert(item.file.path.lowercased())
            if replacing.contains(item.key), files[item.file.path] == nil { entries[item.file.path] = nil }
        }
        var tail = [Hit]()
        for item in old.active {
            if replacing.contains(item.key) {
                let file = item.file
                if files[file.path] == nil, entries[file.path]?.url == file.url { entries[file.path] = nil }
            } else if !selected.contains(item.file.path.lowercased()) {
                tail.append(item)
            }
        }
        return try AndroidUpdate(folder: folder, config: config, files: entries, inherited: tail)
    }

    func choose(_ old: AndroidUpdate) throws -> (view: AndroidUpdate, rule: String?) {
        let combined = try overlay(old)
        let incoming = Set(active.map(\.key)), available = Set(combined.active.map(\.key))
        if incoming.isDisjoint(with: Self.tables), !available.isDisjoint(with: Self.tables) {
            return (combined, "U05")
        }
        for table in active where table.key == "mod_pv_db.txt" {
            let data = try Data(contentsOf: table.file.url)
            let rows = try parsePV(data, table.file.path, invalidID: { _ in }).rows
            for row in rows where row.key.hasSuffix("_file_name") {
                let names = row.key == "movie_file_name" ? declaredMovies(row.value)
                    : [String(row.value.replacing("\\", with: "/").lowercased().trimmingPrefix("rom/"))]
                if incoming.isDisjoint(with: names), !available.isDisjoint(with: names) { return (combined, "U04") }
            }
        }
        return (self, nil)
    }

    // P30 与格式索引中列出的固定位置。备份目录中的同名文件不算登记表。
    private static let tables: Set<String> = [
        "mod_pv_db.txt", "mod_pv_field.txt", "2d/mod_spr_db.bin", "2d/mod_aet_db.bin",
        "objset/mod_obj_db.bin", "objset/mod_tex_db.bin", "auth_3d/mod_auth_3d_db.bin",
        "mod_stage_data.bin", "rob/mod_mot_db.farc", "mod_gm_module_tbl.farc",
        "mod_gm_customize_item_tbl.farc", "mod_chritm_prop.farc", "mod_hand_item_data.txt",
        "skin_param/mod_sp_skp_db.txt", "skin_param/mod_osage_setting.txt", "mod_gm_plate_tbl.farc",
        "mod_gm_collection_card_tbl.farc", "mod_module_info.txt", "mod_customize_item_info.txt",
        "mod_rob_sleeve_data.txt", "mod_pv_weight_db.txt", "lang2/mod_str_array.toml",
    ]
}
