#include "pjd_host.h"
#include "../../features/play-events/native/events.h"
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>

// 观察门在客体线程的独立栈上执行。沿用 GameRun 的文件监听，由主线程写会话。
void pjd_play_state(int playing) {
    char name[PATH_MAX];
    const char *session = getenv("PJD_SESSION");
    if ((size_t)snprintf(name, sizeof name, "%s.play", session) >= sizeof name)
        pjd_die("会话路径过长");
    FILE *file = fopen(name, "w");
    if (!file || fputc(playing ? '1' : '0', file) == EOF || fclose(file))
        pjd_die("无法记录演奏阶段 %s", name);
}
