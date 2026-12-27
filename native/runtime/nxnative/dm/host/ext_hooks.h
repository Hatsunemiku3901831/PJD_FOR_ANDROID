#pragma once

enum { EXT_HOOK = 0x10000 };
void dm_hook_register(int code) __attribute__((weak));
void dm_hook_dispatch(int code, uint64_t *regs) __attribute__((weak));

static inline int ext_gate_kind(const char *kind, int code) {
    if (strcmp(kind, "hook") || !dm_hook_register || !dm_hook_dispatch) return -1;
    dm_hook_register(code);
    return EXT_HOOK;
}
