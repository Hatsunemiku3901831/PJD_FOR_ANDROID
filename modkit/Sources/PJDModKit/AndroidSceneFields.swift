import Foundation

// 补表按原歌的源槽号登记。只有入选谱才能把所属键带进压紧后的输出槽。
struct SceneSlots {
    private var selected = [String: [Int: Int]]()

    mutating func add(_ level: String, source: Int, output: Int) {
        selected[level, default: [:]][source] = output
    }

    func select(_ fields: SongFields) -> SongFields {
        var result = SongFields()
        for (key, value) in fields {
            if key.hasPrefix("difficulty.") {
                let parts = key.split(separator: ".", maxSplits: 3, omittingEmptySubsequences: false)
                guard parts.count == 4, let source = Int(parts[2]),
                      let slot = selected[String(parts[1])]?[source] else { continue }
                result["difficulty.\(parts[1]).\(slot).\(parts[3])"] = value
            } else {
                result[key] = value
            }
        }
        return result
    }
}

extension SceneKind {
    var label: String {
        switch self {
        case .stage: "舞台"
        case .motion: "动作"
        case .back: "背景图"
        case .auth3d: "舞台机关"
        case .aet: "特效"
        case .item: "手持道具"
        case .object: "手持物"
        }
    }
}

extension DevicePackFiles {
    // 未命中日版同名替换的独立包，也要说明这几类归档为什么没有成为场景。
    func bareSceneFile(_ key: String) -> Bool {
        guard key.hasSuffix(".farc") else { return false }
        let stem = String(key.dropLast(5).split(separator: "/").last ?? "")
        if key.hasPrefix("objset/stg") { return bareScene(.stage, stem) }
        if key.hasPrefix("2d/spr_edit_") { return bareScene(.back, stem) }
        if key.hasPrefix("objset/hand_") { return bareScene(.item, stem) }
        return false
    }

    func bareScene(_ kind: SceneKind, _ name: String) -> Bool {
        let stem = name.lowercased()
        switch kind {
        case .stage: return files["objset/\(stem).farc"] != nil && registrations["mod_stage_data.bin"] == nil
        case .back: return files["2d/\(stem).farc"] != nil && registrations["2d/mod_spr_db.bin"] == nil
        case .item: return files["objset/\(stem).farc"] != nil && registrations["mod_hand_item_data.txt"] == nil
        default: return false
        }
    }
}

private let sceneList = #/(.*\.auth_3d_list\.)(\d+|length)/#

// 缺失的机关及其帧号一起移出，保留下来的成员按原顺序压紧。
typealias SceneValue = (value: String, extra: Bool)

func compactSceneLists(_ fields: inout [String: SceneValue]) {
    var entries = [String: [Int]]()
    for key in fields.keys {
        if let m = key.wholeMatch(of: sceneList) {
            let prefix = String(m.1)
            if let i = Int(m.2) { entries[prefix, default: []].append(i) }
            else if entries[prefix] == nil { entries[prefix] = [] }
        }
    }
    for (prefix, indices) in entries {
        let frames = String(prefix.dropLast("list.".count)) + "frame_list."
        if fields[prefix + "length"]?.value == String(indices.count), indices.allSatisfy({ $0 < indices.count }) { continue }
        let kept = indices.sorted().map { (fields[prefix + String($0)]!, fields[frames + String($0)]) }
        let length = fields[prefix + "length"], frameCount = fields[frames + "length"]
        for key in fields.keys where key.hasPrefix(prefix) || key.hasPrefix(frames) { fields[key] = nil }
        if kept.isEmpty { continue }
        for (i, pair) in kept.enumerated() {
            fields[prefix + String(i)] = pair.0
            fields[frames + String(i)] = pair.1
        }
        fields[prefix + "length"] = (String(kept.count), length?.extra ?? kept[0].0.extra)
        if let frameCount { fields[frames + "length"] = (String(kept.count), frameCount.extra) }
    }
}
