#pragma once

#include "../devmods/nvn/PJDFontTable.h"
#include "font_glyphs.h"

enum { FONT_SIDE = 4096, FONT_CELL = 40, FONT_BYTES = 1600, FONT_EXTRA = 54 };
#define FONT_COUNT (sizeof font_codes / sizeof *font_codes)

static int font_code_index(unsigned code) {
    for (unsigned i = 0; i < FONT_COUNT; ++i)
        if (font_codes[i] == code) return (int)i;
    return -1;
}

static void font_destination(const pjd_font_table *t, size_t index, int *x, int *y) {
    if (index < t->cell_count) {
        *x = t->cells[index][2];
        *y = t->cells[index][3];
    } else {
        *x = (int)(index - t->cell_count) * 76;
        *y = 1512;
    }
}

static int font_validate(const pjd_font_table *t) {
    for (size_t i = 0; i < t->cell_count + t->point_count; ++i) {
        if (i < t->cell_count) {
            for (int j = 0; j < 4; ++j) {
                int n = t->cells[i][j];
                if (n % 4 || n > FONT_SIDE - FONT_CELL) return i + 1;
            }
        } else {
            size_t k = i - t->cell_count;
            if (k >= FONT_EXTRA || font_code_index(t->points[k]) < 0) return i + 1;
            for (size_t j = 0; j < k; ++j) if (t->points[j] == t->points[k]) return i + 1;
        }
        // 源格按 38 像素间距向外取整，相邻格可共用一列压缩块。只禁止目标重叠。
        int x, y;
        font_destination(t, i, &x, &y);
        for (size_t j = 0; j < i; ++j) {
            int u, v;
            font_destination(t, j, &u, &v);
            if (abs(x - u) < FONT_CELL && abs(y - v) < FONT_CELL) return i + 1;
        }
    }
    return 0;
}
