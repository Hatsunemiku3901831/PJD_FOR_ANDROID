#ifdef _MSC_VER
#define __attribute__(ignored)
#endif
#include "../../features/thumb-sets/native/thumb_sets.h"
#include <assert.h>
#include <stdarg.h>

#include "thumbnail_vectors.h"

static int enabled;
static pjd_gate_callback callback;

int pjd_gate_present(int id) { assert(id == 25); return enabled; }
void pjd_gate_set(int id, pjd_gate_callback fn) { assert(id == 25); callback = fn; }
void pjd_log(const char *format, ...) { (void)format; }
_Noreturn void pjd_die(const char *format, ...) {
    va_list args;
    va_start(args, format);
    vfprintf(stderr, format, args);
    va_end(args);
    exit(1);
}

static void check(int event, size_t groups) {
    uint64_t regs[] = {71, 321};
    callback(regs, event);
    const struct thumb_range *span = (const void *)(uintptr_t)regs[0];
    assert(regs[1] == 321 && span->begin[0] == 71);
    assert((size_t)(span->end - span->begin) == groups);
    if (groups > 1) assert(span->begin[1] == 73 && span->begin[2] == 75);
}

int main(void) {
    pjd_thumb_start(NULL, NULL, 0);
    assert(!callback);
    enabled = 1;
    pjd_thumb_start(NULL, NULL, 0);
    check(1, 1);
    check(2, 1);
    fixture();
    unsigned char active[PJD_PV_MAX + 1] = {0,1,1,1,1};
    active[15061] = 1;
    assert(thumb_kind("SPR_SEL_PVTMB_15061", active) == THUMB_MATCH);
    assert(thumb_kind("SPR_SEL_PVTMB_15061_EX", active) == THUMB_MATCH);
    size_t n = thumb_index(db, names, active);
    assert(n == 2);
    thumb_prepare(n);
    for (int i = 0; i < 2; ++i) {
        uint64_t other[] = {(uintptr_t)db};
        callback(other, 3);
        check(1, 3);
        for (int j = 0; j < 10; ++j) {
            check(2, 3);
            callback(other, 2);
            assert(other[0] == (uintptr_t)db);
            check(1, 1);
        }
    }
    puts("thumb-sets OK");
    return 0;
}
