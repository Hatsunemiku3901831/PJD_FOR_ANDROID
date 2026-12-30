import Foundation

// 登记行里的组号只属于同一张表。先试登记，再按图名查其他分集，最后才取 _EX。
// 每个包只索引一次，保留归档位置与序号，不把所有图集的像素留在内存里。
final class TileIndex {
    private typealias Position = (file: URL, index: Int)
    private var registered: [String: [Position]]?
    private var named = [String: [Position]]()
    private var scanned = 0

    func read(_ files: DevicePackFiles, _ code: String) throws -> Data? {
        if registered == nil { registered = try registrations(files) }
        for key in [code, code + "_EX"] {
            for entry in registered![key] ?? [] {
                if let bytes = try pixels(entry, registeredAs: key) { return bytes }
            }
            for entry in named[key] ?? [] {
                if let bytes = try pixels(entry) { return bytes }
            }
            while scanned < files.thumbnails.count {
                try AndroidWork.check()
                let file = files.thumbnails[scanned]
                scanned += 1
                do {
                    let set = try spriteSet(file)
                    for (i, name) in set.names.enumerated() {
                        guard let label = tileName(name) else { continue }
                        named[label, default: []].append((file, i))
                    }
                    for entry in named[key] ?? [] where entry.file == file {
                        if let bytes = try pixels(entry, set) { return bytes }
                    }
                } catch let error as ModKitError { try AndroidWork.propagate(error) }
            }
        }
        return nil
    }

    private func registrations(_ files: DevicePackFiles) throws -> [String: [Position]] {
        var result = [String: [Position]]()
        do {
            for db in try files.sceneTables("2d/mod_spr_db.bin", spriteTable) {
                let groups = Dictionary(db.groups.map { ($0.index, sceneSheet($0.file)) },
                                        uniquingKeysWith: { first, _ in first })
                for row in db.rows where row.name.hasPrefix("SPR_SEL_PVTMB_") && row.info & textureFlag == 0 {
                    guard let path = groups[row.info >> 16], let file = files.files[path]?.url else { continue }
                    let label = String(row.name.dropFirst("SPR_SEL_PVTMB_".count))
                    result[label, default: []].append((file, row.info & 0xffff))
                }
            }
        } catch let error as ModKitError { try AndroidWork.propagate(error) }
        return result
    }

    private func tileName(_ name: String) -> String? {
        let label = name.trimmingPrefix("SPR_SEL_PVTMB_")
        return label.wholeMatch(of: #/[0-9]+(_EX)?/#) == nil ? nil : String(label)
    }

    private func pixels(_ entry: Position, _ sheet: DeviceSprites? = nil, registeredAs key: String? = nil) throws -> Data? {
        do {
            let set = try sheet ?? spriteSet(entry.file)
            var i = entry.index
            guard set.rows.indices.contains(i) else { return nil }
            // 登记有时错开几格。图内写了别的曲号时，优先取这一份图集里的同名格。
            if let key, let name = tileName(set.names[i]), name != key {
                i = set.names.firstIndex { tileName($0) == key } ?? i
            }
            let bounds = try SpriteBounds(set.rows[i])
            guard bounds.width == 128 && bounds.height == 64 else { return nil }
            let row = try squared(set.rows[i], set.images)
            var rect = row
            rect.put(0, [0])
            let image = DeviceTextures(tail: 0x01010101, items: [set.images.items[bounds.texture]])
            let tile = DeviceSprites(textures: ["T"], names: ["tile"], images: image, rows: [rect], modes: [set.modes[i]])
            var raw = Data()
            for part in tile.parts { raw.append(part) }
            try checkFarcSize(raw.count)
            return try Artwork(member: "tile.bin", data: raw).decode("tile").2
        } catch let error as ModKitError {
            try AndroidWork.propagate(error)
            return nil
        }
    }
}
