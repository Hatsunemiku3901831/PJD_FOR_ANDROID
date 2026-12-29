#include "font.h"
#include "font_table.h"
#include "pjd_host.h"
#include "../ext/texture.h"
#include <android/asset_manager.h>
#include <CommonCrypto/CommonDigest.h>
#include <time.h>
#include <limits.h>
#include <unistd.h>

static pjd_font_table font_table;
static ext_texture font_atlas[4];
static uint8_t font_extra[2][FONT_EXTRA][FONT_BYTES];
#ifndef DM_RELEASE
#include "font_verify.h"
#endif

static void font_load_extra(void);
static int font_upload_slot(uint64_t address);
static void font_fill(int slot);

void pjd_font_start(const char *layer) {
    if (!layer || !*layer) return;
    int line = pjd_read_font(layer, &font_table);
    if (!line) line = font_validate(&font_table);
    if (line) pjd_die("tables/font.tsv:%d", line);
    if (font_table.point_count) font_load_extra();
#ifndef DM_RELEASE
    char path[PATH_MAX];
    snprintf(path, sizeof path, "%s/test/check-font", getenv("PJD_DATA"));
    font_inspect = !access(path, F_OK) ? 3 : 0;
#endif
}

static void font_load_extra(void) {
    AAssetManager *dm_front_assets(void);
    AAsset *a = AAssetManager_open(dm_front_assets(), "font/glyphs.bc3", AASSET_MODE_RANDOM);
    if (!a || AAsset_getLength(a) != 2 * FONT_COUNT * FONT_BYTES)
        pjd_die("font/glyphs.bc3 size");
    for (int weight = 0; weight < 2; ++weight) {
        for (size_t i = 0; i < font_table.point_count; ++i) {
            unsigned ch = font_table.points[i];
            off_t off = (weight * FONT_COUNT + font_code_index(ch)) * FONT_BYTES;
            if (AAsset_seek(a, off, SEEK_SET) != off || AAsset_read(a, font_extra[weight][i], FONT_BYTES) != FONT_BYTES)
                pjd_die("font/glyphs.bc3 U+%04X", ch);
        }
    }
    AAsset_close(a);
}

static double font_ms(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1000.0 + t.tv_nsec / 1e6;
}

static int font_candidate(const vkimg_t *im, const VkBufferImageCopy *r, uint64_t span) {
    return (im->fmt == VK_FORMAT_BC3_UNORM_BLOCK || im->fmt == VK_FORMAT_BC3_SRGB_BLOCK) &&
           im->w == FONT_SIDE && im->h == FONT_SIDE && im->d <= 1 && im->levels == 1 && im->layers == 1 &&
           !r->imageOffset.x && !r->imageOffset.y && !r->imageOffset.z && !r->imageSubresource.mipLevel &&
           !r->imageSubresource.baseArrayLayer && r->imageSubresource.layerCount == 1 &&
           r->imageExtent.width == FONT_SIDE && r->imageExtent.height == FONT_SIDE &&
           r->imageExtent.depth == 1 && span == FONT_SIDE * FONT_SIDE;
}

void ext_texture_uploaded(vkimg_t *im, const tex_t *tex, const VkBufferImageCopy *r, uint64_t address, uint64_t span) {
    if (!font_table.cell_count && !font_table.point_count) return;
    for (int i = 0; i < 4; ++i)
        if ((uintptr_t)im->img == font_atlas[i].identity) font_atlas[i] = (ext_texture){0};
    if (!font_candidate(im, r, span)) return;
    double start = font_ms();
    int slot = font_upload_slot(address);
    if (slot < 0) return;
    font_atlas[slot] = (ext_texture){*tex, (uintptr_t)im->img};
    font_fill(slot);
    pjd_log("[font] slot=%d elapsed_ms=%.3f", slot, font_ms() - start);
}

static int font_upload_slot(uint64_t address) {
    void vk_ubd_read(uint64_t a, uint64_t n, uint8_t *dst);
    uint8_t bytes[16 * FONT_SIDE], digest[32];
    CC_SHA256_CTX hash;
    CC_SHA256_Init(&hash);
#ifndef DM_RELEASE
    CC_SHA256_CTX other;
    if (font_inspect) CC_SHA256_Init(&other);
#endif
    for (int y = 0; y < FONT_SIDE; y += 16) {
        vk_ubd_read(address + y * FONT_SIDE, sizeof bytes, bytes);
        CC_SHA256_Update(&hash, bytes, sizeof bytes);
#ifndef DM_RELEASE
        if (font_inspect) font_stripe(&other, bytes, y, 16, NULL, 0);
#endif
    }
    CC_SHA256_Final(digest, &hash);
    char hex[65];
    for (unsigned i = 0; i < sizeof digest; ++i) snprintf(hex + i * 2, 3, "%02x", digest[i]);
    int slot = 0;
    while (slot < 4 && strcmp(hex, font_hashes[slot])) ++slot;
    pjd_log("[font] BC3 sha256=%s slot=%d", hex, slot);
#ifndef DM_RELEASE
    if (font_inspect && slot < 2) CC_SHA256_Final(font_untouched[slot], &other);
#endif
    return slot == 4 ? -1 : slot;
}

static void font_fill(int slot) {
    int weight = slot & 1;
    vkimg_t *dst = ext_texture_find(&font_atlas[weight]);
    if (!dst) return;
    vkimg_t *src = ext_texture_find(&font_atlas[weight + 2]);
    if (font_table.cell_count && !src) return;
    if (!font_table.cell_count && slot >= 2) return;
    for (size_t i = 0; i < font_table.cell_count; ++i) {
        const uint16_t *p = font_table.cells[i];
        ext_texture_copy(src, dst, p[0], p[1], p[2], p[3], FONT_CELL, FONT_CELL);
    }
    for (size_t i = 0; i < font_table.point_count; ++i) {
        int x, y;
        font_destination(&font_table, font_table.cell_count + i, &x, &y);
        ext_texture_write(dst, x, y, FONT_CELL, FONT_CELL, font_extra[weight][i], FONT_BYTES);
        pjd_log("[font] weight=%d extra=U+%04X", weight, font_table.points[i]);
    }
    vk_img_barrier_all(vk_cmd());
    pjd_log("[font] weight=%d glyphs=%zu", weight, font_table.cell_count + font_table.point_count);
#ifndef DM_RELEASE
    if (font_inspect & (1 << weight)) font_verify(src, dst, weight);
#endif
}
