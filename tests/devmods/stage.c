#include "../../features/stage-rate/native/PJDStage.h"
#include <assert.h>

int main(void) {
    for (int half = 0; half <= 1; ++half) {
        pjd_stage_half = half;
        for (int event = 3; event <= 6; ++event) {
            for (int value = 0; value <= 1; ++value) {
                uint64_t regs[20] = {0};
                regs[1] = value;
                pjd_stage_gate(regs, event);
                assert(regs[1] == half);
            }
        }
    }
    return 0;
}
