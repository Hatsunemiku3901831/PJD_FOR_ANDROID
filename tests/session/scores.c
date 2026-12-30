// 本进程只开一局，复读和故障注入由电脑独立生成数据库。
#include "pjd_host.h"
#include "score_layout.h"
#include "extension.h"
#include <assert.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

void pjd_scores_start(const char *);
static unsigned char original[PJD_EXT_SLOTS][PJD_EXT_STRIDE], copy[sizeof original];
static pjd_gate_callback gates[25];

void pjd_gate_set(int id, pjd_gate_callback fn) { gates[id] = fn; }
int pjd_gate_present(int id) { return (id >= 17 && id <= 19) || id == 24; }
uintptr_t pjd_main_base(void) { return (uintptr_t)original - PJD_SCORE_OFFSET; }
const char *pjd_main_build(void) { return PJD_SCORE_BUILD; }
void pjd_log(const char *format, ...) {
    va_list ap;
    va_start(ap, format);
    vprintf(format, ap);
    va_end(ap);
    putchar('\n');
}
_Noreturn void pjd_die(const char *format, ...) {
    va_list ap;
    va_start(ap, format);
    printf("STOP ");
    vprintf(format, ap);
    va_end(ap);
    putchar('\n');
    assert(!memcmp(copy, original, sizeof original));
    exit(0);
}

static void save(int pv) {
    uint64_t r[100] = {pv, (uintptr_t)original[1]};
    gates[18](r, 1);
    unsigned char *slot = (unsigned char *)(uintptr_t)r[1];
    assert(slot != original[1]);
    if (pv == 904 || pv >= 1000) {
        int32_t id;
        memcpy(&id, slot, sizeof id);
        assert(id == pv);
        for (int i = 4; i < PJD_EXT_STRIDE; ++i) assert(slot[i] == 0x71);
        if (pv >= 1000) return;
    }
    memcpy(slot, &pv, 4);
    memset(slot + 4, 0x42, PJD_EXT_STRIDE - 4);
    r[0] = 1;
    gates[18](r, 14);
    r[0] = 0;
    gates[18](r, 15);
}

int main(int argc, char **argv) {
    assert(argc == 4);
    if (*argv[1]) setenv("DM_ROMFS_OVERLAY", argv[1], 1);
    if (*argv[2]) setenv("PJD_LAYER", argv[2], 1);
    memset(original, 0xff, sizeof original);
    int32_t pv = 40;
    memcpy(original, &pv, sizeof pv);
    memcpy(copy, original, sizeof copy);
    pjd_scores_start("records.sqlite3");
    assert(gates[17] && gates[18]);
    assert(!!gates[19] == !!*argv[2]);
    if (gates[19]) {
        uint32_t frame[64] = {0};
        uint64_t regs[100] = {[99] = (uintptr_t)frame};
        frame[(16 + 0xb0) / 4] = 769;
        gates[19](regs, 1);
        assert(regs[0] && !strcmp((const char *)(uintptr_t)regs[0], "Demo"));
    }
    for (int i = 0; i < 2; ++i) {
        uintptr_t ptr = (uintptr_t)original + (i ? 0x904 : 0x364);
        uint64_t r[100] = {ptr};
        gates[18](r, 16);
        assert(r[0] != ptr && ((unsigned char *)(uintptr_t)r[0])[0x11d] == 1);
    }
    // 换号、停用与空方案不能再用旧号恢复。官方歌和随机行不变。
    assert(gates[24]);
    int active = atoi(argv[3]);
    const int ids[] = {40, 700, -2, 900, 904, 1000, 15061, 24575};
    for (size_t i = 0; i < sizeof ids / sizeof *ids; ++i) {
        int id = ids[i];
        uint64_t r[100] = {[22] = (uint32_t)id};
        gates[24](r, 1);
        int expected = id >= 1000 ? (active >= 1000 ? id : -2) : (id >= 900 && id != active ? -2 : id);
        assert((int32_t)r[22] == expected);
    }
    if (active) save(active);
    assert(!memcmp(copy, original, sizeof original));
    puts("PASS session");
    return 0;
}
