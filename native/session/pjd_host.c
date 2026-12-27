#include "pjd_host.h"
#include "dm.h"
#include "../ext/hooks.h"
#include <stdarg.h>

void pjd_gate_set(int id, pjd_gate_callback callback) {
    dm_hook_set(id, callback);
}

int pjd_gate_present(int id) {
    return dm_hook_present(id);
}

static void message(const char *prefix, const char *format, va_list args) {
    flockfile(stderr);
    fprintf(stderr, "[dm] %9.3fs %s", dm_log_elapsed(), prefix);
    vfprintf(stderr, format, args);
    fputc('\n', stderr);
    funlockfile(stderr);
}

void pjd_log(const char *format, ...) {
    va_list args;
    va_start(args, format);
    message("", format, args);
    va_end(args);
}

_Noreturn void pjd_die(const char *format, ...) {
    va_list args;
    va_start(args, format);
    message("FATAL ", format, args);
    va_end(args);
    abort();
}

uintptr_t pjd_main_base(void) {
    uintptr_t base = 0;
    for (int i = 0; i < g_nmod; ++i) {
        if (strcmp(g_mod[i].name, "main")) continue;
        if (base) pjd_die("duplicate main");
        base = (uintptr_t)g_mod[i].base;
    }
    return base;
}

const char *pjd_main_build(void) {
    return dm_main_build();
}

uintptr_t pjd_guest_sp(const uint64_t *regs) {
    // 闸门前改写块已压入客体的 x29、x30。
    return regs[99] + 2 * sizeof(uint64_t);
}
