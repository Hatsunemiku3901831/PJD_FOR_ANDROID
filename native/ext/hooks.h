#pragma once
#include <stdint.h>

typedef void (*dm_hook_callback)(uint64_t *regs, int event);
void dm_hook_register(int code);
#ifndef DM_RELEASE
dm_hook_callback dm_hook_measure(int id);
#endif
void dm_hook_dispatch(int code, uint64_t *regs);
void dm_hook_set(int id, dm_hook_callback callback);
int dm_hook_present(int id);
