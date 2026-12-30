import Foundation

package struct AndroidFacts {
    package let assets: JSON, scenes: JSON
    package let occupied: Set<Int>
    package let songMax: Int
    package let paths: [String]

    package init(_ images: [(name: String, image: AndroidRomImage)], rules: JSON) throws {
        let ordered = images.sorted { (Int($0.name) ?? 0) < (Int($1.name) ?? 0) }
        guard let base = ordered.first, base.name == "romfs" else {
            throw ModKitError("缺少本体镜像 romfs.img")
        }
        let pools = try rules["pools"]
        let sources = AndroidFactSources(base.image, ordered.map { AndroidFactRoot($0.image) })
        occupied = try officialIDs(pools["SONG"])
        songMax = try pools["SONG"]["max"].integer
        assets = try sources.deviceAssets(modules: officialIDs(pools["MODULE"]), customs: officialIDs(pools["ITEM"]))
        scenes = try sources.deviceScenes()
        // 同名文件也分别计入实装路径。资源查找的优先级与这里的清单无关。
        paths = ordered.flatMap { $0.image.paths }
    }
}

func officialIDs(_ pool: JSON) throws -> Set<Int> {
    var result = Set(try pool["reserved"].items.map { try $0.integer })
    for range in try pool["occupied"].items {
        let ends = try range.items.map { try $0.integer }
        guard ends.count == 2, ends[0] <= ends[1] else { throw ModKitError("modkit.json 官方号段不合法") }
        result.formUnion(ends[0]...ends[1])
    }
    return result
}

// 镜像和 PJDIOS 原有的目录输入共用一套查找次序、素材登记与场景检查。
struct AndroidFactRoot {
    let paths: [String]
    let read: (String) throws -> Data
    let memberNames: (String) throws -> [String]

    init(_ image: AndroidRomImage) {
        paths = image.paths
        read = image.read
        memberNames = { path in
            try DeviceArchive.memberNames(size: image.size(path)) {
                try image.read(path, offset: $0, count: $1)
            }
        }
    }

    init(_ directory: URL) throws {
        paths = try inventory(directory.path)
        read = { try Data(contentsOf: directory.appendingPathComponent($0), options: .alwaysMapped) }
        memberNames = { [read] in try DeviceArchive(read($0)).names }
    }
}

struct AndroidFactSources {
    let files: [String: GameFile]
    let info: [() throws -> Data]
    let rom: (String) throws -> Data
    let preset: URL?

    init(_ main: AndroidRomImage, _ roots: [AndroidFactRoot]) {
        rom = main.read
        preset = nil
        (files, info) = gameFiles(roots)
    }

    init(_ inputs: MergeInputs) throws {
        let base = try AndroidFactRoot(inputs.rom)
        rom = base.read
        preset = inputs.preset
        (files, info) = try gameFiles([base] + inputs.dlc.values.map(AndroidFactRoot.init))
    }
}
