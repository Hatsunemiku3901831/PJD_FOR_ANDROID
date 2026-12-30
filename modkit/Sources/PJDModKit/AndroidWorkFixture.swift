#if DEBUG
import Foundation

// 只认 DeviceFixture 导出的这份自制底。核原始清单的摘要，再逐项核文件内容。
func androidWorkFixture(_ tables: DeviceBase) throws -> DeviceCatalog? {
    guard try tables.doc.get("kit")?.text == "fixture" else { return nil }
    let base = tables.files.deletingLastPathComponent().appendingPathComponent("base.json")
    let expected = "35ef63acc2d796cd858d772275bc3d0aa90ddeadf0a39dd7097e2c204fe49547"
    try require(digest(base.path) == expected && tables.doc["files"].matches(payloadFiles(tables.files.path)),
                "自制测试底的内容不符")
    let font = try ChineseFont(farcUnpack(Data(contentsOf: tables.inputs.font)).1)
    let hash = try tables.doc["files"]["rom/" + spriteSource]["sha256"].text
    let sprites = SharedSprites(databaseHash: hash, archiveHash: "", atlasHash: "")
    return try DeviceCatalog(tables, font: font, sprites: sprites)
}
#endif
