#pragma once
#include <sys/system_properties.h>

// 翻译层可能只报出大小，栈底为零。只修正当前宿主栈，不处理切到客体栈的线程。
static void ext_emulator_stack(uint64_t *top, uint64_t size) {
    if (*top != size || !size) return;
    uintptr_t sp;
    __asm__ volatile("mov %0, sp" : "=r"(sp));
    if (sp < *top || dm_guest_as_contains(sp)) return;
    char qemu[PROP_VALUE_MAX];
    if (__system_property_get("ro.kernel.qemu", qemu) != 1 || *qemu != '1') return;

    FILE *maps = fopen("/proc/self/maps", "r");
    if (!maps) return;
    char line[512], perm[5];
    uintptr_t lo, hi;
    while (fgets(line, sizeof line, maps)) {
        if (sscanf(line, "%lx-%lx %4s", &lo, &hi, perm) != 3 || sp < lo || sp >= hi) continue;
        // 低端有保护区，高端可能与下一段合并。保留 pthread 给出的大小，整段必须可读写并包含 sp。
        if (!strncmp(perm, "rw", 2) && size <= hi - lo && sp - lo < size) {
            *top = lo + size;
            LOG("[stack] sp=%#lx maps=%#lx-%#lx stack=%#lx+%#lx", sp, lo, hi, lo, size);
        }
        break;
    }
    fclose(maps);
}
