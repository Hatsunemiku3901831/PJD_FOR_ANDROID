import Foundation

// 只记录已通过选谱检查的指令。offset 指向编号本身，颜色和时点不参加写回。
struct LyricEvent {
    let tick: Int, offset: Int, id: Int
}

func remapLyrics(_ data: Data, using changes: [Int: Int]) -> Data {
    var result = data
    for (offset, number) in changes { result.put(offset, [number]) }
    return result
}

// L01–L09。各档共用一张表，顺序相同时按档、原槽和指令顺序决定先后。
struct SongLyrics {
    private(set) var notes = [String]()
    private var numbers = [Int: Int]()
    private(set) var missing = 0, invalid = 0, excess = 0

    init(_ fields: inout SongFields, tracks: [[LyricEvent]]) {
        var lines = [Int: [String: Data]]()
        for key in fields.keys where key.hasPrefix("lyric") {
            guard let m = key.wholeMatch(of: #/(lyric(?:_en|_cn|_ro)?)\.([0-9]+)/#),
                  let number = Int(m.2) else { continue }
            var text = fields.removeValue(forKey: key)!
            while text.last == " " || text.last == "\t" { text.removeLast() }
            lines[number, default: [:]][String(m.1)] = Data(text.utf8)
        }
        let sorted = tracks.flatMap { $0 }.sorted { $0.tick < $1.tick }
        var seen = Set<Int>()
        let order = sorted.map(\.id).filter { $0 >= 0 && seen.insert($0).inserted }
        var bodies = [Int: [String: Data]](), overlong = 0
        for n in order {
            numbers[n] = 0
            guard let line = lines[n], let main = line["lyric"], !main.isEmpty else { continue }
            if main.count > 255 || main.contains(0) {
                invalid += 1
                if main.count > 255 { overlong += 1 }
                continue
            }
            bodies[n] = line.filter { $0.value.count <= 255 && !$0.value.contains(0) }
        }
        // 只在每一张引用它的谱上都处于正文之后，才是无提示的尾部清屏。
        var gaps = Set<Int>()
        for track in tracks {
            let last = track.lastIndex { bodies[$0.id] != nil } ?? track.count
            for event in track.prefix(last) where event.id > 0 && lines[event.id]?["lyric"] == nil {
                gaps.insert(event.id)
            }
        }
        missing = gaps.count
        let merge = bodies.count > 149 || bodies.keys.contains { $0 > 149 }
        let free = (1...149).first { bodies[$0] == nil }
        var groups = [[String: Data]: Int]()
        for n in order {
            guard let line = bodies[n] else { continue }
            let number: Int
            if merge {
                if let existing = groups[line] {
                    numbers[n] = existing
                    continue
                }
                number = groups.count < 149 ? groups.count + 1 : 0
                groups[line] = number
                if number == 0 { excess += 1; continue }
            } else {
                number = n == 0 ? free! : n
            }
            numbers[n] = number
            Self.write(line, at: number, to: &fields)
        }
        // 无需压号时保留原表中未引用的合法正文，不挤占源 000 的新位置。
        if !merge {
            for (n, line) in lines where (1...149).contains(n) && !seen.contains(n)
                && !(bodies[0] != nil && free == n) {
                Self.write(line.filter { $0.value.count <= 255 && !$0.value.contains(0) }, at: n, to: &fields)
            }
        }
        if overlong > 0 { notes.append("有 \(overlong) 句歌词过长，已留空") }
        if invalid > overlong { notes.append("有 \(invalid - overlong) 句歌词编码不对或含零字节，已留空") }
        if missing > 0 { notes.append("有 \(missing) 句歌词包里没有字，显示成空的") }
        if excess > 0 { notes.append("有 \(excess) 句歌词放不下，已留空") }
        if merge { notes.append("重复歌词合并后用了 \(min(groups.count, 149)) 个正文号") }
        if bodies[0] != nil { notes.append("已调整歌词编号，时刻不变") }
        if needsLongLyrics(fields) { notes.append("已使用内置长歌词") }
    }

    func changes(_ events: [LyricEvent]) -> [Int: Int] {
        var result = [Int: Int]()
        for event in events {
            let number = event.id == -1 ? 0 : numbers[event.id] ?? event.id
            if number != event.id { result[event.offset] = number }
        }
        return result
    }

    private static func write(_ line: [String: Data], at number: Int, to fields: inout SongFields) {
        let suffix = String(format: ".%03d", number)
        for (key, value) in line { fields[key + suffix] = String(decoding: value, as: UTF8.self) }
    }
}
