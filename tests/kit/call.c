/* 用公开头文件实际调用动态库。参数是源码摘要、操作、请求和可选的取消标记。 */
#include "pjd_kit.h"
#include <assert.h>
#include <pthread.h>
#include <stdio.h>
#include <string.h>

typedef struct {
    pthread_t caller;
    int stop, checked;
} State;

static int32_t cancel(void *context) {
    State *state = context;
    assert(pthread_equal(state->caller, pthread_self()));
    if (!state->checked++) {
        char *value = pjd_call("device-inspect", "{\"files\":[]}", NULL, NULL, NULL);
        assert(value && strstr(value, "\"code\":\"busy\""));
        pjd_free(value);
    }
    return state->stop;
}

static void progress(void *context, const char *stage, int64_t done, int64_t total, int64_t written) {
    State *state = context;
    assert(pthread_equal(state->caller, pthread_self()));
    assert(stage && *stage && 0 <= done && done <= total && 0 <= written);
}

int main(int argc, char **argv) {
    assert(argc == 4 || argc == 5);
    const char *version = pjd_kit_version();
    assert(version && !strcmp(version, argv[1]));
    State state = {pthread_self(), argc == 5, 0};
    char *value = pjd_call(argv[2], argv[3], progress, cancel, &state);
    assert(value && (!state.stop || state.checked));
    /* 上一个返回值在释放前仍可读取，失败不影响后面的调用。 */
    for (int i = 0; i < 32; i++) {
        char *ok = pjd_call("device-inspect", "{\"files\":[]}", NULL, NULL, NULL);
        assert(ok && !strcmp(ok, "{\"ok\":{\"files\":[]}}"));
        pjd_free(ok);
    }
    assert(!strcmp(version, pjd_kit_version()));
    fputs(value, stdout);
    pjd_free(value);
    return 0;
}
