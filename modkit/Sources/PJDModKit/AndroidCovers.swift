import Foundation

// B16。只对输入格式退让。读盘、写盘和取消错误由调用方照常处理。
func androidArt(_ files: DevicePackFiles, pv: Int, doatzAt folder: URL? = nil,
                tileSources: [DevicePackFiles]? = nil) throws
    -> (cover: Data, thumbs: Data, note: String?) {
    let code = tileCode(pv)
    var tile: Data?
    for pack in tileSources ?? [files] {
        if let found = try pack.tileIndex.read(pack, code) {
            tile = found
            break
        }
    }
    let reason: String
    if let file = files.files["2d/spr_sel_pv\(code).farc"]?.url {
        do {
            let source = try folder.map { try doatzRectangles(file, $0) } ?? file
            let cover = try normalCover(source, code)
            let pixels = try tile ?? drawnThumbnail(Jacket(cover))
            return (cover, try thumbnailArchive(pixels, code), nil)
        } catch let error as ModKitError {
            try AndroidWork.propagate(error)
            reason = error.message == "归档是加密的" ? "封面是加密的" : "封面图的格式不认识"
        }
    } else {
        reason = "没有封面"
    }
    let cover = try substituteCover(tile, code)
    let pixels = try tile ?? drawnThumbnail(Jacket(cover))
    return (cover, try thumbnailArchive(pixels, code), reason + (tile == nil ? "，用了占位图" : "，已用小图补了封面"))
}

// 少数 LOGO 用整幅纹理，却把两像素边距算进了起点。不能按 UV 右下角裁掉正文。
func fullLogo(_ row: Data, _ images: DeviceTextures) throws -> Data {
    let b = try SpriteBounds(row), mip = images.items[b.texture].mips[0]
    let w = Double(mip.width), h = Double(mip.height)
    // 有的包把 LOGO 矩形留空，图仍在第二张纹理里。
    if b.width == 0 && b.height == 0 {
        return .words([b.texture, b.unknown, 0, 0, 0x3f800000, 0x3f800000, 0, 0,
                       Int(Float(w).bitPattern), Int(Float(h).bitPattern)])
    }
    if mip.format == 11 && (b.x >= w || b.y >= h), let box = opaqueBox(mip),
       b.width == Double(box.width), b.height == Double(box.height) {
        return b.moved(box.x, box.y, mip.width, mip.height, texture: b.texture)
    }
    guard b.width == w, b.height == h, b.x == 2, b.y == 2,
          abs(b.uv[0] - 2 / w) < 1e-5, abs(b.uv[1] - 2 / h) < 1e-5 else { return row }
    return b.moved(0, 0, mip.width, mip.height, texture: b.texture)
}

private func substituteCover(_ tile: Data?, _ code: String) throws -> Data {
    let size = tile == nil ? 128 : 448
    let pixels: Data
    if let tile {
        // 取斜切图内的 56×56 方块，放大八倍。解码行自上而下，纹理行自下而上。
        var square = [UInt32](repeating: 0, count: size * size)
        tile.withUnsafeBytes { (source: UnsafeRawBufferPointer) in
            for y in 0..<size {
                let row = (4 + y / 8) * 128 + 49
                let start = (size - 1 - y) * size
                for x in 0..<size {
                    square[start + x] = source.loadUnaligned(fromByteOffset: (row + x / 8) * 4, as: UInt32.self)
                }
            }
        }
        pixels = square.withUnsafeBytes { Data($0) }
    } else {
        // 深蓝唱片、青色中心标，按像素生成应用自带的占位图。
        var disc = [UInt32](repeating: 0xff473127, count: 128 * 128)
        for y in 0..<128 {
            for x in 0..<128 {
                let dx = 2*x - 127, dy = 2*y - 127
                switch dx*dx + dy*dy {
                case 0..<64: disc[y*128+x] = 0xff342018
                case 64..<1156: disc[y*128+x] = 0xffcbd54a
                case 1156..<4356, 4624..<7744, 8100..<10816: disc[y*128+x] = 0xff251712
                default: break
                }
            }
        }
        pixels = disc.withUnsafeBytes { Data($0) }
    }
    func texture(_ size: Int, _ data: Data) -> DeviceTexture {
        let mip = DeviceMip(width: size, height: size, format: 2, pixels: data)
        return DeviceTexture(version: 4, levels: 1, faces: 1, flags: 0x0101, mips: [mip])
    }
    let images = DeviceTextures(tail: 0x01010102, items: [texture(size, pixels), texture(4, Data(count: 64))])
    let clear = Data.words([1, 0, 0, 0, 0x3f800000, 0x3f800000, 0, 0, 0x40800000, 0x40800000])
    let side = Int(Float(size).bitPattern)
    let jacket = Data.words([0, 0, 0, 0, 0x3f800000, 0x3f800000, 0, 0, side, side])
    let set = DeviceSprites(textures: ["MERGE_D5COMP_0", "MERGE_D5COMP_1"],
                            names: ["BG", "JK", "LOGO"].map { "SONG_\($0)\(code)" }, images: images,
                            rows: [clear, jacket, clear], modes: Array(repeating: .words([0, 14]), count: 3))
    return try farcPack("spr_sel_pv\(code).bin", Data(set.parts.joined()))
}
