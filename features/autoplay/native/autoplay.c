#include "autoplay.h"
#include "dm_input.h"
#include "play_layout.h"
#ifndef DM_RELEASE
#include "../../../native/session/pjd_host.h"
#include <stdlib.h>
#include <time.h>
static int log_notes;
static int64_t capture_at;

static int64_t monotonic_ns(void) {
    struct timespec now;
    clock_gettime(CLOCK_MONOTONIC, &now);
    return (int64_t)now.tv_sec * 1000000000 + now.tv_nsec;
}
#endif

static void automatic_judge(uint64_t *result, uintptr_t note, unsigned kind, float remaining, float window) {
    (void)note;
    (void)kind;
    *result = remaining <= window ? PLAY_COOL : PLAY_WAIT;
#ifndef DM_RELEASE
    if (log_notes) {
        if (*result == PLAY_COOL) pjd_log("[timing] kind=%u remaining=%.9f", kind, remaining);
        // 只在速度对照场触发一次。下一次实际提交的帧号与时间由 Vulkan 日志给出。
        if (capture_at && monotonic_ns() >= capture_at) {
            capture_at = 0;
            setenv("DM_VK_SHOTS", "1", 1);
        }
    }
#endif
}

PlayHandler autoplay_judge(void) {
#ifndef DM_RELEASE
    const char *timing = getenv("PJD_NOTE_TIMING");
    log_notes = timing && atoi(timing);
    if (log_notes) capture_at = monotonic_ns() + 30000000000LL;
#endif
    return (PlayHandler){ .judge = automatic_judge };
}

#ifndef DM_RELEASE
// 一行对应谱面的 TARGET 类型。0–3 是 △○×□，4–7 是同键长按，18–21 是同键同时按。
// 12、13 为左右滑，15、16 接续，23、24 为同时滑。方向用两根摇杆，允许同向双滑。
typedef struct { unsigned button; int direction; int hold; } PlayKey;
static const PlayKey play_keys[] = {
    [0] = { DM_BTN_X }, [1] = { DM_BTN_A }, [2] = { DM_BTN_B }, [3] = { DM_BTN_Y },
    [4] = { DM_BTN_X, 0, 1 }, [5] = { DM_BTN_A, 0, 1 },
    [6] = { DM_BTN_B, 0, 1 }, [7] = { DM_BTN_Y, 0, 1 },
    [12] = { 0, -1 }, [13] = { 0, 1 }, [15] = { 0, -1, 1 }, [16] = { 0, 1, 1 },
    [18] = { DM_BTN_X }, [19] = { DM_BTN_A }, [20] = { DM_BTN_B }, [21] = { DM_BTN_Y },
    [23] = { 0, -1 }, [24] = { 0, 1 },
};

typedef struct {
    uint64_t sampling;
    unsigned buttons, holds;
    int left, right;
    unsigned chains;
} PlayPad;

static PlayPad play_pad;
static float input_lead;

static void clear_play_input(void) {
    play_pad = (PlayPad){0};
    dm_pad_set(0, 0, 0, 0, 0);
}

static void automatic_input(uint64_t *result, uintptr_t note, unsigned kind, float remaining, float window) {
    (void)note;
    (void)window;
    if (kind >= sizeof play_keys / sizeof play_keys[0]) return;
    PlayKey key = play_keys[kind];
    PlayPad *pad = &play_pad;
    uint64_t sampling = dm_input_samples();
    // 同一帧的多个判定共用一次手柄状态。游戏取过样才抬起单击。
    if (pad->sampling != sampling) {
        pad->sampling = sampling;
        pad->buttons = pad->holds;
        pad->left = pad->chains & 1 ? -1 : 0;
        pad->right = pad->chains & 2 ? 1 : 0;
    }
    if (*result == PLAY_WAIT) {
        // 长按加分一直持续到下一次同键前。连续滑的方向维持到新滑键前。
        if (remaining > input_lead && remaining <= input_lead + 2.f / 60) {
            if (key.button & pad->holds) {
                pad->holds &= ~key.button;
                pad->buttons &= ~key.button;
            }
            if (key.direction && !key.hold) {
                pad->left = pad->right = 0;
                pad->chains = 0;
            }
        } else if (remaining <= input_lead) {
            pad->buttons |= key.button;
            if (key.hold) pad->holds |= key.button;
            if (key.direction < 0) {
                if (pad->left < 0 && !key.hold) pad->right = -1;
                pad->left = -1;
                if (key.hold) pad->chains |= 1;
            } else if (key.direction > 0) {
                if (pad->right > 0 && !key.hold) pad->left = 1;
                pad->right = 1;
                if (key.hold) pad->chains |= 2;
            }
        }
    }
    dm_pad_set(pad->buttons, pad->left * DM_STICK_MAX, 0, pad->right * DM_STICK_MAX, 0);
}

PlayHandler autoplay_input(int delay_ms) {
    // 当前判定的手柄已经采样。给下一逻辑帧准备按键，门限取两个采样时刻的中点。
    input_lead = 1.5f / 60 - delay_ms / 1000.f;
    return (PlayHandler){ .judge = automatic_input, .reset = clear_play_input };
}
#endif
