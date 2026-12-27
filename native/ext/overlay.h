#pragma once

// 先读上游头，再由宿主生成的两张布局替换。没有扩展表时保留默认布局与主题。
#include "android_profile.h"
#if __has_include("ext_overlay_table.h")
#include "ext_overlay_table.h"
#define EXT_PAD 1
#else
#define EXT_PAD 0
#endif
#include "overlay_layout.h"

static inline int ext_silent_stick(const ov_ctl *c) {
    return EXT_PAD && dm_overlay_stick_zone() && (c->kind == OV_STICK_L || c->kind == OV_STICK_R);
}

// 半屏与圆圈切换时，静态轮廓也要重画。上游原本只刷新设置面板。
static inline void ext_sync_stick_zone(int *drawn_version) {
    static int previous;
    int zone = dm_overlay_stick_zone();
    if (zone != previous) *drawn_version = -1;
    previous = zone;
}
