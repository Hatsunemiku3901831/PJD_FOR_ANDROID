#pragma once

// 与 Bionic 一致，文件名使用 UTF-8，不依赖进程或线程的 locale。
static inline const char *locale_charset(void) { return "UTF-8"; }
