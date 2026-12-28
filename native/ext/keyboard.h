#pragma once

// 由会话提供键位表和轴的分配，前端只认识按键掩码和四个轴。
int dm_session_key(int code, int down, uint64_t *buttons, int32_t axes[4]) __attribute__((weak));
static void pad_publish(int player);
static int ext_key_device = INT32_MIN;
static uint64_t ext_keys;
static int32_t ext_axes[4];

static inline void ext_note_device(const char *kind, int device, int previous) {
#ifndef DM_RELEASE
    if (device != previous && getenv("DM_CTL")) LOG("[input] %s device=%d", kind, device);
#endif
}

static inline void ext_note_controller(int device) {
#ifndef DM_RELEASE
    static int previous = INT32_MIN;
    ext_note_device("controller", device, previous);
    previous = device;
#endif
}

static inline int ext_keyboard(AInputEvent *event, int source, int code, int down) {
    if (!dm_session_key || (source & AINPUT_SOURCE_KEYBOARD) != AINPUT_SOURCE_KEYBOARD ||
        (source & AINPUT_SOURCE_GAMEPAD) == AINPUT_SOURCE_GAMEPAD || atomic_load(&g_menu)) return 0;
    pthread_mutex_lock(&g_slot_mu);
    int handled = dm_session_key(code, down, &ext_keys, ext_axes);
    if (handled) {
        int id = AInputEvent_getDeviceId(event);
        ext_note_device("keyboard", id, ext_key_device);
        ext_key_device = id;
        pad_publish(0);
    }
    pthread_mutex_unlock(&g_slot_mu);
    return handled;
}

// 与宿主合并触控和手柄的规则一致，每根轴取偏得更远的值。此时手柄纵轴还没翻转。
static void ext_mix_keys(uint64_t *buttons, int32_t *lx, int32_t *ly, int32_t *rx, int32_t *ry) {
    *buttons |= ext_keys;
    int32_t *axes[] = {lx, ly, rx, ry};
    for (int i = 0; i < 4; ++i)
        if (abs(ext_axes[i]) > abs(*axes[i])) *axes[i] = (i & 1) ? -ext_axes[i] : ext_axes[i];
}
