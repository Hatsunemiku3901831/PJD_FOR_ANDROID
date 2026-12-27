#pragma once
#include "menu_action.h"

// 触控和手柄的按下沿会被宿主保留至下一次读取。系统打断时同时撤回未读的按下沿。
void ext_clear_edges(int player);
#ifndef DM_RELEASE
int ext_input_idle(void);
#endif

// 在命中测试之前恢复可见性，否则手柄接管后的第一下触控只会唤出布局。
static inline void ext_begin_touch(void) {
    if (EXT_PAD && !atomic_load(&g_set_touch)) atomic_store(&g_overlay, 1);
}

static inline int ext_finger_button(const ov_ctl *owner, uint64_t *buttons) {
    if (!EXT_PAD || owner->kind != OV_BUTTON) return 0;
    *buttons |= owner->btn;
    return 1;
}

static inline void ext_stick_origin(int id, float *x, float *y) {
    if (!EXT_PAD) return;
    *x = g_ptr_origin[id][0];
    *y = g_ptr_origin[id][1];
}

static void ext_cancel_touch(void) {
    memset(g_ptr_ctl, 0, sizeof g_ptr_ctl);
    g_drag.id = g_menu_reveal_ptr = -1;
    atomic_store(&g_menu_t, 0);
    atomic_store(&g_touch_btn, 0);
    for (int i = 0; i < 16; ++i) atomic_store(&g_press_t[i], 0);
    for (int s = 0; s < 2; ++s) {
        atomic_store(&g_stick_t[s], 0);
        for (int a = 0; a < 2; ++a) atomic_store(&g_knob[s][a], 0);
    }
    stick_at_clear();
    dm_input_set(0, 0, 0, 0, 0);
    dm_touch_set(NULL, 0);
    ext_clear_edges(-1);
}

static void ext_cancel_event(AInputEvent *event) {
    ext_cancel_touch();
#ifndef DM_RELEASE
    if (getenv("DM_CTL")) LOG("[input] cancel request_ns=%lld cleared_ns=%lld idle=%d",
                              (long long)AMotionEvent_getEventTime(event), (long long)mono_ns(), ext_input_idle());
#endif
}

static void ext_release_device(int id) {
    if (id < 0) ext_cancel_touch();
    pthread_mutex_lock(&g_slot_mu);
    int slot = pad_slot_of(&g_slots, pad_owner(id));
    // 虚拟手柄不分配独立席位，按上游的规则归到玩家一。
    if (slot < 0 && id == atomic_load(&g_pad_in)) slot = 0;
    int keyboard = dm_session_key && (id < 0 || id == ext_key_device);
    if (keyboard) {
        dm_session_key(-1, 0, &ext_keys, ext_axes);
        ext_key_device = INT32_MIN;
    }
    if (id < 0) g_shake_btn = 0;
    for (int p = 0; p < DM_PLAYERS; ++p) {
        if (id < 0 || p == slot) {
            g_btn[p] = 0;
            memset(g_ax[p], 0, sizeof g_ax[p]);
        } else if (p || !keyboard) continue;
        pad_publish(p);
        ext_clear_edges(p);
    }
    pthread_mutex_unlock(&g_slot_mu);
    if (id >= 0) pad_gone(id);
}

// 主线程和文字输入线程只投递通知。输入线程自己撤销手指归属，不与触摸回调交叉写。
static _Atomic int ext_pending_release = -2;
#ifndef DM_RELEASE
static _Atomic int64_t ext_pending_ns;
#endif

void ext_request_release(int device) {
#ifndef DM_RELEASE
    atomic_store(&ext_pending_ns, mono_ns());
#endif
    int previous = atomic_exchange(&ext_pending_release, device);
    if (previous != -2 && previous != device) atomic_store(&ext_pending_release, -1);
    if (g_ilooper) ALooper_wake(g_ilooper);
}

static void ext_drain_release(void) {
    int device = atomic_exchange(&ext_pending_release, -2);
    if (device == -2) return;
    ext_release_device(device);
#ifndef DM_RELEASE
    if (getenv("DM_CTL")) LOG("[input] release device=%d request_ns=%lld cleared_ns=%lld idle=%d", device,
                              (long long)atomic_load(&ext_pending_ns), (long long)mono_ns(), ext_input_idle());
#endif
}
