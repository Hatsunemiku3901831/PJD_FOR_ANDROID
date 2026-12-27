import Foundation

// mods.json 保存全库唯一的一组方案。复制、改名和切换只改变选择，不复制包或改写应用结果。
package struct AndroidPlans {
    private struct Plan {
        var name: String
        var order: [String]
        var disabled: Set<String>

        var doc: JSON {
            ["name": .string(name), "order": .strings(order),
             "disabled": .strings(disabled.sorted { $0.utf8.lexicographicallyPrecedes($1.utf8) })]
        }
    }

    private var rows: [Plan]
    private var active: Int
    let source: JSON?

    var current: String { rows[active].name }
    var order: [String] { rows[active].order }
    var disabled: Set<String> { rows[active].disabled }
    var plans: JSON { .array(rows.map(\.doc)) }
    var doc: JSON { ["format": .string("pjdfa-plans/1"), "current": .string(current), "plans": plans] }

    init(_ input: JSON?, ids: [String]) throws {
        source = input
        let doc: JSON = input ?? ["disabled": .strings([])]
        let all = Set(ids)
        switch try doc.get("format")?.text {
        case nil, "pjdios-device-mods/1":
            // 旧库允许只写 disabled，旧排序只包含部分包，已离库的项不生效。
            let order = try (doc.get("order")?.strings ?? []).filter(all.contains)
            let known = Set(order)
            try require(order.count == known.count, "旧方案的包次序重复")
            let disabled = try Set(doc["disabled"].strings).intersection(all)
            rows = [Plan(name: "默认", order: order + ids.filter { !known.contains($0) }, disabled: disabled)]
            active = 0
        case "pjdfa-plans/1":
            var names = Set<String>()
            rows = try doc["plans"].items.map { row in
                let name = try row["name"].text
                try Self.checkName(name, used: names)
                names.insert(name)
                let order = try row["order"].strings, disabled = try row["disabled"].strings
                let listed = Set(order), off = Set(disabled)
                try require(order.count == listed.count && listed.isSubset(of: all), "方案《\(name)》的包次序有误")
                try require(disabled.count == off.count && off.isSubset(of: listed), "方案《\(name)》的开关有误")
                let missing = ids.filter { !listed.contains($0) }
                return Plan(name: name, order: order + missing, disabled: off.union(missing))
            }
            active = 0
            try select(doc["current"].text)
        default:
            throw ModKitError("未知的方案格式")
        }
    }

    mutating func set(disabled: Set<String>, order: [String]) throws {
        let all = Set(self.order)
        try require(order.count == all.count && Set(order) == all, "排序要正好包含全部包")
        try require(disabled.isSubset(of: all), "库里没有这个包")
        rows[active].order = order
        rows[active].disabled = disabled
    }

    // U02 的整包替换不能改变任何一份方案，R07 只影响第一次加入时的当前方案。
    mutating func add(_ id: String, enabled: Bool) {
        guard !order.contains(id) else { return }
        for i in rows.indices {
            rows[i].order.append(id)
            if i != active || !enabled { rows[i].disabled.insert(id) }
        }
    }

    mutating func remove(_ id: String) {
        for i in rows.indices {
            rows[i].order.removeAll { $0 == id }
            rows[i].disabled.remove(id)
        }
    }

    package mutating func copy(_ name: String) throws {
        try Self.checkName(name, used: Set(rows.map(\.name)))
        rows.append(Plan(name: name, order: order, disabled: disabled))
        active = rows.count - 1
    }

    package mutating func rename(_ name: String, to newName: String) throws {
        let i = try index(name)
        guard name != newName else { return }
        try Self.checkName(newName, used: Set(rows.map(\.name)))
        rows[i].name = newName
    }

    package mutating func delete(_ name: String) throws {
        let i = try index(name)
        try require(rows.count > 1, "至少保留一套方案")
        rows.remove(at: i)
        if i == active { active = 0 }
        else if i < active { active -= 1 }
    }

    package mutating func select(_ name: String) throws {
        active = try index(name)
    }

    private func index(_ name: String) throws -> Int {
        guard let i = rows.firstIndex(where: { $0.name == name }) else { throw ModKitError("找不到方案《\(name)》") }
        return i
    }

    private static func checkName(_ name: String, used: Set<String>) throws {
        try require(!name.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty, "方案名不能为空")
        try require(!used.contains(name), "已有同名方案《\(name)》")
    }
}
