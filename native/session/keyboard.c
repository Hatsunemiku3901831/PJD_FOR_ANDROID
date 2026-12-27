// 沿用 PJDIOS 的多键合并、方向占用与借用另一根摇杆的规则。
#include <android/keycodes.h>
#include <jni.h>
#include <pthread.h>
#include <string.h>
#include "dm_input.h"

typedef int BOOL, GCKeyCode;
enum { NO, YES };
enum { IM_LUP = 16, IM_LDOWN, IM_LLEFT, IM_LRIGHT, IM_RUP, IM_RDOWN, IM_RLEFT, IM_RRIGHT };
static pthread_mutex_t g_mu = PTHREAD_MUTEX_INITIALIZER;
#include "../../features/keyboard/native/PJDKeyboard.h"

// 输入线程在调用后与手柄一起发布，不能在键位状态变化时重复发布。
static void publish(void) {}

int dm_session_key(int code, int down, uint64_t *buttons, int32_t axes[4]) {
    if (code < 0) kbd_clear_locked();
    else if (!kbd_key(code, down)) return 0;
    *buttons = kbd.held & 0xffff;
    for (int i = 0; i < 4; ++i) axes[i] = kbd_axis(i / 2, i % 2);
    return 1;
}

void ext_request_release(int device);
JNIEXPORT void JNICALL Java_dev_pjdfa_game_GameActivity_releaseInput(JNIEnv *env, jobject activity, jint device) {
    (void)env;
    (void)activity;
    ext_request_release(device);
}
