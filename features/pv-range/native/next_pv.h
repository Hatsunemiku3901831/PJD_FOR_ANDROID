#pragma once

// 原版范围逐号枚举。高号只查本轮歌单，末尾返回排他上界。
static unsigned pjd_next_pv(unsigned pv, const unsigned char *active) {
    if (pv < 1000) return pv;
    while (pv <= PJD_PV_MAX && !active[pv]) ++pv;
    return pv;
}
