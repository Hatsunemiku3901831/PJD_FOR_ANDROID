#include "overlay_layout.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

static int options;
int dm_menu_lan_available(void) { return options & 16 ? 0xff1 : 0; }
int dm_menu_external_size_available(void) { return options & 8; }
int dm_menu_audio_available(void) { return options & 4; }
int dm_menu_btn_available(void) { return options & 2; }
int dm_menu_mode_available(void) { return options & 1; }
float dm_overlay_scale(void) { return 1.0f; }

#ifdef WITH_ACTION
static int pressed;
const char *dm_menu_extra_label(void) { return "测试入口"; }
void dm_menu_extra_action(void) { ++pressed; }
#endif

// 逐行核对显示与手柄可选次序，滚动后点击每行的中心必须仍落在同一行。
static void check_tab(int tab, const int expected[], int count) {
    float panel[4], rect[4];
    ov_menu_rect(1280, 720, panel);
    assert(ov_menu_item(tab, 0) == OVM_TAB && ov_menu_item(tab, OVM_ROWS - 1) == OVM_RESUME);
    int index = 0;
    for (int i = 0; i < count; ++i) {
        if (expected[i] < 0) continue;
        int row = ov_menu_body_row(tab, index);
        assert(row > 0 && ov_menu_item(tab, row) == expected[i]);
        assert(ov_menu_body_index(tab, row) == index);
        float offset = ov_menu_scroll_reveal(tab, 0, row);
        assert(ov_menu_scroll_rowrect(panel, tab, offset, row, rect));
        assert(ov_menu_scroll_row_at(rect[0] + rect[2]/2, rect[1] + rect[3]/2, 1280, 720, tab, offset) == row);
        ++index;
    }
    assert(ov_menu_body_count(tab) == index && ov_menu_body_row(tab, index) == -1);
}

static void check_save_rows(void) {
    for (options = 0; options < 32; ++options) {
        int gamepad[] = {OVM_OVERLAY, OVM_TOUCH, options & 2 ? OVM_MENU_BTN : -1, OVM_OPACITY,
                         OVM_EDIT, OVM_ZONE, OVM_RUMBLE, OVM_PAD, options & 4 ? OVM_AUDIO : -1};
        int game[] = {OVM_FPS, OVM_SR, OVM_SHARP, OVM_DISPLAY, options & 1 ? OVM_MODE : -1,
                      options & 8 ? OVM_EXTERNAL_SIZE : -1,
#ifdef WITH_ACTION
                      OVM_EXTRA,
#endif
        };
        int counter[] = {OVM_ROW_FPS, OVM_ROW_SOC, OVM_ROW_BAT, OVM_ROW_DRV, OVM_ROW_GRAPH};
        int style[] = {OVM_POS, OVM_COLOUR, OVM_OUTLINE, OVM_SIZE};
        int lan[] = {OVM_LAN_ON, OVM_LAN_PS, OVM_LAN_IP, OVM_LAN_NAME, OVM_LAN_ROOM, OVM_LAN_LIST,
                     OVM_LAN_P0, OVM_LAN_P1, OVM_LAN_P2, OVM_LAN_P3, OVM_LAN_P4, OVM_LAN_P5, OVM_LAN_P6, OVM_LAN_P7};
        assert(ov_menu_item(1, 6) == -1 && ov_menu_item(1, 7) == -1);
        assert(ov_menu_tabs() == (options & 16 ? 5 : 4));
        check_tab(0, gamepad, sizeof gamepad / sizeof *gamepad);
        check_tab(1, game, sizeof game / sizeof *game);
        check_tab(2, counter, sizeof counter / sizeof *counter);
        check_tab(3, style, sizeof style / sizeof *style);
        check_tab(4, lan, options & 16 ? sizeof lan / sizeof *lan : 0);
    }
    puts("通过 32 种菜单配置，隐藏存档导入导出，其他行显示和触摸一致");
}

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
    puts("通过未登记动作时不显示扩展行");
#endif
    check_save_rows();
}
