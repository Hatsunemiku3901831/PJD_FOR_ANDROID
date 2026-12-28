import Foundation

// 依照当前方案里的包顺序，取转换结果里最终生效的曲号和菜单名。
struct FontSource {
    let slots: [Int]
    let names: [Glyphs]
}

extension FontSource {
    init(_ pack: JSON, root: URL) throws {
        slots = try pack["songs"].items.compactMap { row in
            try row["status"].text == "ok" ? row["slot"].integer : nil
        }
        if pack.get("parts")?.get("costumes") != nil {
            let id = try pack["id"].text
            let file = root.appendingPathComponent("ready/costumes/" + id + "/part.json")
            names = try JSON.read(file.path)["names"].items.map { try Glyphs($0.items[2].text.unicodeScalars) }
        } else {
            names = []
        }
    }
}
