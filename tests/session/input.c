// 用自制安卓事件走实际前端。只替换窗口和事件取值，位置、掩码、轴与标签独立写定。
#include <android/input.h>
#include <android/native_window.h>
#include <assert.h>
#include <stdio.h>

typedef struct {
    int type, src, id, key, action, count;
    float points[10][2], axes[32];
} Event;
#define EVENT(e) ((const Event *)(e))
#define AInputEvent_getType(e) EVENT(e)->type
#define AInputEvent_getSource(e) EVENT(e)->src
#define AInputEvent_getDeviceId(e) EVENT(e)->id
#define AKeyEvent_getKeyCode(e) EVENT(e)->key
#define AKeyEvent_getAction(e) EVENT(e)->action
#define AKeyEvent_getRepeatCount(e) 0
#define AMotionEvent_getEventTime(e) mono_ns()
#define AMotionEvent_getAction(e) EVENT(e)->action
#define AMotionEvent_getPointerCount(e) ((size_t)EVENT(e)->count)
#define AMotionEvent_getPointerId(e, i) ((int)(i) + 4)
#define AMotionEvent_getX(e, i) EVENT(e)->points[i][0]
#define AMotionEvent_getY(e, i) EVENT(e)->points[i][1]
#define AMotionEvent_getAxisValue(e, axis, i) EVENT(e)->axes[axis]
#define ANativeWindow_getWidth(w) 2387
#define ANativeWindow_getHeight(w) 1080
#include "front_android.c"

typedef struct { uint64_t bits; int x, y, u, v; } State;
static State touch, pad;
void submit_touch(uint64_t bits, int x, int y, int u, int v);
void submit_pad(int player, uint64_t bits, int x, int y, int u, int v);
void check_hid(uint64_t bits, int x, int y, int u, int v);
void check_full_key(uint64_t bits, int x, int y, int u, int v);
void dm_input_set(uint64_t b, int x, int y, int u, int v) {
    submit_touch(b, x, y, u, v);
    touch = (State){b, x, y, u, v};
}
void dm_pad_set_player(int p, uint64_t b, int x, int y, int u, int v) {
    submit_pad(p, b, x, y, u, v);
    if (p == 0) pad = (State){b, x, y, u, v};
}
static void check(State s, uint64_t bits, int x, int y, int u, int v) {
    assert(s.bits == bits && s.x == x && s.y == y && s.u == u && s.v == v);
}
static void send_event(Event *e) { assert(handle_event((AInputEvent *)e)); }
static void key(int src, int id, int code, int down) {
    Event e = {AINPUT_EVENT_TYPE_KEY, src, id, code, down ? AKEY_EVENT_ACTION_DOWN : AKEY_EVENT_ACTION_UP};
    send_event(&e);
}
static void keyboard(int code, int down) { key(AINPUT_SOURCE_KEYBOARD, 71, code, down); }
static void controller(int code, int down) { key(AINPUT_SOURCE_GAMEPAD, 83, code, down); }

static void geometry(int width, int height, int phone) {
    const char *labels[] = {"", "", "←", "↑", "→", "↓", "○", "☓", "△", "□",
                            "L1", "L2", "R1", "R2", "-", "+", "L3", "R3", ""};
    const int bits[] = {0, 0, 0x1000, 0x2000, 0x4000, 0x8000, 1, 2, 4, 8,
                        64, 256, 128, 512, 2048, 1024, 16, 32, 0};
    assert(OV_N == 19 && ov_layout_for_size(width, height) == phone);
    const ov_ctl *layout = OV_LAYOUTS[phone];
    float boxes[19][4];
    for (int i = 0; i < 19; ++i) {
        const ov_ctl *c = &layout[i];
        assert(!strcmp(c->label, labels[i]) && c->btn == bits[i]);
        assert(ext_silent_stick(c) == (i < 2) && !ov_off(c));
        float *a = boxes[i];
        ov_box(c, width, height, a);
        assert(a[0] >= a[2] && a[0] + a[2] <= width && a[1] >= a[3] && a[1] + a[3] <= height);
        for (int j = 0; j < i; ++j) {
            float *b = boxes[j];
            // 控件都是圆，菜单是横向胶囊。两圆心相距至少两半径之和。
            float dx = fmaxf(0, fabsf(a[0] - b[0]) - (a[2] - a[3]));
            assert(hypotf(dx, a[1] - b[1]) >= a[3] + b[3]);
        }
    }
    assert(lroundf(boxes[6][0]) == (phone ? 2251 : 1129));
    assert(lroundf(boxes[6][1]) == (phone ? 675 : 500));
    assert(lroundf(boxes[6][2] * 2) == (phone ? 171 : 110));
}

static void fingers(void) {
    Event e = {.type = AINPUT_EVENT_TYPE_MOTION, .src = AINPUT_SOURCE_TOUCHSCREEN,
        .points = {{2251,675}, {2107,819}, {2107,531}, {1963,675}, {900,500},
                   {1490,500}, {115,267}, {115,96}, {2272,267}, {2272,96}}};
    for (int i = 0; i < 10; ++i) {
        e.count = i + 1;
        e.action = i ? AMOTION_EVENT_ACTION_POINTER_DOWN | i << 8 : AMOTION_EVENT_ACTION_DOWN;
        send_event(&e);
        if (i == 0) check(touch, 1, 0, 0, 0, 0);
        if (i == 5) {
            check(touch, 15, 0, 0, 0, 0);
            e.action = AMOTION_EVENT_ACTION_MOVE;
            e.points[4][0] -= 200;
            e.points[5][0] += 200;
            send_event(&e);
            check(touch, 15, -32767, 0, 32767, 0);
            check_full_key(15, -32767, 0, 32767, 0);
        }
    }
    check(touch, 0x3cf, -32767, 0, 32767, 0);
    check_hid(0x3cf, -32767, 0, 32767, 0);
    check_full_key(0x3cf, -32767, 0, 32767, 0);
    for (int i = 4; i < 14; ++i) assert(g_ptr_ctl[i]);
    e.action = AMOTION_EVENT_ACTION_CANCEL;
    send_event(&e);
    assert(ext_input_idle());
    check(touch, 0, 0, 0, 0, 0);
    e.count = 1;
    e.action = AMOTION_EVENT_ACTION_DOWN;
    send_event(&e);
    e.action = AMOTION_EVENT_ACTION_CANCEL;
    send_event(&e);
    check_hid(0, 0, 0, 0, 0);
    e.action = AMOTION_EVENT_ACTION_DOWN;
    send_event(&e);
    e.action = AMOTION_EVENT_ACTION_MOVE;
    e.points[0][0] = 2179; e.points[0][1] = 747; // 原组合区
    send_event(&e);
    check(touch, 1, 0, 0, 0, 0);
    e.points[0][0] = 2107; e.points[0][1] = 819;
    send_event(&e);
    check(touch, 1, 0, 0, 0, 0);
    e.action = AMOTION_EVENT_ACTION_UP;
    send_event(&e);
    check(touch, 0, 0, 0, 0, 0);
    check_hid(1, 0, 0, 0, 0);  // 正常抬起仍能读到刚才尚未消费的短按
    check_hid(0, 0, 0, 0, 0);
    // 靠边落点不能被半径向内夹，再试第二根手指落在旧摇杆圆内。
    e.action = AMOTION_EVENT_ACTION_DOWN;
    e.points[0][0] = 12; e.points[0][1] = 1010;
    send_event(&e);
    check(touch, 0, 0, 0, 0, 0);
    e.count = 2; e.action = AMOTION_EVENT_ACTION_POINTER_DOWN | 1 << 8;
    e.points[1][0] = 616; e.points[1][1] = 880;
    send_event(&e);
    assert(!g_ptr_ctl[5]);
    e.action = AMOTION_EVENT_ACTION_MOVE;
    e.points[0][1] -= 210;
    send_event(&e);
    check(touch, 0, 0, 32767, 0, 0);
    e.action = AMOTION_EVENT_ACTION_CANCEL;
    send_event(&e);
    check(touch, 0, 0, 0, 0, 0);
}

static void physical(void) {
    static const int keys[][4] = {
        {51,8192}, {29,4096}, {47,32768}, {32,16384}, {43,4}, {39,8}, {40,2}, {74,1},
        {45,0,-32767}, {33,0,32767}, {37,0,0,-32767}, {44,0,0,32767}, {59,64}, {62,128},
        {66,1}, {111,1024}, {54,256}, {31,512}, {34,16}, {35,32}, {61,2048},
        {19,8192}, {21,4096}, {20,32768}, {22,16384}
    };
    static const int buttons[][2] = {
        {96,2}, {97,1}, {99,8}, {100,4}, {102,64}, {103,128}, {104,256}, {105,512},
        {106,16}, {107,32}, {108,1024}, {109,2048}, {19,8192}, {21,4096}, {20,32768}, {22,16384}
    };
    for (int i = 0; i < 25; ++i) {
        keyboard(keys[i][0], 1);
        check(pad, keys[i][1], keys[i][2], 0, keys[i][3], 0);
        check_hid(keys[i][1], keys[i][2], 0, keys[i][3], 0);
        keyboard(keys[i][0], 0);
        check(pad, 0, 0, 0, 0, 0);
    }
    keyboard(45, 1); keyboard(33, 1); keyboard(33, 1); keyboard(51, 1); keyboard(29, 1);
    check(pad, 0x3000, -32767, 0, 32767, 0);
    check_hid(0x3000, -32767, 0, 32767, 0);
    check_full_key(0x3000, -32767, 0, 32767, 0);
    keyboard(19, 1); keyboard(51, 0); keyboard(45, 0);
    check(pad, 0x3000, 0, 0, 32767, 0);
    keyboard(19, 0); keyboard(29, 0); keyboard(33, 0);
    keyboard(44, 1); keyboard(37, 1);
    check(pad, 0, -32767, 0, 32767, 0);
    keyboard(44, 0);
    check(pad, 0, -32767, 0, 0, 0);
    keyboard(37, 0);
    keyboard(74, 1); keyboard(66, 1); keyboard(66, 0);
    check(pad, 1, 0, 0, 0, 0);
    check_hid(1, 0, 0, 0, 0);
    keyboard(74, 0);
    assert(dm_overlay_visible() == 1);
    for (int i = 0; i < 16; ++i) {
        controller(buttons[i][0], 1);
        check(pad, buttons[i][1], 0, 0, 0, 0);
        check_hid(buttons[i][1], 0, 0, 0, 0);
        check_full_key(buttons[i][1], 0, 0, 0, 0);
        controller(buttons[i][0], 0);
        check(pad, 0, 0, 0, 0, 0);
    }
    assert(dm_overlay_visible() == 2);
    Event m = {.type = AINPUT_EVENT_TYPE_MOTION, .src = AINPUT_SOURCE_JOYSTICK, .id = 83,
        .axes = {[AMOTION_EVENT_AXIS_Y] = -1, [AMOTION_EVENT_AXIS_RZ] = 1,
                 [AMOTION_EVENT_AXIS_HAT_X] = -1, [AMOTION_EVENT_AXIS_HAT_Y] = 1,
                 [AMOTION_EVENT_AXIS_LTRIGGER] = 1, [AMOTION_EVENT_AXIS_RTRIGGER] = 1}};
    send_event(&m);
    check(pad, 0x9300, 0, 32767, 0, -32767);
    Event t = {.type = AINPUT_EVENT_TYPE_MOTION, .src = AINPUT_SOURCE_TOUCHSCREEN,
               .points = {{2251,675}}, .count = 1, .action = AMOTION_EVENT_ACTION_DOWN};
    send_event(&t);
    assert(dm_overlay_visible() == 1);
    check(touch, 1, 0, 0, 0, 0);
    keyboard(45, 1); keyboard(51, 1); controller(96, 1);
    check(pad, 0xb302, -32767, 32767, 0, -32767);
    check_hid(0xb303, -32767, 32767, 0, -32767);
    check_full_key(0xb303, -32767, 32767, 0, -32767);
    ext_request_release(71); ext_drain_release();
    assert(!ext_input_idle());
    check(pad, 0x9302, 0, 32767, 0, -32767);
    check_hid(0x9303, 0, 32767, 0, -32767);
    controller(96, 0); keyboard(45, 1); keyboard(51, 1);
    check_hid(0xb301, -32767, 32767, 0, -32767);
    controller(96, 1);
    ext_request_release(83); ext_drain_release();
    assert(!ext_input_idle());
    check_hid(0x2001, -32767, 0, 0, 0);
    check(pad, 0x2000, -32767, 0, 0, 0);
    check(touch, 1, 0, 0, 0, 0);
    controller(96, 1); send_event(&m);
    ext_request_release(-1); ext_drain_release();
    assert(ext_input_idle());
    check_hid(0, 0, 0, 0, 0);
    check(touch, 0, 0, 0, 0, 0);
    check(pad, 0, 0, 0, 0, 0);
    t.action = AMOTION_EVENT_ACTION_MOVE;
    send_event(&t);
    check(touch, 0, 0, 0, 0, 0);
}

static void editor(void) {
    int version = 0;
    ext_sync_stick_zone(&version);
    version = 1;
    ext_sync_stick_zone(&version);
    assert(version == 1 && ctl_at(616, 880, 2387, 1080) == -1);
    menu_do(OVM_ZONE);
    ext_sync_stick_zone(&version);
    assert(version == -1 && !ext_silent_stick(&OV_CTLS[0]));
    version = 2;
    menu_do(OVM_ZONE);
    ext_sync_stick_zone(&version);
    assert(version == -1 && ext_silent_stick(&OV_CTLS[0]));
    // 用编辑器拖动 A 到右侧半屏摇杆的旧圆心。未画的摇杆不能抢走新位置的命中。
    atomic_store(&g_menu, 1);
    ed_open();
    Event e = {.type = AINPUT_EVENT_TYPE_MOTION, .src = AINPUT_SOURCE_TOUCHSCREEN,
               .points = {{2251, 675}}, .count = 1, .action = AMOTION_EVENT_ACTION_DOWN};
    send_event(&e);
    assert(g_ed.sel == 6);
    e.action = AMOTION_EVENT_ACTION_MOVE;
    e.points[0][0] = 1771; e.points[0][1] = 880;
    send_event(&e);
    e.action = AMOTION_EVENT_ACTION_UP;
    send_event(&e);
    assert(ctl_at(1771, 880, 2387, 1080) == 6);
    atomic_store(&g_set_opacity, 35);
    ed_key(DM_BTN_PLUS);
    assert(!atomic_load(&g_edit));
    atomic_store(&g_menu, 0);
    cust_place(0, 1, 6, 0.1f, 0.2f);
    atomic_store(&g_set_opacity, 60);
    settings_load();
    float b[4];
    ov_box(&OV_CTLS[6], 2387, 1080, b);
    assert(fabsf(b[0] - 1771) < 0.5f && fabsf(b[1] - 880) < 0.5f && dm_overlay_opacity() == 0.35f);
    e.action = AMOTION_EVENT_ACTION_DOWN;
    send_event(&e);
    check_hid(1, 0, 0, 0, 0);
    e.action = AMOTION_EVENT_ACTION_UP;
    send_event(&e);
    check_hid(0, 0, 0, 0, 0);
}

static void launch_settings(void) {
    assert(!strcmp(dm_menu_extra_label(), "MOD 管理"));
    setenv("DM_OPMODE_LOCK", "1", 1);
    assert(ov_menu_body_count(1) == 5 && ov_menu_item(1, ov_menu_body_row(1, 4)) == OVM_EXTRA);
    FILE *f = fopen("work/env.txt", "w");
    assert(f);
    fputs("DM_PRESENT_HZ=30\n", f);
    assert(!fclose(f));
    setenv("DM_PRESENT_HZ", "60", 1);
    setenv("EXT_APP_MODULES", "work/generated/mods", 1);
    setenv("EXT_APP_ENV_ONLY", "1", 1);
    env_file("work/env.txt");
    assert(!strcmp(getenv("DM_PRESENT_HZ"), "60"));
    unsetenv("EXT_APP_ENV_ONLY");
    env_file("work/env.txt");
    assert(!strcmp(getenv("DM_PRESENT_HZ"), "30"));
    char path[64];
    ext_set_module_dir(path, sizeof path);
    assert(!strcmp(path, "work/generated/mods"));
    puts("通过管理菜单和调试环境隔离");
}

int main(int argc, char **argv) {
    g_win = (ANativeWindow *)&g_win;
    g_dpi = 480;
    strcpy(g_root, "work");
    mkdir(g_root, 0700);
    settings_load();
    assert(dm_overlay_stick_zone() == 1);
    geometry(2387, 1080, 1); geometry(1216, 760, 0);
    fingers();
    physical();
    editor();
    launch_settings();
    puts("通过双布局、十指、滑键、双摇杆、25 个键位、手柄、三路合用、释放与设置回读");
    return 0;
}

// 不启动图形、存档、联机、音频和振动服务。误走到业务操作时立即失败。
_Thread_local int g_swkbd_min_chars;
double dm_log_elapsed(void) { return 0; }
void dm_set_opmode(int mode) { abort(); }
void dm_touch_set(const dm_touch *points, int count) {}
void dm_movie_hold(int on) { abort(); }
void dm_audio_suspend(int on) { abort(); }
void guest_clock_freeze_for(int reason, int on) { abort(); }
void dm_haptics_android_tap(void) {}
void dm_haptics_android_device(int id) {}
void dm_haptics_android_set(int on) { abort(); }
void dm_haptics_suspend(unsigned reason, int suspended) { abort(); }
int dm_lan_on(void) { return 0; }
int dm_lan_held(void) { return 0; }
void dm_lan_hold(int held) { abort(); }
void dm_lan_android_start(ANativeActivity *activity) { abort(); }
void dm_lan_android_hold(int held) { abort(); }
void dm_lan_android_power_save(int on) { abort(); }
void dm_lan_name_cut(char *s) {}
void dm_lan_set_name(const char *s) { abort(); }
int dm_lan_kick(int node) { abort(); }
int dm_lan_view(int *s, int *c, int *m, uint32_t *i, char n[8][33], uint32_t a[8]) { abort(); }
const char *dm_saves_dir(void) { abort(); }
int dm_saves_request_import(const char *name) { abort(); }
int dm_saves_list(dm_save_entry *entries, int max) { abort(); }
int dm_saves_export(const char *suffix, char *name, int cap, char *err, int ecap) { abort(); }
