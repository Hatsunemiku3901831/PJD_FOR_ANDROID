import CThumbnail
import Foundation

let tileGroup = "SPR_SEL_PVTMB_MOD"
let tileMember = tileGroup.lowercased() + ".bin"

// 原号和运行号都只补足到三位，四位、五位按全号登记和回读。
func tileCode(_ number: Int) -> String { String(format: "%03d", number) }

// 原包取图和缺图互补已经完成。这里只按生效顺序排页，歌名、封面与曲号一同发布。
func independentTiles(_ art: [CoverInput], groupID: Int, index: Int, add: (String, Int) -> Void,
                      check: () throws -> Void) throws -> (archive: Data, group: SpriteGroup) {
    var images = [DeviceTexture](), rows = [Data](), modes = [Data]()
    for start in stride(from: 0, to: art.count, by: tilesPerPage) {
        var tiles = [Tile]()
        for item in art[start...].prefix(tilesPerPage) {
            try check()
            let (member, data) = try farcUnpack(item.thumbnail)
            try require(member == "spr_sel_pvtmb.bin", "小图成员名不符")
            let (source, mode) = try Atlas(data).tile(item.source)
            tiles.append(try compressedTile(cropTile(source.block, source.rect)))
            modes.append(mode)
        }
        let (page, rects) = try sheet(tiles, images.count)
        let mip = try DeviceMip(width: page.word(20), height: page.word(24), format: 9, pixels: Data(page.dropFirst(40)))
        images.append(DeviceTexture(version: 4, levels: 1, faces: 1, flags: 0x0101, mips: [mip]))
        rows += rects
    }
    let sprites = DeviceSprites(textures: images.indices.map { "MERGE_D5COMP_\($0)" },
                                names: art.map { tileCode($0.target) },
                                images: DeviceTextures(tail: 0x01010100 | images.count, items: images),
                                rows: rows, modes: modes)
    var raw = Data()
    for part in sprites.parts { raw.append(part) }
    let archive = try farcPack(tileMember, raw)
    let bits = index << 15
    for (page, name) in sprites.textures.enumerated() {
        add("SPRTEX_SEL_PVTMB_MOD_" + name, textureFlag | bits | page)
    }
    for (i, code) in sprites.names.enumerated() { add("SPR_SEL_PVTMB_" + code, bits | i) }
    return (archive, SpriteGroup(groupID, tileGroup, tileMember, index))
}

private func compressedTile(_ tile: Tile) throws -> Tile {
    if try tile.block.word(28) == 9 { return tile }
    try require(tile.block.word(20) == 132 && tile.block.word(24) == 68 && tile.block.count == 40 + 132*68*4,
                "小图应含两像素边距")
    var result = Data(tile.block.prefix(40))
    result.put(28, [9, 0, 132*68])
    result.count += 132*68
    tile.block.withUnsafeBytes { source in
        result.withUnsafeMutableBytes { target in
            pjdfa_thumbnail_bc3(source.bindMemory(to: UInt8.self).baseAddress! + 40,
                                target.bindMemory(to: UInt8.self).baseAddress! + 40)
        }
    }
    return (result, tile.rect)
}

func checkIndependentTiles(_ bytes: Data, slots: [Int], group: SpriteGroup, refs: [String: Int]) throws -> Int {
    let atlas = try Artwork(bytes)
    let pages = (slots.count + tilesPerPage - 1) / tilesPerPage
    try require(group.name == tileGroup && group.file == tileMember && atlas.member == tileMember &&
                atlas.textures.count == pages && atlas.sprites.count == slots.count, "独立小图组登记不符")
    let bits = group.index << 15
    for (page, texture) in atlas.textures.enumerated() {
        try require(texture.name == "MERGE_D5COMP_\(page)" && texture.levels[0].format == 9 &&
                    refs["SPRTEX_SEL_PVTMB_MOD_\(texture.name)"] == (textureFlag | bits | page),
                    "独立小图第 \(page+1) 页纹理不符")
    }
    for (i, slot) in slots.enumerated() {
        let code = tileCode(slot)
        let item = atlas.sprites[i], b = item.bounds
        try require(item.name == code && item.matches && b.width == 128 && b.height == 64 &&
                    b.texture == i / tilesPerPage && refs["SPR_SEL_PVTMB_" + code] == (bits | i),
                    "PV\(code) 独立小图引用不符")
    }
    return pages
}
