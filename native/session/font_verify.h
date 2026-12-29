#pragma once
// 调试时每个字重核对一次。只保留掩去目标格后的摘要，不存图集。
static int font_inspect;
static unsigned char font_untouched[2][32];

static void font_stripe(CC_SHA256_CTX *other, uint8_t *stripe, int y, int rows, const uint8_t *expected, int weight) {
    for (size_t i = 0; i < font_table.cell_count + font_table.point_count; ++i) {
        int x, top;
        font_destination(&font_table, i, &x, &top);
        for (int k = 0; k < FONT_CELL; k += 4) {
            int offset = top + k - y;
            if (offset < 0 || offset >= rows) continue;
            uint8_t *block = stripe + offset * FONT_SIDE + x * 4;
            if (expected) {
                const uint8_t *source = i < font_table.cell_count ? expected + i * FONT_BYTES :
                    font_extra[weight][i - font_table.cell_count];
                if (memcmp(block, source + k * FONT_CELL, FONT_CELL * 4))
                    pjd_die("[font] weight=%d tables/font.tsv:%zu block row=%d", weight, i + 1, k / 4);
            }
            memset(block, 0, FONT_CELL * 4);
        }
    }
    CC_SHA256_Update(other, stripe, rows * FONT_SIDE);
}

static void font_verify(vkimg_t *src, vkimg_t *dst, int weight) {
    enum { ROWS = 512 };
    VkBuffer buffer;
    VkDeviceSize offset;
    size_t bytes = font_table.cell_count * FONT_BYTES;
    uint8_t *expected = vk_scratch(bytes + FONT_SIDE * ROWS, 16, &buffer, &offset);
    for (size_t i = 0; i < font_table.cell_count; ++i) {
        const uint16_t *p = font_table.cells[i];
        ext_texture_read(src, p[0], p[1], FONT_CELL, FONT_CELL, buffer, offset + i * FONT_BYTES);
    }
    CC_SHA256_CTX other;
    CC_SHA256_Init(&other);
    for (int y = 0; y < FONT_SIDE; y += ROWS) {
        ext_texture_read(dst, 0, y, FONT_SIDE, ROWS, buffer, offset + bytes);
        ext_texture_wait();
        font_stripe(&other, expected + bytes, y, ROWS, expected, weight);
    }
    uint8_t digest[32];
    CC_SHA256_Final(digest, &other);
    if (memcmp(font_untouched[weight], digest, 32))
        pjd_die("[font] weight=%d outside changed", weight);
    font_inspect &= ~(1 << weight);
    pjd_log("[font] weight=%d readback=ok outside=ok", weight);
}
