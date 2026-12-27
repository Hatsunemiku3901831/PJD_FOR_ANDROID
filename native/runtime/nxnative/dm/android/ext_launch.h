#pragma once
#include <stdlib.h>
#include <string.h>

// 独占环境的测试会话不能让调试文件覆盖存档、成绩和模块设置。
static inline int ext_app_modules(void) {
    return getenv("EXT_APP_ENV_ONLY") != NULL;
}

static inline void ext_set_module_dir(char *path, size_t size) {
    const char *dir = getenv("EXT_APP_MODULES");
    if (dir) strlcpy(path, dir, size);
}
