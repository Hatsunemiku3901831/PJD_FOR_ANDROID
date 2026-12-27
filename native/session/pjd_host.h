#pragma once
#include <stdint.h>

typedef void (*pjd_gate_callback)(uint64_t *regs, int event);

void pjd_gate_set(int id, pjd_gate_callback callback);
int pjd_gate_present(int id);
void pjd_log(const char *format, ...) __attribute__((format(printf, 1, 2)));
_Noreturn void pjd_die(const char *format, ...) __attribute__((format(printf, 1, 2)));
uintptr_t pjd_main_base(void);
const char *pjd_main_build(void);
uintptr_t pjd_guest_sp(const uint64_t *regs);
