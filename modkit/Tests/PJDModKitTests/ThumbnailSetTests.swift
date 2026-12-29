import Foundation
import Testing
@testable import PJDModKit

struct ThumbnailSetTests {
    @Test func pages() throws {
        let bands = Data.words(Array(repeating: 0xff0000ff, count: 4096) + Array(repeating: 0xffff0000, count: 4096))
        var pixels = Data(count: 132 * 68 * 4)
        for y in 0..<64 {
            let start = ((65-y) * 132 + 2) * 4
            pixels.replaceSubrange(start..<(start+512), with: bands[512*y..<(512*y+512)])
        }
        let raw = spriteData([("T", texture(132, 68, 2, pixels))], [("007", rectangle(0, 2, 2, 128, 64, 132, 68))])
        let tile = try farcPack("spr_sel_pvtmb.bin", raw)
        var refs = [String: Int]()
        var checks = 0
        let art: [CoverInput] = (1...729).map { (7, $0, Data(), tile) }
        let set = try independentTiles(art, groupID: 4591, index: 4100, add: { refs[$0] = $1 }) { checks += 1 }
        #expect(set.group.id == 4591 && set.group.index == 4100 && refs.count == 733)
        #expect(try checkIndependentTiles(set.archive, slots: art.map(\.target), group: set.group, refs: refs) == 4)
        let album = try Artwork(set.archive)
        #expect(album.sprites.count == 729 && album.textures.count == 4)
        #expect(album.textures.allSatisfy { $0.levels[0].format == 9 && $0.levels[0].size == 2097152 })
        for slot in [1, 225, 226, 450, 451, 675, 676, 729] {
            let key = String(format: "%03d", slot)
            let bounds = album.sprites[slot-1].bounds
            #expect(bounds.texture == (slot-1)/225 && bounds.x == Double((slot-1)%15*132+2))
            #expect(bounds.y == Double((slot-1)%225/15*68+2))
            #expect(try album.decode(key).2 == bands)
        }
        #expect(checks == 729)
        #expect(throws: ModKitError.self) {
            try independentTiles(art, groupID: 4591, index: 4100, add: { _, _ in }) { throw ModKitError("停止合图") }
        }
    }
}
