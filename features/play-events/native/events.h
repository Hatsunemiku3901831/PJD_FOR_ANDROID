#pragma once
#include <stdint.h>

// 仅判定模式替换返回值。事件层独立拥有门，未装处理器时也能观察游戏。
typedef struct {
    void (*judge)(uint64_t *result, uintptr_t note, unsigned kind, float remaining, float window);
    void (*reset)(void);
} PlayHandler;

typedef PlayHandler (*PlayBegin)(void);
void play_events_install(PlayHandler handler, PlayBegin begin);
void pjd_play_state(int playing);
