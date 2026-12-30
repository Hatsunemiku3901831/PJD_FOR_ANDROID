// swift-tools-version: 6.0
import PackageDescription

// 设备操作沿用上游的文件位置。试验命令只编入命令行。
let kitSources = ["AndroidKit.swift", "DeviceCommands.swift", "DeviceLibraryCommands.swift",
                  "DeviceOverlayCommands.swift", "DeviceResourceCommands.swift", "DeviceCostumeCommands.swift"]

let cliSources = ["main.swift", "CatalogCommands.swift", "ChartCommands.swift", "ArtCommands.swift",
                  "MediaCommands.swift", "SongCommands.swift", "MergeCommands.swift", "PresetCommands.swift"]

let package = Package(
    name: "PJDModKit",
    platforms: [.macOS(.v14), .iOS(.v17)],
    products: [
        .library(name: "PJDModKit", targets: ["PJDModKit"]),
        .library(name: "PJDKit", type: .dynamic, targets: ["PJDKit"]),
        .library(name: "PJDFProbe", type: .dynamic, targets: ["PJDFProbe"]),
        .executable(name: "pjdmod", targets: ["pjdmod"]),
    ],
    targets: [
        .systemLibrary(name: "zlib"),
        .target(name: "CThumbnail"),
        .target(name: "CAES"),
        .target(name: "CDigest", dependencies: ["CLzma"],
                cSettings: [.define("HAVE_CONFIG_H"), .headerSearchPath("../../Vendor/CLzma"),
                            .headerSearchPath("../../Vendor/CLzma/base"), .headerSearchPath("../../Vendor/CLzma/common"),
                            .headerSearchPath("../../Vendor/CLzma/check")]),
        .target(name: "TOMLDecoder", path: "Vendor/TOMLDecoder", exclude: ["LICENSE.md"]),
        .target(name: "CVorbis", path: "Vendor/stb_vorbis", sources: ["Vorbis.c"]),
        .target(name: "CLzma", path: "Vendor/CLzma", exclude: ["COPYING", "COPYING.0BSD"], publicHeadersPath: "api",
                cSettings: [.define("HAVE_CONFIG_H"), .headerSearchPath("."), .headerSearchPath("base"),
                            .headerSearchPath("common"), .headerSearchPath("check"), .headerSearchPath("delta"),
                            .headerSearchPath("lz"), .headerSearchPath("lzma"), .headerSearchPath("rangecoder"),
                            .headerSearchPath("simple")]),
        .target(name: "CArchive", dependencies: ["CLzma"], path: "Vendor/CArchive", exclude: ["COPYING"],
                cSettings: [.define("HAVE_CONFIG_H")], linkerSettings: [.linkedLibrary("z")]),
        .target(name: "PJDModKit", dependencies: ["TOMLDecoder", "CVorbis", "CArchive", "CDigest", "CThumbnail", "CAES", "zlib"]),
        .target(name: "PJDFCases", dependencies: ["PJDModKit"], path: "Tests/device/Cases"),
        .target(name: "PJDFProbe", dependencies: ["PJDFCases", "PJDModKit"], path: "Tests/device/Probe"),
        .target(name: "CKitSupport"),
        .target(name: "PJDKit", dependencies: ["PJDModKit", "CKitSupport"],
                path: "Sources/pjdmod", exclude: cliSources),
        .executableTarget(name: "pjdmod", dependencies: ["PJDModKit", "zlib", "PJDFCases", "PJDKit"],
                          exclude: kitSources),
        .testTarget(name: "PJDModKitTests", dependencies: ["PJDModKit", "PJDKit"], exclude: ["DeviceInboxTests.swift"]),
    ],
    swiftLanguageModes: [.v5]
)
