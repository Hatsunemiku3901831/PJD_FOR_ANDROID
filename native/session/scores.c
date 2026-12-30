// 安卓只用运行时歌单，曲号、难度和主表地址来自编译时核过的版本表。
#include "pjd_host.h"
#include "score_layout.h"
#include "../eden/eden.h"
#include "../devmods/host/PJDRoster.h"
#include "../devmods/host/PJDNames.h"
#include "../ext/hooks.h"
#include "../../features/pv-range/native/next_pv.h"
#include "../../features/thumb-sets/native/thumb_sets.h"
#include <sqlite3.h>
#ifndef DM_RELEASE
#include <limits.h>
#include <stdio.h>
#include <zlib.h>
#endif

static const char score_rules[] = "d4bcb1f3556234bfa92a6649a7ef2aff2cec2fe1dc2132ad809ec564439a56d6";
static pjd_eden_session score_session;
enum { RESTORE_GATE = 24, PV_RANGE_GATE = 26 };
static unsigned char selectable[PJD_PV_MAX + 1];

#ifndef DM_RELEASE
static pjd_gate_callback score_handler, lyric_handler;
static void trace_scores(uint64_t *regs, int event);
static void trace_lyrics(uint64_t *regs, int event);
#endif

static const char *score_layer(void);
static void restore_selection(uint64_t *regs, int event);
static void skip_empty_pvs(uint64_t *regs, int event);
static pjd_roster read_layer(const char *layer);
static void score_failure(const char *reason) { pjd_die("%s", reason); }

void pjd_scores_start(const char *database) {
    uintptr_t base = pjd_main_base();
    if (!base || strcmp(pjd_main_build(), PJD_SCORE_BUILD))
        pjd_die("成绩会话的 main build ID 不符");
    const char *layer = score_layer();
    pjd_roster roster = layer ? read_layer(layer) : (pjd_roster){0};
    pjd_thumb_start(layer, roster.songs, roster.count);
    int rc = pjd_eden_start(&score_session, base + PJD_SCORE_OFFSET,
                            roster.count ? database : ":memory:",
                            roster.count ? roster.songs : NULL, roster.count, score_rules, score_failure);
    if (rc) pjd_die("成绩会话无法启动，SQLite %d %s", rc, sqlite3_errstr(rc));
    pjd_ext_chart_masks(roster.masks, pjd_editions, sizeof pjd_editions);
    if (!pjd_gate_present(RESTORE_GATE)) pjd_die("缺少选曲恢复观察门");
    memcpy(selectable, pjd_official, sizeof selectable);
    for (size_t i = 0; i < roster.count; ++i) selectable[roster.songs[i].pv] = 1;
    pjd_gate_set(RESTORE_GATE, restore_selection);
    if (pjd_gate_present(PV_RANGE_GATE)) pjd_gate_set(PV_RANGE_GATE, skip_empty_pvs);
    if (layer) pjd_gate_set(PJD_NAME_GATE, pjd_name_gate);
#ifndef DM_RELEASE
    const char *test = getenv("PJD_PLAY_TEST");
    if (test && !strcmp(test, "1") && getenv("PJD_SCORE_PROBE")) {
        score_handler = dm_hook_measure(PJD_EXT_GATE);
        lyric_handler = dm_hook_measure(PJD_LYRIC_GATE);
        pjd_gate_set(PJD_EXT_GATE, trace_scores);
        pjd_gate_set(PJD_LYRIC_GATE, trace_lyrics);
    }
#endif
    pjd_log("[scores] songs=%zu db=%s", roster.count, roster.count ? "file" : "memory");
}

// 两个枚举出口都在回调后重放 x21 += 1，故先写回目标号减一。
static void skip_empty_pvs(uint64_t *regs, int event) {
    (void)event;
    regs[21] = pjd_next_pv((unsigned)regs[21] + 1, selectable) - 1;
}

// 游戏按运行号恢复上次选曲。号已撤下时走原有随机行分支，避免取不存在的成绩子项。
static void restore_selection(uint64_t *regs, int event) {
    (void)event;
    uint32_t pv = (uint32_t)regs[22];
    if (pv > 0 && pv <= PJD_PV_MAX && !selectable[pv]) {
        regs[22] = (uint32_t)-2;
#ifndef DM_RELEASE
        pjd_log("[scores] removed pv=%u, restore random row", pv);
#endif
    }
}

static int base_map(const char *path) {
    const char suffix[] = "/mount/files.map";
    size_t n = strlen(path);
    return n >= sizeof suffix && !strchr(path, ':') && !strcmp(path + n - sizeof suffix + 1, suffix);
}

static const char *score_layer(void) {
    const char *layer = getenv("PJD_LAYER"), *maps = getenv("DM_ROMFS_OVERLAY");
    if (!layer || !*layer) {
        if (!maps || !*maps || base_map(maps)) return NULL;
        pjd_die("有 MOD 文件，缺少 PJD_LAYER");
    }
    size_t n = strlen(layer);
    if (!maps || strncmp(maps, layer, n) || strncmp(maps + n, "/files.map", 10))
        pjd_die("PJD_LAYER 与 MOD 路径表不匹配");
    const char *rest = maps + n + 10;
    if (*rest && (*rest != ':' || !base_map(rest + 1))) pjd_die("PJD_LAYER 之后只能挂底");
    return layer;
}

static void table_error(const char *path, int line) {
    if (line < 0) pjd_die("%s 读取失败", path);
    if (line > 0) pjd_die("%s:%d 格式错误", path, line);
}

static pjd_roster read_layer(const char *layer) {
    pjd_roster roster = {0};
    const pjd_ext_song empty = {0};
    table_error("tables/roster.tsv", pjd_read_roster(layer, &empty, pjd_editions, 0, &roster));
    for (size_t i = 0; i < roster.count; ++i) {
        const pjd_ext_song *row = &roster.songs[i];
        if (pjd_official[row->pv]) pjd_die("tables/roster.tsv:%zu 官方曲号 %d", i+1, row->pv);
        for (size_t j = 0; j < i; ++j) {
            if (row->pv == roster.songs[j].pv) pjd_die("tables/roster.tsv:%zu 重复曲号 %d", i+1, row->pv);
            if (!strcmp(row->identity, roster.songs[j].identity)) pjd_die("tables/roster.tsv:%zu 重复成绩键", i+1);
        }
    }
    size_t names;
    table_error("tables/names.tsv", pjd_read_names(layer, &names));
    if (!pjd_gate_present(PJD_NAME_GATE)) pjd_die("缺少衣装名观察门");
    pjd_log("[scores] names=%zu", names);
    return roster;
}

#ifndef DM_RELEASE
// C2 的 CRC 用于逐次核对读写。管理器整曲测试另在测试库旁留下最后一次提交的原槽供逐字节比较。
static void copy_slots(const void *table, size_t bytes) {
    char path[PATH_MAX];
    int n = snprintf(path, sizeof path, "%s.slots", getenv("PJD_RECORDS"));
    if (n < 0 || (size_t)n >= sizeof path) pjd_die("测试成绩路径过长");
    FILE *out = fopen(path, "wb");
    if (!out || fwrite(table, 1, bytes, out) != bytes || fclose(out))
        pjd_die("无法留存测试区原版成绩槽");
}

// 调试局只记长度、运行号、记录负载校验值，不把歌词和存档写进日志。
static void trace_scores(uint64_t *regs, int event) {
    score_handler(regs, event);
    if (event != 12 && event != 15) return;
    uintptr_t table = pjd_main_base() + PJD_SCORE_OFFSET;
    size_t bytes = PJD_EXT_STRIDE * PJD_EXT_SLOTS;
    if (event == 15 && getenv("PJD_SCORE_SLOTS")) copy_slots((const void *)table, bytes);
    if (event == 15 || regs[20] == table)
        pjd_log("[scores] %s official=%08lx", event == 15 ? "commit" : "load",
                crc32(0, (const Bytef *)table, bytes));
    if (event == 12 && regs[20] - table >= bytes) {
        const Bytef *record = (const Bytef *)(uintptr_t)regs[20];
        int32_t pv;
        memcpy(&pv, record, sizeof pv);
        if (pv > 0) pjd_log("[scores] load pv=%d data=%08lx", pv, crc32(0, record + 4, PJD_EXT_STRIDE - 4));
    }
}

static void trace_lyrics(uint64_t *regs, int event) {
    static _Thread_local int next;
    lyric_handler(regs, event);
    if (event == 4) next = 1;
    if (event == 3 && next) {
        next = 0;
        pjd_log("[scores] lyric bytes=%zu", strlen((const char *)(uintptr_t)regs[21]));
    }
}
#endif
