import Foundation

// P28。索引的行号是局部下标。两个同名动作可以有不同的引用，不能按名字合成一行。
struct SkinIndex {
    static let path = "skin_param/mod_sp_skp_db.txt"
    private struct Link {
        let object: String, archive: String
    }
    private var rows = [(group: String, name: String, links: [Link])]()
    private(set) var assigned = Set<String>()

    init(_ pack: DevicePackFiles, meshes: Set<String>, notes: inout [String]) throws {
        var seen = Set<String>(), valid = Set<String>()
        for file in pack.registrations[Self.path] ?? [] {
            assigned.insert(Self.path)
            let data = try Data(contentsOf: file)
            let fields: SongFields
            do { fields = try looseProperties(data) }
            catch {
                notes.append("\(Self.path)：\(importReason(error))")
                continue
            }
            let total = fields["farc_list.length"].flatMap(Int.init) ?? 0
            var paths = [Int: String]()
            for (key, filename) in fields where key.hasPrefix("farc_list.") {
                guard let i = Int(key.dropFirst(10)), i >= 0, i < total else { continue }
                let path = "skin_param/" + filename.lowercased()
                if pack.files[path] == nil {
                    notes.append("缺少皮肤参数文件 \(filename)")
                } else if filename.lowercased().hasSuffix(".farc") {
                    paths[i] = path
                }
            }
            guard !meshes.isEmpty else { continue }
            for group in ["motion", "pv"] {
                let count = fields[group + ".length"].flatMap(Int.init) ?? 0
                let records = propertyGroup(fields, group)
                if count != records.count { notes.append("\(Self.path) 的 \(group).length 与条目数不同") }
                for (i, row) in records.sorted(by: { $0.key < $1.key }) {
                    let parts = propertyGroup(row, "skp")
                    guard i < count, let name = row["name"], !name.isEmpty,
                          row["skp.length"].flatMap(Int.init) == parts.count,
                          parts.keys.allSatisfy({ $0 < parts.count }) else {
                        notes.append("\(Self.path) 的 \(group).\(i) 引用不完整")
                        continue
                    }
                    var links = [Link]()
                    for (j, ref) in parts.sorted(by: { $0.key < $1.key }) {
                        guard let object = ref["obj"], let slot = ref["farc"].flatMap(Int.init), slot >= 0, slot < total else {
                            notes.append("\(Self.path) 的 \(group).\(i).skp.\(j) 引用不完整")
                            continue
                        }
                        guard meshes.contains(object.uppercased()), let path = paths[slot] else { continue }
                        assigned.insert(path)
                        if seen.insert(path).inserted {
                            do {
                                let archive = try DeviceArchive(pack.read(path))
                                try require(!archive.names.isEmpty, "归档不完整")
                                valid.insert(path)
                            } catch {
                                try AndroidWork.propagate(error)
                                notes.append("\(path)：\(importReason(error))")
                            }
                        }
                        if valid.contains(path) { links.append(Link(object: object, archive: path)) }
                    }
                    if !links.isEmpty { rows.append((group, name, links)) }
                }
            }
        }
    }

    func write(_ pack: DevicePackFiles, meshes: Set<Data>, names: SongFields, slots: [Int: Int],
               start: Int, output: inout DeviceOutput) throws -> JSON {
        var files = [String: String](), selected = [JSON]()
        for row in rows {
            var target = row.name
            if row.group == "pv" {
                guard let match = target.wholeMatch(of: #/PV([0-9]+)/#), let pv = Int(match.1),
                      let slot = slots[pv] else { continue }
                target = String(format: "PV%03d", slot)
            }
            var parts = [JSON]()
            for ref in row.links where meshes.contains(Data(ref.object.lowercased().utf8)) {
                var filename = files[ref.archive]
                if filename == nil {
                    let name = "pjd_skp_\(start)_\(files.count).farc"
                    try output.copy("skin_param/" + name, from: pack.files[ref.archive]!.url)
                    files[ref.archive] = name
                    filename = name
                }
                let label = names[ref.object.uppercased()] ?? ref.object
                parts.append(["obj": .string(label), "file": .string(filename!)])
            }
            if !parts.isEmpty {
                selected.append(["group": .string(row.group), "name": .string(target), "parts": .array(parts)])
            }
        }
        return .array(selected)
    }

    static func table(_ parts: [JSON]) throws -> Data? {
        var sources = [String: Int](), counts = ["motion": 0, "pv": 0], fields = SongFields()
        for part in parts {
            for row in try part.get("skin")?.items ?? [] {
                let group = try row["group"].text, key = "\(group).\(counts[group]!)"
                counts[group]! += 1
                fields[key + ".name"] = try row["name"].text
                let entries = try row["parts"].items
                fields[key + ".skp.length"] = String(entries.count)
                for (i, entry) in entries.enumerated() {
                    let file = try entry["file"].text
                    if sources[file] == nil {
                        fields["farc_list.\(sources.count)"] = file
                        sources[file] = sources.count
                    }
                    fields["\(key).skp.\(i).farc"] = String(sources[file]!)
                    fields["\(key).skp.\(i).obj"] = try entry["obj"].text
                }
            }
        }
        guard !sources.isEmpty else { return nil }
        for (group, count) in counts { fields[group + ".length"] = String(count) }
        fields["farc_list.length"] = String(sources.count)
        return propertyData(fields)
    }
}
