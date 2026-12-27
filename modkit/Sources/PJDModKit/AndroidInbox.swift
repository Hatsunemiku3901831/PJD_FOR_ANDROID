import Foundation

// R08。传入归档或包内的相对文件名，只按整个目录分量判断。
func androidOmit(_ path: String) -> Bool {
    let parts = path.lowercased().split { $0 == "/" || $0 == "\\" }
    return parts.last?.hasSuffix(".dll") == true || parts.dropLast().contains {
        $0 == "osage_play_data" || $0 == "photo_print" || $0 == "logs"
    }
}

// P04–P06。只认 config.toml，并保留内层候选。外层能否生效由读取清单的一层决定。
func androidFolders(_ root: URL, name: String, omitted: [String] = []) throws -> [URL] {
    let files = try inventory(root.path)
    var seen = Set<Data>()
    let packages = files.compactMap { name -> URL? in
        guard (name as NSString).lastPathComponent.lowercased() == "config.toml", !androidOmit(name) else { return nil }
        let folder = root.appendingPathComponent(name).deletingLastPathComponent()
        return seen.insert(Data(folder.path.utf8)).inserted ? folder : nil
    }
    if !packages.isEmpty {
        return packages.sorted { $0.path.utf8.lexicographicallyPrecedes($1.path.utf8) }
    }
    if omitted.isEmpty, (1...2).contains(files.count), try files.allSatisfy({ path in
        let file = root.appendingPathComponent(path)
        let hint = ["txt", "url", "html", "md", "markdown"].contains(file.pathExtension.lowercased())
        let content = path.lowercased().split(separator: "/").dropLast().contains { $0 == "rom" }
        guard hint && !content && !file.lastPathComponent.lowercased().hasPrefix("mod_") else { return false }
        return try file.resourceValues(forKeys: [.fileSizeKey]).fileSize! <= 4096
    }) {
        throw ModKitError("\(name)：作者把 MOD 放在别处，请从网页上的其他地址下载，再导入")
    }
    throw ModKitError("\(name)：找不到 config.toml，请导入带配置的完整包")
}

func androidNested(_ folder: URL, among candidates: [URL]) -> Bool {
    let prefix = folder.path + "/"
    return candidates.contains { $0.path.hasPrefix(prefix) }
}

// U03。只有紧贴压缩包根的配置才借用归档名，去掉最后一个扩展名。
func androidPackageName(_ folder: URL, root: URL, name: String, archive: Bool) -> String {
    let label = archive && folder.path == root.path ? (name as NSString).deletingPathExtension : folder.lastPathComponent
    return label.precomposedStringWithCanonicalMapping
}

// P11。网页字段不参与身份，也不向网站请求任何内容。
func androidMetadata(_ folder: URL, supplied: JSON?, view: AndroidUpdate? = nil) throws -> JSON {
    func file(_ name: String) throws -> URL? {
        guard let view else { return try existingFile([folder], name).first }
        let path = view.files.keys.filter { $0.lowercased() == name }.sorted().first
        return (view.files[name] ?? path.flatMap { view.files[$0] })?.url
    }
    var fields = [(String, JSON)]()
    if let supplied, supplied.truth {
        fields.append(("source", supplied))
    } else if let file = try file("mod.json"),
              let metadata = try? JSON.read(file.path), let source = androidOrigin(metadata) {
        fields.append(("source", source))
    }
    if let image = try file("preview.png") {
        fields.append(("preview", .string(image.lastPathComponent)))
    }
    return .object(fields)
}

private func androidOrigin(_ metadata: JSON) -> JSON? {
    guard case .string(let address) = metadata.get("homepage"),
          let url = URLComponents(string: address), let host = url.host?.lowercased(),
          ["https", "http"].contains(url.scheme?.lowercased()), url.user == nil, url.port == nil else { return nil }
    let path = url.path.split(separator: "/")
    guard path.count == 2, path[1].utf8.allSatisfy({ (48...57).contains($0) }),
          let number = Int(path[1]), number > 0 else { return nil }
    let site: String
    switch host {
    case "gamebanana.com", "www.gamebanana.com":
        guard ["mods", "sounds", "wips"].contains(path[0]) else { return nil }
        site = "gamebanana"
    case "divamodarchive.com", "www.divamodarchive.com":
        guard path[0] == "posts" else { return nil }
        site = "divamodarchive"
    default: return nil
    }
    var fields: [(String, JSON)] = [("site", .string(site)), ("type", .string(String(path[0]))), ("id", .int(number))]
    if case .string(let text) = metadata.get("lastupdate"),
       let parts = text.wholeMatch(of: #/([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2})(?:\.[0-9]+)?(Z|[+-][0-9]{2}:?[0-9]{2})?/#),
       let date = ISO8601DateFormatter().date(from: String(parts.1) + (parts.2.map(String.init) ?? "Z")) {
        fields.append(("updated", .int(Int(date.timeIntervalSince1970))))
    }
    return .object(fields)
}
