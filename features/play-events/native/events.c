#include "events.h"
#include "../../../native/session/pjd_host.h"
#include "play_layout.h"
#include <stdio.h>
#include <stdlib.h>

static PlayHandler play_handler;
static PlayBegin play_begin;
static enum { IN_MENU, IN_SONG, AFTER_SONG } play_phase;
static uint64_t play_kinds;
static int last_count, last_index, last_pv, last_level, last_edition, last_sort;

static int32_t play_field(uintptr_t base, int offset) {
    return *(const int32_t *)(base + offset);
}

static void judge_event(uint64_t *regs) {
    if (play_phase != IN_SONG) {
        play_phase = IN_SONG;
        play_kinds = 0;
        if (play_begin) play_handler = play_begin();
        pjd_log("[play] begin");
        pjd_play_state(1);
    }
    uintptr_t note = regs[23];
    unsigned kind = play_field(note, KIND);
    if (kind < 64) play_kinds |= UINT64_C(1) << kind;
    if (play_handler.judge)
        play_handler.judge(&regs[0], note, kind, *(const float *)(note + REMAINING),
                           *(const float *)(regs[20] + WINDOW));
}

static int row_song(uintptr_t row) {
    if (!row) return -1;
    if (*(const uint8_t *)(row + RANDOM_ROW)) return -2;
    uintptr_t item = *(const uintptr_t *)row;
    return item ? play_field(*(const uintptr_t *)item, 0) : -1;
}

static void selection_event(const uint64_t *regs) {
    // 中途退歌同样需要释放输入，回到原行也要重新报告选曲。
    if (play_phase != IN_MENU) {
        if (play_phase == IN_SONG && play_handler.reset) play_handler.reset();
        play_phase = IN_MENU;
        last_count = 0;
        pjd_log("[play] return");
        pjd_play_state(0);
    }
    const uintptr_t *rows = (const uintptr_t *)regs[8];
    int count = (int)regs[9], index = (int)regs[22], pv = row_song(rows[index]);
    int level = play_field(regs[19], DIFFICULTY), edition = play_field(regs[19], EDITION);
    int sort = play_field(regs[19], SORT);
    if (count != last_count || sort != last_sort || level != last_level || edition != last_edition) {
        char *list = malloc(count * 12 + 1), *out = list;
        if (!list) pjd_die("选曲列表分配失败，共 %d 行", count);
        for (int i = 0; i < count; ++i) out += sprintf(out, "%s%d", i ? "," : "", row_song(rows[i]));
        pjd_log("[play] order %s", list);
        free(list);
        last_count = count;
        last_sort = sort;
        last_level = level;
        last_edition = edition;
    } else if (index == last_index && pv == last_pv) return;
    last_index = index;
    last_pv = pv;
    pjd_log("[play] select pv=%d difficulty=%d edition=%d index=%d total=%d sort=%d",
            pv, level, edition, index, count, sort);
}

static void result_event(uintptr_t record) {
    if (play_handler.reset) play_handler.reset();
    play_phase = AFTER_SONG;
    pjd_log("[play] result pv=%d difficulty=%d edition=%d grade=%d notes=%d cool=%d fine=%d safe=%d "
            "sad=%d worst=%d combo=%d score=%d achievement=%d kinds=%llx",
            play_field(record, PV), play_field(record, LEVEL), play_field(record, EXTRA),
            play_field(record, GRADE), play_field(record, NOTES), play_field(record, COOL),
            play_field(record, FINE), play_field(record, SAFE), play_field(record, SAD),
            play_field(record, WORST), play_field(record, MAX_COMBO), play_field(record, SCORE),
            play_field(record, ACHIEVEMENT), (unsigned long long)play_kinds);
}

static void play_observe(uint64_t *regs, int event) {
    switch (event) {
        case PLAY_JUDGE: judge_event(regs); break;
        case PLAY_SELECT: selection_event(regs); break;
        case PLAY_RESULT: result_event(regs[8]); break;
    }
}

void play_events_install(PlayHandler handler, PlayBegin begin) {
    if (!pjd_gate_present(PLAY_GATE)) pjd_die("缺少演奏事件门 %d，请重新生成模块", PLAY_GATE);
    play_handler = handler;
    play_begin = begin;
    pjd_gate_set(PLAY_GATE, play_observe);
}
