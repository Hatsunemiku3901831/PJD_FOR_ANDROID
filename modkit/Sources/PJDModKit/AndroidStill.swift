import Foundation

let stillBackground = "still-background"
let stillKey = "field.01.spr_set_back"

/// 预制包可以分配到别的曲号，图集名称不能绑定导入时的槽位。
private func stillGroup(_ pid: String) -> String {
    "SPR_EDIT_JK_" + sha256(Data(pid.utf8)).prefix(16).uppercased()
}

extension Jacket {
    func stillArchive(_ member: String) throws -> Data {
        let scale = min(1, 1280 / Double(width), 720 / Double(height))
        let w = max(1, Int((Double(width) * scale).rounded()))
        let h = max(1, Int((Double(height) * scale).rounded()))
        let x0 = (1280 - w) / 2, y0 = (720 - h) / 2
        // JK 已解成从上到下的 RGBA。按目标像素中心取样，叠在黑底上，纹理行从下向上存。
        var rgba = [UInt32](repeating: 0xff000000, count: 1280 * 720)
        pixels.withUnsafeBytes { (bytes: UnsafeRawBufferPointer) in
            for y in 0..<h {
                let row = (2 * y + 1) * height / (2 * h) * width
                let start = (719 - y0 - y) * 1280 + x0
                for x in 0..<w {
                    let i = 4 * (row + (2 * x + 1) * width / (2 * w))
                    let a = UInt32(bytes[i + 3])
                    let r = (UInt32(bytes[i]) * a + 127) / 255
                    let g = (UInt32(bytes[i + 1]) * a + 127) / 255
                    let b = (UInt32(bytes[i + 2]) * a + 127) / 255
                    rgba[start + x] = 0xff000000 | b << 16 | g << 8 | r
                }
            }
        }
        let mip = DeviceMip(width: 1280, height: 720, format: 2, pixels: rgba.withUnsafeBytes { Data($0) })
        let texture = DeviceTexture(version: 4, levels: 1, faces: 1, flags: 0x0101, mips: [mip])
        let images = DeviceTextures(tail: 0x01010101, items: [texture])
        let bounds = [0, 0, 1, 1, 0, 0, 1280, 720].map { Int(Float($0).bitPattern) }
        let sheet = DeviceSprites(textures: ["RGBA"], names: ["IMAGE"], images: images,
                                  rows: [.words([0, 0] + bounds)], modes: [.words([0, 13])])
        // 调试编译下 joined() 会逐字节取，整张图要三百多毫秒。
        let parts = sheet.parts
        var raw = Data()
        raw.reserveCapacity(parts.reduce(0) { $0 + $1.count })
        for part in parts { raw.append(part) }
        return try farcPack(member, raw)
    }
}

struct StillBackground {
    let group: String, part: Data, charts: JSON, files: [String: URL]
    let image: URL, report: JSON

    init(_ job: SongConversion, folder: URL) throws {
        report = try job.audioReport()
        group = stillGroup(job.item.pid)
        image = folder.appendingPathComponent("background.farc")
        let jacket = try Jacket(Data(contentsOf: job.cover))
        try jacket.stillArchive(group.lowercased() + ".bin").writeFile(image)
        let pv = try pvName(job.item.pv)
        let keys = job.song.keys.filter { !$0.hasPrefix("movie_") && !$0.hasPrefix("field.") }
        var fields = keys.sorted().map { ($0, job.song[$0]!) }
        fields += [("field.length", "1"), (stillKey, group)]
        part = Data(fields.map { "\(pv).\($0.0)=\($0.1)\r\n" }.joined().utf8)

        var files = job.files
        for (index, entry) in try job.charts.pairs.enumerated() {
            let chart = try Data(contentsOf: files[entry.0]!)
            let path = folder.appendingPathComponent("still_\(index).dsc")
            // T05。旧版 Doatz 原谱直接进入静图转换，双结束例外仍按原始摘要认。
            let view = try chartView(chart, digest: entry.1["revision"].text)
            try backgroundChart(view, movie: false, still: true).write(to: path)
            files[entry.0] = path
        }
        self.files = files
        let result = try analyzeCharts(fields, files: files, name: job.item.pid, longLyrics: job.wide,
                                       relaxed: job.relaxed != nil, review: .dml)
        charts = try .object(result.pairs.map { name, entry in
            let prior = try job.charts[name]
            return (name, try entry.merging(["source": prior.get("source") ?? prior["revision"]]))
        })
    }
}

func inspectStill(_ data: Data, _ declared: Int, source: String) throws -> DSCReport {
    try require(backgroundChart(data, movie: false, still: true) == data, "\(source) 静态背景谱的指令不符")
    return try inspectDSC(data, declared, source: source, movieOnly: true, still: true)
}

func mediaFields(_ song: SongFields, _ location: String) throws -> [String] {
    if song[stillKey] == nil && song["field.length"] == nil { return ["movie_file_name"] }
    try require(song["field.length"] == "1" && !song.keys.contains { $0.hasPrefix("movie_") },
                "\(location) 静态背景字段不符")
    return [stillKey]
}

func packBackground(_ pid: String, song: SongFields, extra: [String], blobs: [String: URL],
                    refs: inout [String: String]) throws -> (key: String, role: String) {
    if !extra.contains(stillBackground) {
        guard let movie = song["movie_file_name"] else { throw ModKitError("\(pid) 缺少影片声明") }
        return (movie, "movie")
    }
    let group = stillGroup(pid)
    guard !extra.contains(sourceMovie), song[stillKey] == group, let image = blobs[group] else {
        throw ModKitError("\(pid) 静态背景与影片声明冲突或缺少静态图")
    }
    let art = try Artwork(Data(contentsOf: image))
    let name = group.lowercased()
    try require(art.member == name + ".bin" && art.sprites.map(\.name) == ["IMAGE"] &&
                art.textures.map(\.name) == ["RGBA"] && art.sprites[0].matches &&
                art.sprites[0].bounds.width == 1280 && art.sprites[0].bounds.height == 720,
                "\(pid) 静态背景应为 1280×720 的 IMAGE 精灵")
    refs[group] = "rom/2d/\(name).farc"
    return (group, "art")
}

func songResources(_ song: JSON, _ pack: JSON, accepted: inout Set<String>) throws -> [(String, JSON)] {
    let resources = try song["resources"]
    guard try song.get("background")?.text == stillBackground else { return try resources.pairs }
    let group = try stillGroup(pack["id"].text)
    let path = switchRoot + "2d/" + group.lowercased() + ".farc"
    try require(resources[group].text == path, "invalid resource path: \(group)")
    accepted.insert("romfs/" + path)
    return try resources.pairs.filter { $0.0 != group }
}

extension Additions {
    var stills: [String] { fields.keys.sorted().compactMap { fields[$0]?[stillKey] } }
}

func registerStills(_ groups: [String], in patch: inout [String: Data], wide: Bool) throws {
    guard !groups.isEmpty else { return }
    var db = try SpriteDB(patch[spritePath]!, wide: wide)
    let shortage = db.groups.count + groups.count - (wide ? wideCapacity : setCapacity)
    try require(shortage <= 0, "静态背景图集超过精灵表容量，还差 \(shortage) 组")
    var groupID = db.groups.map(\.id).max()! + 1, rowID = db.rows.map(\.id).max()! + 1
    for group in groups {
        let index = db.groups.count, bits = index << (wide ? 15 : 16)
        db.groups.append(SpriteGroup(groupID, group, group.lowercased() + ".bin", index))
        db.rows.append(SpriteRow(rowID, "SPRTEX" + group.dropFirst(3) + "_RGBA", textureFlag | bits))
        db.rows.append(SpriteRow(rowID + 1, group + "_IMAGE", bits))
        groupID += 1
        rowID += 2
    }
    patch[spritePath] = try db.serialized()
}

func checkStills(_ groups: [String], db: SpriteDB, refs: [String: Int], shift: Int) throws {
    for (name, group) in zip(groups, db.groups.suffix(groups.count)) {
        let bits = group.index << shift
        try require(group.name == name && group.file == name.lowercased() + ".bin" &&
                    refs[name + "_IMAGE"] == bits && refs["SPRTEX" + name.dropFirst(3) + "_RGBA"] == (textureFlag | bits),
                    "\(name) 静态背景精灵引用不符")
    }
}
