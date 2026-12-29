// 自制的选择行、音符、判定窗口和成绩。只用虚拟手柄计数，不读游戏内容。
#include "pjd_host.h"
#include "dm_input.h"
#include <assert.h>
#include <setjmp.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

void dm_session_start(void);
void pjd_scores_start(const char *database) { assert(!strcmp(database, getenv("PJD_RECORDS"))); }
void pjd_font_start(const char *layer) { assert(!layer || !*layer); }
static pjd_gate_callback gate;
static int has_gate = 1, begins, returns, playing;
static char line[512];
static jmp_buf failed;
static uint64_t sample, buttons;
static int left, right, published;

void pjd_gate_set(int id, pjd_gate_callback callback) {
    assert(id == 23);
    gate = callback;
}

int pjd_gate_present(int id) { return has_gate && id == 23; }

void pjd_log(const char *format, ...) {
    va_list args;
    va_start(args, format);
    vsnprintf(line, sizeof line, format, args);
    va_end(args);
    if (!strcmp(line, "[play] begin")) ++begins;
    if (!strcmp(line, "[play] return")) ++returns;
}

_Noreturn void pjd_die(const char *format, ...) {
    va_list args;
    va_start(args, format);
    vsnprintf(line, sizeof line, format, args);
    va_end(args);
    longjmp(failed, 1);
}

void pjd_play_state(int active) {
    assert(active != playing);
    playing = active;
}

uint64_t dm_input_samples(void) { return sample; }

void dm_pad_set(uint64_t value, int32_t lx, int32_t ly, int32_t rx, int32_t ry) {
    assert(ly == 0 && ry == 0);
    ++published;
    buttons = value;
    left = lx;
    right = rx;
}

static void settings(const char *mode, int scripted, int late) {
    int isolated = scripted || strcmp(mode, "off");
    setenv("PJD_AUTOPLAY", mode, 1);
    setenv("PJD_DELAY_MS", late ? "60" : "0", 1);
    setenv("PJD_PLAY_TEST", scripted ? "1" : "0", 1);
    setenv("PJD_DATA", "/files", 1);
    setenv("DM_SAVE", isolated ? "/files/test/save" : "/files/save", 1);
    setenv("PJD_RECORDS", isolated ? "/files/test/records.sqlite3" : "/files/records.sqlite3", 1);
    setenv("PJD_SESSION", isolated ? "/files/test/session" : "/files/session", 1);
}

static void expect_stop(const char *key, const char *path) {
    settings("judge", 1, 0);
    gate = NULL;
    if (path) setenv(key, path, 1);
    else unsetenv(key);
    if (!setjmp(failed)) {
        dm_session_start();
        assert(0);
    }
    assert(!gate && strstr(line, key));
}

static void isolation(void) {
    const char *keys[] = {"PJD_DATA", "PJD_AUTOPLAY", "PJD_PLAY_TEST", "PJD_DELAY_MS", "DM_SAVE",
                          "PJD_RECORDS", "PJD_SESSION"};
    for (int i = 0; i < 7; ++i) {
        expect_stop(keys[i], NULL);
        expect_stop(keys[i], "");
    }
    expect_stop("DM_SAVE", "/files/save");
    expect_stop("PJD_RECORDS", "/files/records.sqlite3");
    expect_stop("PJD_SESSION", "/files/session");
    expect_stop("PJD_AUTOPLAY", "invalid");
    expect_stop("PJD_DELAY_MS", "60");
    expect_stop("PJD_PLAY_TEST", "bad");
    settings("off", 0, 0);
    has_gate = 0;
    if (!setjmp(failed)) {
        dm_session_start();
        assert(0);
    }
    assert(!gate && strstr(line, "23"));
    has_gate = 1;
}

static uint64_t regs[100];
static float state[0x13264 / 4 + 1], note[7];

static uint64_t judge(int kind, float seconds, uint64_t result) {
    regs[20] = (uintptr_t)state;
    regs[23] = (uintptr_t)note;
    state[0x13264 / 4] = .01f;
    memcpy(note + 5, &kind, sizeof kind);
    note[6] = seconds;
    regs[0] = result;
    gate(regs, 1);
    assert(note[6] == seconds && playing);
    return regs[0];
}

static void events(void) {
    static int menu[0x261a4 / 4 + 1];
    static int pv = 135;
    static uintptr_t item, row[8], rows[2];
    item = (uintptr_t)&pv;
    row[0] = (uintptr_t)&item;
    rows[1] = (uintptr_t)row;
    menu[0x261a0 / 4] = 3;
    menu[0x261a4 / 4] = 1;
    regs[8] = (uintptr_t)rows;
    regs[9] = 2;
    regs[19] = (uintptr_t)menu;
    regs[22] = 1;
    gate(regs, 2);
    assert(strstr(line, "select pv=135 difficulty=3 edition=1 index=1 total=2"));
    ((unsigned char *)row)[0x39] = 1;
    gate(regs, 2);
    assert(strstr(line, "select pv=-2 "));
    ((unsigned char *)row)[0x39] = 0;
    gate(regs, 2);

    // 两种自动模式都关，原判定和手柄不动，开始只报一次。结算完全取自记录。
    assert(judge(12, .02f, 8) == 8);
    assert(judge(12, -.01f, 8) == 8 && begins == 1 && !published);
    int record[0x1a8 / 4 + 1] = {
        [0x2c / 4] = 135, [0x34 / 4] = 3, 1, [0x16c / 4] = 15, 1, 2, 3, 4, 5,
        [0x198 / 4] = 2, [0x1a4 / 4] = 900, 555,
    };
    regs[8] = (uintptr_t)record;
    gate(regs, 3);
    assert(strstr(line, "result pv=135 difficulty=3 edition=1 grade=0 notes=15 "));
    assert(strstr(line, "cool=1 fine=2 safe=3 sad=4 worst=5 combo=2 score=900 achievement=555"));
    assert(!strcmp(strstr(line, "kinds="), "kinds=1000"));
    regs[8] = (uintptr_t)rows;
    gate(regs, 2);
    assert(returns == 1 && !playing && strstr(line, "select pv=135 "));
    gate(regs, 2);
    assert(returns == 1);

    // 暂停退歌绕过结算，新一首的状态仍应重置。
    settings("off", 1, 0);
    dm_session_start();
    assert(judge(3, -.02f, 8) == 8 && begins == 2 && !published);
    pv = 210;
    gate(regs, 2);
    assert(returns == 2 && !playing && strstr(line, "select pv=210 "));
    settings("judge", 0, 0);
    setenv("PJD_NOTE_TIMING", "1", 1);
    dm_session_start();
    assert(judge(4, .02f, 8) == 21 && begins == 3);
    assert(!strstr(line, "[timing]"));
    assert(judge(4, .01f, 8) == 0);
    assert(strstr(line, "[timing] kind=4 remaining="));
    unsetenv("PJD_NOTE_TIMING");
    assert(judge(4, -.02f, 8) == 0 && !published);
    gate(regs, 2);
    assert(returns == 3 && !playing);
}

static void press(int kind, float seconds) {
    assert(judge(kind, seconds, 21) == 21);
}

static void input(void) {
    settings("input", 1, 0);
    dm_session_start();
    press(0, .10f);
    assert(!buttons);
    press(0, .02f);
    press(1, .02f);
    press(2, .02f);
    press(3, .02f);
    assert(buttons == (DM_BTN_X | DM_BTN_A | DM_BTN_B | DM_BTN_Y));
    ++sample;
    press(5, .02f);
    press(6, .02f);
    assert(buttons == (DM_BTN_A | DM_BTN_B));
    ++sample;
    press(12, .02f);
    press(13, .02f);
    assert(buttons == (DM_BTN_A | DM_BTN_B) && left == -32767 && right == 32767);
    ++sample;
    press(1, .04f);
    assert(!left && !right && buttons == DM_BTN_B);
    ++sample;
    press(1, .02f);
    assert(buttons == (DM_BTN_A | DM_BTN_B));
    ++sample;
    press(15, .02f);
    ++sample;
    press(16, .02f);
    assert(buttons == DM_BTN_B && left == -32767 && right == 32767);
    ++sample;
    press(23, .04f);
    assert(!left && !right);
    ++sample;
    press(23, .02f);
    press(23, .02f);
    assert(left == -32767 && right == -32767);
    gate(regs, 2);
    assert(!buttons && !left && !right && !playing);
    settings("input", 1, 1);
    dm_session_start();
    press(18, .02f);
    press(18, -.02f);
    assert(!buttons);
    press(18, -.04f);
    assert(buttons == DM_BTN_X);
    ++sample;
    assert(judge(18, -.05f, 5) == 5);
    assert(!buttons);
    gate(regs, 2);
}

static void switch_in_test_only(void) {
    setenv("PJD_SCRIPTED_PLAY", "1", 1);
    settings("off", 0, 0);
    dm_session_start();
    setenv("PJD_AUTOPLAY", "judge", 1);
    assert(judge(3, -.02f, 8) == 8);
    gate(regs, 2);
    settings("input", 1, 0);
    dm_session_start();
    setenv("PJD_DELAY_MS", "60", 1);
    ++sample;
    press(1, .01f);
    assert(!buttons);
    press(1, -.05f);
    assert(buttons == DM_BTN_A);
    gate(regs, 2);
    assert(!buttons);
    setenv("PJD_AUTOPLAY", "off", 1);
    setenv("PJD_DELAY_MS", "0", 1);
    assert(judge(3, -.02f, 8) == 8);
    setenv("PJD_AUTOPLAY", "judge", 1);
    assert(judge(3, -.02f, 8) == 8);
    gate(regs, 2);
    assert(judge(3, -.02f, 8) == 0);
    gate(regs, 2);
}

int main(void) {
    isolation();
    dm_session_start();
    assert(gate);
    events();
    input();
    switch_in_test_only();
    puts("autoplay: PASS");
    return 0;
}
