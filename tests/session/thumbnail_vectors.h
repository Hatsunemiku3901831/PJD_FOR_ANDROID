#pragma once
#include <stdint.h>
#include <string.h>

// 独立构造宽表。组 ID 故意不同于下标。所有名字和数据只为本用例而设。
static unsigned char db[2048];
static const size_t group_off = 16, row_off = 16 + 6 * 16;
static size_t names = 16 + 6 * 16 + 10 * 12;

static void put(size_t off, uint32_t value) { memcpy(db + off, &value, 4); }

static void label(size_t off, const char *s) {
    put(off, (uint32_t)names);
    memcpy(db + names, s, strlen(s) + 1);
    names += strlen(s) + 1;
}

static void fixture(void) {
    const char *sets[] = {"SPR_SEL_PVTMB", "A", "B", "C", "D", "E"};
    const char *sprite[] = {"SPR_SEL_PVTMB_001", "SPR_SEL_PVTMB_002", "SPR_SEL_PVTMB_003",
        "SPR_SEL_PVTMB_003_EX", "SPR_SEL_PVTMB_002_EX", "SPR_SEL_PVTMB_004", "SPR_SEL_PV004_SONG_JK004",
        "SPR_SEL_PVTMB_005", "SPR_SEL_PVTMB_02", "SPRTEX_A"};
    unsigned index[] = {0,1,1,1,2,3,3,4,5,1};
    put(0, 6);
    put(4, (uint32_t)group_off);
    put(8, 10);
    put(12, (uint32_t)row_off);
    for (unsigned i = 0; i < 6; ++i) {
        size_t p = group_off + i * 16;
        put(p, 71 + 2 * i);
        label(p + 4, sets[i]);
        label(p + 8, "test.bin");
        put(p + 12, i);
    }
    for (unsigned i = 0; i < 10; ++i) {
        size_t p = row_off + i * 12;
        put(p, 101 + i);
        label(p + 4, sprite[i]);
        put(p + 8, index[i] << 15 | i | (i == 9 ? 0x10000000 : 0));
    }
}
