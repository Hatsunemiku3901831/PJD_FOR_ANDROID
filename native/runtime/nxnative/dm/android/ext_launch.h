#pragma once
#include <stdlib.h>
#include <string.h>

// 应用指定了核验过的模块目录时，启动参数也只取自应用。
static inline const char *ext_app_modules(void) {
    return getenv("EXT_APP_MODULES");
}

static inline void ext_set_module_dir(char *path, size_t size) {
    const char *dir = ext_app_modules();
    if (dir) strlcpy(path, dir, size);
}
