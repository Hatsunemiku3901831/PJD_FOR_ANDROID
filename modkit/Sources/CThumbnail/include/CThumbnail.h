#pragma once
#include <stdint.h>

// 一格含透明边，132×68 RGBA8 原行序输入，输出 8976 字节 BC3 块。
void pjdfa_thumbnail_bc3(const uint8_t *rgba, uint8_t *blocks);
