#pragma once
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "score_layout.h"
#include "../../../native/session/pjd_host.h"
#include "../../song-limit/native/extension.h"

#define THUMB_FAIL pjd_die
#include "thumbnail_groups.h"
#undef THUMB_FAIL

enum { THUMB_GATE = 25 };
static size_t thumb_collect(const char *layer, const pjd_ext_song *songs, size_t count);
static void thumb_dispatch(uint64_t *regs, int event);

static void pjd_thumb_start(const char *layer, const pjd_ext_song *songs, size_t count) {
    if (!pjd_gate_present(THUMB_GATE)) return;
    size_t n = count ? thumb_collect(layer, songs, count) : 0;
    thumb_prepare(n);
    pjd_gate_set(THUMB_GATE, thumb_dispatch);
}

static void thumb_dispatch(uint64_t *regs, int event) {
    if (event == 1) {
        // x1 是游戏准备好的目录范围。它和原样重放的栈写入都不变。
        const struct thumb_range *span = thumb_request((uint32_t)regs[0]);
        regs[0] = (uintptr_t)span;
#ifndef DM_RELEASE
        pjd_log("[thumb] request stock=%u extra=%zu", span->begin[0], (size_t)(span->end - span->begin - 1));
#endif
    } else if (event == 2) {
        regs[0] = thumb_poll(regs[0]);
    } else {
        thumb_release();
    }
}

static size_t thumb_collect(const char *layer, const pjd_ext_song *songs, size_t count) {
    unsigned char active[PJD_PV_MAX + 1] = {0};
    for (size_t i = 0; i < count; ++i) active[songs[i].pv] = 1;
    // AndroidResult 把三份同内容的合成表写在 out 下。这里只读游戏首先访问的那份。
    char path[4096];
    int n = snprintf(path, sizeof path, "%s/out/rom_switch_dlc/dlc_patch/rom/2d/spr_db.bin", layer);
    if (n < 0 || (size_t)n >= sizeof path) pjd_die("小图登记表路径太长");
    FILE *f = fopen(path, "rb");
    if (!f || fseek(f, 0, SEEK_END)) pjd_die("%s 无法读取", path);
    long bytes = ftell(f);
    if (bytes < 16 || fseek(f, 0, SEEK_SET)) pjd_die("%s 缺表头", path);
    unsigned char *db = malloc((size_t)bytes);
    if (!db || fread(db, 1, (size_t)bytes, f) != (size_t)bytes || fclose(f)) pjd_die("%s 读取失败", path);
    size_t groups = thumb_index(db, (size_t)bytes, active);
    free(db);
    return groups;
}
