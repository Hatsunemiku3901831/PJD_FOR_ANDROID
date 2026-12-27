#pragma once

void ext_clear_edges(int player) {
    if (player < 0) atomic_store(&g_latch, 0);
    else atomic_store(&g_pad_latch[player], 0);
}

#ifndef DM_RELEASE
// 进后台后游戏可以停读，直接核对实际发布值和待消费的按下沿。
int ext_input_idle(void) {
    if (atomic_load(&g_btn) || atomic_load(&g_latch) || atomic_load(&g_axes)) return 0;
    for (int p = 0; p < DM_PLAYERS; ++p)
        if (atomic_load(&g_pad_btn[p]) || atomic_load(&g_pad_latch[p]) || atomic_load(&g_pad_axes[p])) return 0;
    return 1;
}
#endif

static void ext_input_sample(const NpadState *state) {
#ifndef DM_RELEASE
    // 仅输出玩家一在游戏中实际读到的状态变化，不记原始按键。连续轴变化最多每 100 毫秒一条。
    static _Thread_local int enabled = -1;
    static _Thread_local uint64_t last_buttons, last_axes, last_time;
    if (enabled < 0) enabled = getenv("DM_CTL") != NULL;
    if (!enabled) return;
    uint64_t axes = pack(state->lx, state->ly, state->rx, state->ry);
    if (last_buttons == state->buttons && last_axes == axes) return;
    uint64_t now = now_ns();
    if (last_buttons == state->buttons && now - last_time < 100000000) return;
    last_time = now;
    last_buttons = state->buttons;
    last_axes = axes;
    LOG("[input] sample ns=%llu buttons=0x%x axes=%d,%d,%d,%d", (unsigned long long)now,
        (unsigned)(state->buttons & 0xffff), state->lx, state->ly, state->rx, state->ry);
#endif
}
