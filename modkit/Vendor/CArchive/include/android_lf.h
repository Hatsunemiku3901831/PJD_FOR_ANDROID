// 安卓 arm64 的 off_t 已经是 64 位，不需要重定向文件接口。
#pragma once
#include <sys/types.h>
_Static_assert(sizeof(off_t) == 8, "libarchive requires 64-bit file offsets");
