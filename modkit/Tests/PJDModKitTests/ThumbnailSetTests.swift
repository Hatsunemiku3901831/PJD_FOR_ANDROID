import Foundation
import Testing
@testable import PJDModKit

struct ThumbnailSetTests {
    @Test func pages() throws {
        // 每首歌的序号占红、蓝各五位，另用绿色区分上下半张。
        func bands(_ i: Int) -> Data {
            func byte(_ n: Int) -> Int { n << 3 | n >> 2 }
            let color = 0xff000000 | byte(i & 31) | byte(i >> 5) << 16
            let upper = Array(repeating: color, count: 4096)
            return Data.words(upper + Array(repeating: color | 0xff00, count: 4096))
        }
        let slots = Array(1...998) + [3388, 15061]
        let art: [CoverInput] = try slots.enumerated().map { i, slot in
            (slot, slot, Data(), try thumbnailArchive(bands(i), String(format: "%03d", slot)))
        }
        var refs = [String: Int](), checks = 0
        let set = try independentTiles(art, groupID: 4591, index: 4100, add: { refs[$0] = $1 }) { checks += 1 }
        #expect(set.group.id == 4591 && set.group.index == 4100 && refs.count == 1005)
        #expect(try checkIndependentTiles(set.archive, slots: slots, group: set.group, refs: refs) == 5)
        let album = try Artwork(set.archive)
        #expect(album.sprites.count == 1000 && album.textures.count == 5)
        #expect(album.textures.allSatisfy { $0.levels[0].format == 9 && $0.levels[0].size == 2097152 })
        for (i, slot) in slots.enumerated() {
            let key = String(format: "%03d", slot)
            let bounds = album.sprites[i].bounds
            #expect(bounds.texture == i/225 && bounds.x == Double(i%15*132+2))
            #expect(bounds.y == Double(i%225/15*68+2))
            #expect(try album.decode(key).2 == bands(i))
        }
        #expect(checks == 1000)
        let again = try independentTiles(art, groupID: 4591, index: 4100, add: { _, _ in }) {}
        #expect(set.archive == again.archive)
        #expect(throws: ModKitError.self) {
            try independentTiles(art, groupID: 4591, index: 4100, add: { _, _ in }) { throw ModKitError("停止合图") }
        }
    }
}
