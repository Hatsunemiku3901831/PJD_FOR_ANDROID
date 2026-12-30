#include "pjd_host.h"
#include "font.h"
#include "../../features/autoplay/native/autoplay.h"
#include "../../features/stage-rate/native/PJDStage.h"
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

void pjd_scores_start(const char *database);

static const char *play_required(const char *key) {
    const char *value = getenv(key);
    if (!value || !*value) pjd_die("缺少会话环境变量 %s", key);
    return value;
}

static void play_path(const char *key, const char *data, int isolated, const char *name) {
    char path[PATH_MAX];
    int n = snprintf(path, sizeof path, "%s%s/%s", data, isolated ? "/test" : "", name);
    if (n < 0 || (size_t)n >= sizeof path || strcmp(play_required(key), path))
        pjd_die("会话模式与 %s 路径不符，需要 %s", key, path);
}

static PlayHandler play_mode(const char *mode, const char *delay) {
    PlayHandler handler = {0};
    if (strcmp(delay, "0") && (strcmp(delay, "60") || strcmp(mode, "input")))
        pjd_die("PJD_DELAY_MS 仅输入模式允许设为 60");
    if (!strcmp(mode, "judge")) handler = autoplay_judge();
#ifndef DM_RELEASE
    else if (!strcmp(mode, "input")) handler = autoplay_input(atoi(delay));
#endif
    else if (strcmp(mode, "off")) pjd_die("未知的 PJD_AUTOPLAY 模式 %s", mode);
    return handler;
}

#ifndef DM_RELEASE
// 只有调试入口显式启动的隔离测试可以在选曲时换模式。一次演奏期间不再读控制参数。
static PlayHandler play_next(void) {
    const char *mode = play_required("PJD_AUTOPLAY");
    const char *delay = play_required("PJD_DELAY_MS");
    PlayHandler handler = play_mode(mode, delay);
    pjd_log("[play] controls autoplay=%s delay=%s", mode, delay);
    return handler;
}
#endif

void dm_session_start(void) {
    const char *data = play_required("PJD_DATA");
    const char *mode = play_required("PJD_AUTOPLAY");
    const char *test = play_required("PJD_PLAY_TEST");
    const char *delay = play_required("PJD_DELAY_MS");
    if (strcmp(test, "0") && strcmp(test, "1")) pjd_die("PJD_PLAY_TEST 只接受 0 或 1");
    int isolated = !strcmp(test, "1") || strcmp(mode, "off");
    play_path("DM_SAVE", data, isolated, "save");
    play_path("PJD_RECORDS", data, isolated, "records.sqlite3");
    play_path("PJD_SESSION", data, isolated, "session");
    pjd_font_start(getenv("PJD_LAYER"));
    PlayBegin begin = NULL;
#ifndef DM_RELEASE
    const char *script = getenv("PJD_SCRIPTED_PLAY");
    if (!strcmp(test, "1") && script && !strcmp(script, "1")) begin = play_next;
#endif
    PlayHandler handler = play_mode(mode, delay);
    pjd_scores_start(getenv("PJD_RECORDS"));
    play_events_install(handler, begin);
    const char *stage = getenv("PJD_STAGE_HZ");
    if (stage) {
        int stage_hz = atoi(stage), game_hz = atoi(play_required("DM_PRESENT_HZ"));
        pjd_stage_half = game_hz > stage_hz;
        pjd_gate_set(PJD_STAGE_GATE, pjd_stage_gate);
        pjd_log("[stage] 3D %d Hz, game %d Hz", stage_hz, game_hz);
    }
    pjd_log("[play] session autoplay=%s delay=%s test=%s isolated=%d pid=%d", mode, delay, test, isolated, getpid());
}
