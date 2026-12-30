import Foundation

/// 只选实装的镜像。键与本机路径、输入顺序、制作时间无关。
func androidBaseKey(images: String, kit: String, atlas: Bool) throws -> String {
    let input: JSON = ["images": .string(images), "kit": .string(kit)]
    // 每个内核只接受一份固定摘要的明文成员。未提供时保留原键。
    return try fingerprint(atlas ? input.merging(["atlas": .bool(true)]) : input)
}

extension DeviceBase {
    var hasAtlas: Bool { doc.get("files")?.get("jp/spr_sel_pvtmb.bin") != nil }

    func androidKey() throws -> String {
        try androidBaseKey(images: doc["images"].text, kit: doc["kit"].text, atlas: hasAtlas)
    }
}

package func buildAndroidBase(images: URL, profile: URL, selected: [String], kit: String, out: URL,
                              jp: URL? = nil) throws -> JSON {
    try AndroidWork.step("做底", 0, 1, 0)
    let mounts = try AndroidImages(images, manifest: profile.appendingPathComponent("images.tsv"), selected: selected)
    let atlas = try jp.map(jpAtlas)
    let key = try androidBaseKey(images: mounts.digest, kit: kit, atlas: atlas != nil)
    let result: JSON = ["key": .string(key)]
    try cleanStagedBases(out)
    let destination = out.appendingPathComponent(key)
    if exists(destination) {
        let current = try DeviceBase(destination)
        try require(current.androidKey() == key,
                    "\(key)/base.json 与镜像或内核版本不符")
        for directory in ["files", "mount"] {
            let folder = destination.appendingPathComponent(directory)
            try require(current.doc[directory].matches(payloadFiles(folder.path)), "\(key)/\(directory) 的文件或摘要不符")
        }
        return result
    }
    let rules = try JSON.read(profile.appendingPathComponent("modkit.json").path)
    try publishBase(destination) { staged in try writeBase(staged, mounts, rules, profile, kit, atlas) }
    return result
}

func cleanStagedBases(_ out: URL) throws {
    let prefix = ".building-pjdfa-"
    guard exists(out) else { return }
    for name in try FileManager.default.contentsOfDirectory(atPath: out.path)
        where name.hasPrefix(prefix) && UUID(uuidString: String(name.dropFirst(prefix.count))) != nil {
        try FileManager.default.removeItem(at: out.appendingPathComponent(name))
    }
}

func publishBase(_ destination: URL, write: (URL) throws -> Void) throws {
    let out = destination.deletingLastPathComponent()
    let staged = out.appendingPathComponent(".building-pjdfa-" + UUID().uuidString)
    let manager = FileManager.default
    try manager.createDirectory(at: staged, withIntermediateDirectories: true)
    defer { try? manager.removeItem(at: staged) }
    try write(staged)
    _ = try DeviceBase(staged)
    if AndroidWork.active { try AndroidWork.step("做底", 1, 1, deviceSize(staged, directory: true)) }
    try AndroidDisk.flush(staged)
    try AndroidDisk.replace(staged, destination)
}

private func writeBase(_ folder: URL, _ mounts: AndroidImages, _ rules: JSON, _ profile: URL, _ kit: String, _ atlas: Data?) throws {
    let body = mounts.images[0].image
    let spriteRules = try rules["sprites"]
    let path = try spriteRules["source"].text
    let source = try body.read(path)
    try require(sha256(source) == spriteRules["sourceSha256"].text, "\(path) 本体精灵表摘要不同")
    let corrected = try correctedSprites(source, changes: spriteRules["changes"].items)
    let facts = try AndroidFacts(mounts.images, rules: rules)
    var files = try DeviceBase.romPaths.map { ("rom/" + $0, try body.read($0)) }
    files.append(("rom/" + DeviceBase.spriteSourcePath, try corrected.serialized()))
    if let atlas { files.append(("jp/spr_sel_pvtmb.bin", atlas)) }
    files.append(("game.tsv", try Data(contentsOf: profile.appendingPathComponent("game.tsv"))))
    files.append(("assets.json", try facts.assets.stored))
    files.append(("scenes.json", try facts.scenes.stored))
    let mount = folder.appendingPathComponent("mount")
    try writeMount(mount, rules, mounts.images.map(\.name), bytes: corrected.wideSerialized())
    try DeviceBase.write(folder, sources: files, occupied: facts.occupied, romfs: facts.paths,
                         kit: kit, images: mounts.digest, mount: payloadFiles(mount.path), songMax: facts.songMax)
}

func correctedSprites(_ data: Data, changes: [JSON]) throws -> SpriteDB {
    var db = try SpriteDB(data)
    for row in changes {
        let index = try row["row"].integer
        let location = "spr_db.bin 图表第 \(index) 行"
        try require(db.rows.indices.contains(index), "\(location) 越界")
        let old = db.rows[index]
        try require(old.id == row["oldId"].integer && old.name == row["oldName"].text,
                    "\(location) 原值不符，实际 \(old.id) \(old.name)")
        db.rows[index] = try SpriteRow(row["newId"].integer, row["newName"].text, old.info)
    }
    return db
}

private func writeMount(_ folder: URL, _ rules: JSON, _ selected: [String], bytes: Data) throws {
    let sprites = try rules["sprites"], empty = try rules["empty"]
    let paths = try [sprites["source"].text] + sprites["copies"].strings
    try bytes.writeFile(folder.appendingPathComponent("spr_db.bin"))
    var rows = paths.map { "/\($0)\tspr_db.bin\t\(bytes.count)\n" }
    if try !selected.contains(empty["without"].text) {
        let path = try empty["path"].text
        let name = (path as NSString).lastPathComponent
        let blank = Data("customize_item.length=0\r\n".utf8)
        try blank.writeFile(folder.appendingPathComponent(name))
        rows.append("/\(path)\t\(name)\t\(blank.count)\n")
    }
    rows.sort { $0.utf8.lexicographicallyPrecedes($1.utf8) }
    try Data(rows.joined().utf8).writeFile(folder.appendingPathComponent("files.map"))
}
