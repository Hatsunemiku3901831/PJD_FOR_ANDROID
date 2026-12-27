import Foundation
import Testing
@testable import PJDModKit

struct AndroidPlatformTests {
    @Test func fixedTables() {
        #expect(tablesDigest == sha256(Data(tables589824.utf8)))
    }

    @Test func thumbnailCoverage() throws {
        let data = Data.words(Array(repeating: 0xff3366cc, count: 16))
        let sheet = spriteData([("TEST", texture(4,4,2,data))], [("SONG_JK101", rectangle(0,0,0,4,4,4,4))])
        let tile = try androidThumbnail(Jacket(farcPack("fixture.bin", sheet)))
        #expect(tile.count == 128 * 64 * 4)
        func pixel(_ x: Int, _ y: Int) throws -> Int { try tile.word((128 * y + x) * 4) }
        #expect(try pixel(65, 0) == 0)
        #expect(try pixel(65, 1) == 0xbf3366cc)
        #expect(try pixel(65, 2) == 0xff3366cc)
        #expect(try pixel(65, 61) == 0x403366cc)
        #expect(try pixel(65, 62) == 0)
        // 左侧斜边与水平边同样保留部分覆盖的像素。
        let edge = try pixel(36, 30) >> 24
        #expect(edge > 0 && edge < 255)
    }
}
