// 让游戏节拍跟着屏幕刷新走。成品帧总比需要的早到时，把游戏的下一拍略微推后，等上屏的时间随之变短。
// 每 60 帧看最紧的一帧还剩多少余量，之后 60 帧每帧最多挪 0.1 毫秒，不丢帧。
#pragma once
#include <stdatomic.h>
#include <stdint.h>

static _Atomic int64_t ext_phase_step;

int64_t ext_present_nudge(void) { return atomic_load(&ext_phase_step); }

// 游戏周期与屏幕周期的整数倍相差不到 1% 时，按屏幕周期排，两边不再慢慢错开。
static uint64_t ext_phase_period(uint64_t period, uint64_t refresh) {
    uint64_t whole = (period + refresh / 2) / refresh * refresh;
    uint64_t gap = whole > period ? whole - period : period - whole;
    return gap * 100 < period ? whole : period;
}

// slack 是这一帧排定的上屏时刻减去最早赶得上的时刻，单位纳秒。
static void ext_phase_sample(int64_t slack, int64_t refresh) {
    enum { FRAMES = 60, LIMIT = 100000 };
    static int64_t least = INT64_MAX;
    static int count;
    if (slack < least) least = slack;
    if (++count < FRAMES) return;
    int64_t goal = refresh * 36 / 100;
    int64_t step = (least - goal) / FRAMES;
    atomic_store(&ext_phase_step, step > LIMIT ? LIMIT : step < -LIMIT ? -LIMIT : step);
    least = INT64_MAX;
    count = 0;
}
