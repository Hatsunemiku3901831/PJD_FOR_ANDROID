#pragma once
#include "../../../../ext/menu.h"

enum { OVM_EXTRA = OVM_N };
const char *dm_menu_extra_label(void) __attribute__((weak));
void dm_menu_extra_action(void) __attribute__((weak));

static inline int ext_menu_row(int tab, int row) {
    return tab == 1 && row == OVM_PER_TAB && dm_menu_extra_label && dm_menu_extra_action;
}
