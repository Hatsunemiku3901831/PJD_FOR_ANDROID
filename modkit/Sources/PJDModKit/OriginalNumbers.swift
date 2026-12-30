// 只处理已按优先级入选的歌曲。先留出原号，再用空闲的旧登记和从大到小的空号。
func originalNumbers(_ songs: [(id: String, original: Int)], reserved: Set<Int>, maximum: Int,
                     previous: [String: Int]) -> (assigned: [String: Int], ledger: [String: Int]) {
    var used = reserved, assigned = [String: Int]()
    for song in songs where song.original <= maximum && used.insert(song.original).inserted {
        assigned[song.id] = song.original
    }
    var ledger = previous.filter { id, slot in
        assigned[id] == nil && slot <= maximum && !used.contains(slot)
    }
    used.formUnion(ledger.values)
    var next = maximum
    for song in songs where assigned[song.id] == nil {
        if let slot = ledger[song.id] {
            assigned[song.id] = slot
            continue
        }
        while next > 0 && used.contains(next) { next -= 1 }
        if next == 0 { continue }
        assigned[song.id] = next
        ledger[song.id] = next
        next -= 1
    }
    return (assigned, ledger)
}
