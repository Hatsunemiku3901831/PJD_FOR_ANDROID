import Foundation

extension MergeInputs {
    // 日版原表不包含 MOD。已装 DLC 的差异记录在底的镜像摘要和事实表里。
    func deviceProduct() throws -> Product {
        var product = try baseProduct(["preset": .string("jp")], bindings: [:], labels: [:])
        let origin: JSON = ["base": .string("jp"), "parent": .string(baseHash), "spriteSetBits": .int(13)]
        product.doc = try product.doc.merging(["extension": origin])
        return product
    }
}

extension SpriteDB {
    func wideSerialized() throws -> Data {
        try SpriteDB(groups, wideRows(rows)).serialized()
    }
}
