#pragma once

// 运行层的存档操作不带成绩库，完整备份由游戏停止后的管理器处理。
static inline int ext_menu_hidden(int item) {
#if __has_include("ext_sources.h")
    return item == OVM_EXPORT || item == OVM_IMPORT;
#else
    (void)item;
    return 0;
#endif
}
