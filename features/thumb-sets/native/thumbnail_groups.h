#pragma once
#include <stdint.h>
#include <string.h>

// 宿主提供不返回的 THUMB_FAIL，以及生效曲号位图和宽表字节。这里没有目录、观察门或平台类型。
// 两个原生批量函数只读首尾两个指针。首项沿用本轮官方请求的组 ID。
enum { THUMB_GROUPS = 8192 };
struct thumb_range { const uint32_t *begin, *end; };
static uint32_t thumb_ids[THUMB_GROUPS + 1];
static const struct thumb_range thumb_stock = {thumb_ids, thumb_ids + 1};
static struct thumb_range thumb_all;
static int thumb_requested;

static void thumb_prepare(size_t extra) {
    thumb_all = (struct thumb_range){thumb_ids, thumb_ids + 1 + extra};
    thumb_requested = 0;
}

static const struct thumb_range *thumb_request(uint32_t stock) {
    thumb_ids[0] = stock;
    const struct thumb_range *span = thumb_requested ? &thumb_stock : &thumb_all;
    thumb_requested = 1;
    return span;
}

static uintptr_t thumb_poll(uintptr_t arg) {
    // 另两处正常批量等待传来的是向量指针。仅替换这轮官方组的 ID。
    return thumb_requested && arg == thumb_ids[0] ? (uintptr_t)&thumb_all : arg;
}

static void thumb_release(void) {
    // 管理器会对每组释放一次。下一轮初始化允许再次提交独立组。
    thumb_requested = 0;
}

static unsigned thumb_word(const unsigned char *p) {
    uint32_t v;
    memcpy(&v, p, sizeof v);
    return v;
}

static const char *thumb_name(const unsigned char *db, size_t size, unsigned off) {
    if (off >= size || !memchr(db + off, 0, size - off)) THUMB_FAIL("spr_db.bin 名称偏移 %u 无效", off);
    return (const char *)db + off;
}

enum { THUMB_MATCH = 1, THUMB_OTHER = 2 };

static int thumb_kind(const char *name, const unsigned char *active) {
    static const char prefix[] = "SPR_SEL_PVTMB_";
    if (strncmp(name, prefix, sizeof prefix - 1)) return THUMB_OTHER;
    const char *digits = name + sizeof prefix - 1;
    size_t n = strspn(digits, "0123456789");
    if (n < 3 || (digits[n] && strcmp(digits + n, "_EX"))) return THUMB_OTHER;
    // 宽表写的是运行号，当前歌单只分配 1 至 999，原包的大号在合表时已换号。
    if (n != 3) return 0;
    unsigned pv = 100 * (digits[0] - '0') + 10 * (digits[1] - '0') + (digits[2] - '0');
    return active[pv] ? THUMB_MATCH : 0;
}

static size_t thumb_index(const unsigned char *db, size_t size, const unsigned char *active) {
    unsigned groups = thumb_word(db), go = thumb_word(db + 4);
    unsigned rows = thumb_word(db + 8), ro = thumb_word(db + 12);
    if (!groups || groups > THUMB_GROUPS || rows > 1000000 ||
        go + (size_t)groups * 16 > size || ro + (size_t)rows * 12 > size)
        THUMB_FAIL("spr_db.bin 组表或图表越界");
    unsigned char flags[THUMB_GROUPS] = {0};
    for (unsigned i = 0; i < rows; ++i) {
        const unsigned char *row = db + ro + 12 * i;
        unsigned info = thumb_word(row + 8);
        unsigned index = (info >> 15) & (THUMB_GROUPS - 1);
        if ((info >> 29) || index >= groups) THUMB_FAIL("spr_db.bin 图表第 %u 行位置字 %#x 无效", i + 1, info);
        if (info & 0x10000000) continue;
        flags[index] |= thumb_kind(thumb_name(db, size, thumb_word(row + 4)), active);
    }
    // 按组遍历自然去重。含 BG、JK、LOGO 等别的精灵时绝不预载整组封面。
    size_t n = 0;
    uint32_t stock = UINT32_MAX;
    for (unsigned i = 0; i < groups; ++i) {
        const unsigned char *row = db + go + 16 * i;
        uint32_t id = thumb_word(row);
        if (!strcmp(thumb_name(db, size, thumb_word(row + 4)), "SPR_SEL_PVTMB")) {
            stock = id;
            continue;
        }
        if (flags[i] != THUMB_MATCH) continue;
        if (id == UINT32_MAX || thumb_word(row + 12) != i) THUMB_FAIL("spr_db.bin 第 %u 组无效", i);
        for (size_t j = 1; j <= n; ++j)
            if (thumb_ids[j] == id) THUMB_FAIL("spr_db.bin 第 %u 组 ID %u 重复", i, id);
        thumb_ids[++n] = id;
    }
    if (stock == UINT32_MAX) THUMB_FAIL("spr_db.bin 缺官方小图组");
    for (size_t j = 1; j <= n; ++j)
        if (thumb_ids[j] == stock) THUMB_FAIL("spr_db.bin 小图组 ID %u 与官方重复", stock);
    return n;
}
