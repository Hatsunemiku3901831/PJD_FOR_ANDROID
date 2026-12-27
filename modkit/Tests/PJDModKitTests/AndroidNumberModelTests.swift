import Testing
@testable import PJDModKit

// T14、T15 的小模型以三个实体槽为状态。每次给新歌选择代价最低的槽，
// 已入选的主人不可被换走。模型不读内核登记，也不借用内核的排序、回收或筛选。
private struct Shelf {
    struct Song: Equatable {
        let pack: String
        let original: Int
        var id: String { "\(pack)-\(original)" }
    }

    var order = ["a", "b"]
    var enabled: [String: Bool]
    private let tracks = ["a": [2, 12], "b": [3, 5, 10]]
    private var clock = 0
    private var owners = [Int: Song]()
    private var ages = [Int: Int]()

    init(_ first: String, _ a: Bool, _ b: Bool) {
        if first == "b" { order.reverse() }
        enabled = ["a": a, "b": b]
    }

    var candidates: [Song] {
        order.filter { enabled[$0] == true }.flatMap { pack in
            tracks[pack]!.map { Song(pack: pack, original: $0) }
        }
    }

    mutating func assign() -> [String: Int] {
        let selected = candidates.prefix(3)
        var result = [String: Int]()
        for song in selected {
            if let old = owners.first(where: { $0.value == song }) {
                result[song.id] = old.key
                continue
            }
            var best = (3, 0), chosen = 0
            for slot in [985, 983, 984] {
                let cost: (Int, Int)
                if let owner = owners[slot] {
                    if selected.contains(owner) { continue }
                    cost = (enabled[owner.pack] == nil ? 1 : 2, ages[slot]!)
                } else {
                    cost = (0, [985: 0, 983: 1, 984: 2][slot]!)
                }
                if cost < best { best = cost; chosen = slot }
            }
            clock += 1
            owners[chosen] = song
            ages[chosen] = clock
            result[song.id] = chosen
        }
        return result
    }

    var registration: [Int: String] { owners.mapValues(\.id) }

    var transitions: [(String, Shelf)] {
        var states = [(String, Shelf)]()
        for pack in order {
            if let on = enabled[pack] {
                var toggle = self
                toggle.enabled[pack] = !on
                states.append(("开关 \(pack)", toggle))
                var remove = self
                remove.enabled[pack] = nil
                states.append(("删除 \(pack)", remove))
            } else {
                var restore = self
                restore.enabled[pack] = true
                states.append(("重导 \(pack)", restore))
            }
        }
        if enabled.count == 2 {
            var swap = self
            swap.order.reverse()
            states.append(("换序", swap))
        }
        return states
    }
}

struct AndroidNumberModelTests {
    @Test func threeSteps() throws {
        var count = 0
        for first in ["a", "b"] {
            for a in [true, false] {
                for b in [true, false] {
                    let start = Shelf(first, a, b)
                    count += try visit(start, AndroidLedger(), 3, "首包 \(first)，启用 \(a)/\(b)")
                }
            }
        }
        // 两包在库时 5 个后继，单包时 3 个，空库时 2 个。8 个初态各有 83 条完整路径。
        #expect(count == 664)
    }

    private func visit(_ state: Shelf, _ previous: AndroidLedger, _ remaining: Int, _ path: String) throws -> Int {
        var model = state, book = previous
        let expected = model.assign()
        let tracks = state.candidates.map { AndroidNumber(id: $0.id, pack: $0.pack, original: $0.original) }
        let result = try book.assign(.song, order: [985, 983, 984], candidates: tracks, installed: Set(state.enabled.keys))
        try #require(result.assigned == expected, "\(path)")
        try #require(result.deferred == state.candidates.dropFirst(3).map(\.id), "\(path)")
        let held = try book.songs.map { (try $0["slot"].integer, try $0["id"].text) }
        try #require(held.count == model.registration.count, "\(path)")
        try #require(Set(held.map(\.0)).count == held.count, "\(path)")
        try #require(held.allSatisfy { model.registration[$0.0] == $0.1 }, "\(path)")
        if remaining == 0 { return 1 }
        var count = 0
        for (operation, next) in model.transitions {
            count += try visit(next, book, remaining - 1, "\(path) → \(operation)")
        }
        return count
    }
}
