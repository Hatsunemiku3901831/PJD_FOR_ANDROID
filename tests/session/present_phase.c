// 节拍对齐：余量收到目标附近，屏幕周期只在相差不到 1% 时取代游戏周期。
#include "ext_present_phase.h"
#include <assert.h>
#include <stdlib.h>

static int64_t settle(int64_t slack, int64_t refresh, int frames) {
    while (frames--) {
        ext_phase_sample(slack, refresh);
        assert(llabs(ext_present_nudge()) <= 100000);
        slack -= ext_present_nudge();
    }
    return slack;
}

int main(void) {
    assert(ext_phase_period(16666666, 16662000) == 16662000);
    assert(ext_phase_period(16666666, 8331000) == 16662000);
    assert(ext_phase_period(16666666, 11111000) == 16666666);
    assert(ext_phase_period(8333333, 16662000) == 8333333);
    int64_t early = settle(30000000, 16666666, 900), late = settle(0, 16666666, 900);
    assert(early > 5000000 && early < 7000000);
    assert(late > 5000000 && late < 7000000);
    int64_t fast = settle(30000000, 8333333, 900);
    assert(fast > 2500000 && fast < 3500000);
    return 0;
}
