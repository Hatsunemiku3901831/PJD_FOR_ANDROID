#pragma once
#include "dm_uc.h"

extern int ext_emulator_active;

// 翻译层缺 ESR 时只查池范围。另一线程可能正在放行或已经放行，由 release_page 判断是否重试。
static int ext_emulator_pool_write(void *addr, const ucontext_t *uc) {
    if (!ext_emulator_active || dm_uc_record(uc, ESR_MAGIC)) return 0;
    return nvn_dirty_tracked(addr, 1);
}
