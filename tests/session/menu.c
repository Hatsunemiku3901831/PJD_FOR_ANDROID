#include "overlay_layout.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

int dm_menu_lan_available(void) { return 0; }
int dm_menu_external_size_available(void) { return 0; }
int dm_menu_audio_available(void) { return 0; }
int dm_menu_btn_available(void) { return 0; }
int dm_menu_mode_available(void) { return 0; }

#ifdef WITH_ACTION
static int pressed;
const char *dm_menu_extra_label(void) { return "测试入口"; }
void dm_menu_extra_action(void) { ++pressed; }
#endif

int main(void) {
    int count = 0;
    for (int tab = 0; tab < OVM_TABS; ++tab) {
        for (int row = 0; row < OVM_ROWS; ++row) {
            if (ov_menu_item(tab, row) == OVM_EXTRA) {
                assert(tab == 1 && row == OVM_PER_TAB);
                assert(ov_menu_body_row(tab, ov_menu_body_count(tab) - 1) == row);
                ++count;
            }
        }
    }
#ifdef WITH_ACTION
    assert(count == 1 && !strcmp(dm_menu_extra_label(), "测试入口"));
    dm_menu_extra_action();
    assert(pressed == 1);
    puts("通过游戏页末行文字和动作");
#else
    assert(!count);
    puts("通过没有扩展时菜单不变");
#endif
}
