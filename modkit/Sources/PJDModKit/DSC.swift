import Foundation

private let dsc = try! tables["dsc"]
let argumentCounts = try! dsc["_ARGC"].items.map { try $0.integer }
private let headers = Set(try! dsc["_HEADERS"].items.map { try $0.integer }).union([0x12020220])
private let buttons = Set(try! dsc["_BUTTONS"].items.map { try $0.integer })
private let movieCommands = Set(try! dsc["_MOVIE_COMMANDS"].items.map { try $0.integer })
let geometryNotice = try! dsc["NOTICE"].text
private let flightNotice = "TARGET_FLYING_TIME outside observed range"
private let movieNotice = "missing or ambiguous movie playback"

package struct DSCReport {
    package let header: Int
    package let declaredFormat: Int?
    package let targets: Int
    package let end: Int
    package let music: Int
    package let movies: [Int]
    package let lyrics: [Int]
    package var counts: [Int: Int]
    package let review: [String]
    package var approved: [String] = []
    var notices: [String] = []
    var unsupportedTarget: String?
    var lyricEvents = [LyricEvent]()
}

package func inspectDSC(_ data: Data, _ declared: Int? = nil, source: String = "<dsc>",
                        movieOnly: Bool = false, still: Bool = false) throws -> DSCReport {
    if data.count > 180000 { throw ModKitError("\(source) +0x2bf20: 这张谱超过 180000 字节，没有收下") }
    guard data.count >= 8, data.count % 4 == 0 else {
        throw ModKitError("\(source) +0x\(String(data.count, radix: 16)): 这张谱读不完整，没有收下")
    }
    let words = data.withUnsafeBytes { buffer in
        stride(from: 0, to: buffer.count, by: 4).map { i in
            Int(Int32(littleEndian: buffer.loadUnaligned(fromByteOffset: i, as: Int32.self)))
        }
    }
    let header = Int(UInt32(truncatingIfNeeded: words[0]))
    var review = [String](), flagged = Set<String>(), counts = [Int: Int]()
    var lyrics = Set<Int>(), movies = [Int](), lyricEvents = [LyricEvent]()
    var tick = 0, peak = 0, music: Int?, end: Int?, i = 0
    var retreat: Int?, visual = false, notices = [String](), unsupportedTarget: String?

    func location(_ index: Int) -> String { "\(source) +0x\(String(index * 4, radix: 16))" }
    func flag(_ reason: String, _ notice: String? = nil) {
        if flagged.insert(reason).inserted {
            review.append("\(location(i)): \(reason)")
            if let notice { notices.append("\(location(i))：\(notice)") }
        }
    }
    func hex(_ n: Int) -> String {
        let digits = String(n.magnitude, radix: 16), prefix = n < 0 ? "-0x" : "0x"
        return prefix + String(repeating: "0", count: max(0, 10 - prefix.count - digits.count)) + digits
    }

    if !headers.contains(header) { throw ModKitError("\(location(0)): 不认识谱头 \(hex(header))，没有收下") }
    if header == 0x12020220 { notices.append("已识别旧格式谱面") }
    if let declared, declared != header { flag("script_format \(hex(declared)) differs from header \(hex(header))") }
    i = 1
    while i < words.count {
        let op = words[i]
        guard argumentCounts.indices.contains(op) else { throw ModKitError("\(location(i)): 这张谱读不完整，没有收下（未知指令 \(op)）") }
        let after = i + 1 + argumentCounts[op]
        guard after <= words.count else { throw ModKitError("\(location(i)): 这张谱读不完整，没有收下（指令 \(op) 参数不足）") }
        if movieOnly && !movieCommands.contains(op) { flag("opcode \(op) outside supported movie subset") }
        counts[op, default: 0] += 1
        // T06–T09。回退段直到恢复到先前最高时刻才结束，连续多条 TIME 仍算同一段。
        if let retreat, op != 1 {
            if gameplay.contains(op) {
                throw ModKitError("\(location(retreat)): 这张谱的音符或歌词时间倒退，没有收下")
            }
            visual = true
        }
        if op == 0 {
            guard after == words.count else { throw ModKitError("\(location(after)): 这张谱读不完整，没有收下（结束后仍有数据）") }
            break
        }
        switch op {
        case 1:
            tick = words[i + 1]
            if tick < 0 { throw ModKitError("\(location(i)): 这张谱的时间有负数，没有收下") }
            if tick < peak {
                if retreat == nil { retreat = i }
            } else {
                if retreat != nil {
                    let note = visual ? "只有画面时间回退，保留原谱" : "空段时间回退，保留原谱"
                    if !notices.contains(note) { notices.append(note) }
                    retreat = nil
                    visual = false
                }
                peak = tick
            }
        case 6:
            let button = words[i+1], x = words[i+2], y = words[i+3], angle = words[i+4]
            let distance = words[i+5], speed = words[i+6], curve = words[i+7]
            if !buttons.contains(button) {
                flag("unobserved TARGET type \(button)")
                if unsupportedTarget == nil { unsupportedTarget = location(i) }
            }
            if !(24000...456000 ~= x && 36000...224000 ~= y && -1090000...1257000 ~= angle
                 && 150000...720000 ~= distance && (0...2500 ~= speed || speed == 220000) && -4...4 ~= curve) {
                flag(geometryNotice, "音符位置或轨迹超出常见范围，保留原谱")
            }
            if counts[58] == nil || end != nil {
                flag("TARGET without initial flying time or after PV_END", "音符在飞行时间声明前或曲终后，保留原谱")
            }
        case 24:
            let lyric = words[i+1], color = words[i+2]
            lyricEvents.append(LyricEvent(tick: tick, offset: (i + 1) * 4, id: lyric))
            if lyric > 0 { lyrics.insert(lyric) }
            if lyric < -1 || color & 0xff000000 != 0xff000000 { flag("unobserved LYRIC index or color", "歌词编号或颜色不常见，保留原谱") }
        case 25: music = tick
        case 32: end = tick
        case 58 where !(330...4000).contains(words[i+1]): flag(flightNotice, "音符飞行时间超出常见范围，保留原谱")
        case 65 where words[i+1] != 0: flag("non-default PV_BRANCH_MODE", "分支模式不是默认值，保留原谱")
        case 67 where words[i+1] == 1: movies.append(tick)
        default: break
        }
        if movieOnly {
            if op == 4 && (words[i+1] != 0 || words[i+2] != 0) { flag("unexpected MIKU_DISP") }
            if [14,67,68].contains(op) && words[i+1] != 1 { flag("unsupported movie parameter for opcode \(op)") }
        }
        i = after
    }
    guard i < words.count else { throw ModKitError("\(location(i)): 这张谱缺结束指令，没有收下") }
    guard counts[25] == 1, counts[32] == 1, counts[1] != nil, let music, let end, music < end else {
        throw ModKitError("\(location(i)): 这张谱的开始或结束缺失、不唯一或时刻不对，没有收下")
    }
    if counts[6] == nil { flag("no TARGET instructions") }
    if movieOnly && !still && (movies.count != 1 || counts[68] == nil || movies[0] >= end) { flag(movieNotice) }
    return DSCReport(header: header, declaredFormat: declared, targets: counts[6] ?? 0, end: end, music: music,
                     movies: movies, lyrics: lyrics.sorted(), counts: counts, review: review, notices: notices,
                     unsupportedTarget: unsupportedTarget, lyricEvents: lyricEvents)
}

private let revisions = try! dsc["_REVISED"].fields

// 从原谱形成清单，转制时 reviseCharts 再核对实际修订的字节。
func sourceRevision(_ raw: String) -> String {
    revisions[raw] ?? raw
}
private let doubleEnd = Set(try! dsc["_DOUBLE_END"].items.map { try $0.text })

// T05、T12。两类已核原件只按原始摘要确认。双结束谱不改身份，3358 使用核过的修尾版本。
func chartView(_ data: Data, digest: String) throws -> Data {
    if doubleEnd.contains(digest) { return data.dropLast(8) + data.suffix(4) }
    guard let expected = revisions[digest] else { return data }
    let revised = data.dropLast(324) + data.suffix(4)
    try require(sha256(revised) == expected, "修尾后的谱面摘要不同")
    return revised
}

package func inspectImport(_ data: Data, _ declared: Int, source: String) throws -> DSCReport {
    let revision = sha256(data)
    let view = try chartView(data, digest: revision)
    var info = try inspectDSC(view, declared, source: source, movieOnly: true)
    // T11。超出观察范围只报告，已选谱的复查也不得按包名或旧摘要排除这些谱。
    let doubled = doubleEnd.contains(revision)
    if doubled { info.counts[32] = 2 }
    info.approved = info.review.filter {
        $0.hasSuffix(": " + geometryNotice) || $0.hasSuffix(": " + flightNotice) ||
            (doubled && $0.hasSuffix(": " + movieNotice))
    }
    return info
}

package func reviseCharts(_ files: inout [String: URL], folder: URL) throws -> [JSON] {
    var changes = [JSON]()
    for (ref, path) in files.sorted(by: { $0.key.utf8.lexicographicallyPrecedes($1.key.utf8) }) where ref.hasSuffix(".dsc") {
        let data = try Data(contentsOf: path)
        let original = sha256(data)
        guard let expected = revisions[original] else { continue }
        let revised = try chartView(data, digest: original)
        let revision = expected
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        let target = folder.appendingPathComponent(revision + ".dsc")
        try revised.write(to: target)
        files[ref] = target
        changes.append([
            "ref": .string(ref), "originalSha256": .string(original), "revisedSha256": .string(revision),
            "pv": .int(3358), "endTicks": .int(15290322), "offset": .int(data.count - 324),
            "removedBytes": .int(320), "removedTimes": .int(8), "removedTargetsAfterEnd": .int(8),
        ])
    }
    return changes
}
