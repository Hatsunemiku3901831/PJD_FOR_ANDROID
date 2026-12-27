// 直接读取宿主的掌机和主机两种手柄状态。取消时检查尚未读取的按下沿也被清除。
#include <assert.h>
#include "hle.h"
#undef HLE_FORCE
#define HLE_FORCE(mangled, why, ret, cname, ...) static ret cname(__VA_ARGS__)
#define dm_input_set submit_touch
#define dm_pad_set_player submit_pad
#include "hle_hid.c"

static int docked;
int dm_opmode(void) { return docked; }

void check_full_key(uint64_t bits, int x, int y, int u, int v) {
    NpadState state;
    uint32_t id = 0;
    docked = 1;
    h_hid_StateFullKey(&state, &id);
    docked = 0;
    assert(state.attributes && (state.buttons & 0xffff) == bits);
    assert(state.lx == x && state.ly == y && state.rx == u && state.ry == v);
}

void check_hid(uint64_t bits, int x, int y, int u, int v) {
    NpadState state;
    uint32_t id = 0x20;
    h_hid_StateHandheld(&state, &id);
    assert(state.attributes && (state.buttons & 0xffff) == bits);
    assert(state.lx == x && state.ly == y && state.rx == u && state.ry == v);
}

uint64_t now_ns(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec * 1000000000ull + ts.tv_nsec;
}
uint64_t guest_ns(void) { return now_ns(); }
int hle_signal_bound_system_event(void *event) { abort(); }
