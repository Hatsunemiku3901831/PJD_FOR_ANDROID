#include "dm.h"
#include "pjd_host.h"
#include "../../native/devmods/host/PJDNames.h"
#include <sys/mman.h>

#define CHECK(x) do { if (!(x)) { fprintf(stderr, "observe.c:%d  %s\n", __LINE__, #x); exit(1); } } while (0)
#define SITE(name) extern const char name[], name##_return[]
#define REGISTER(name, code) gate_register((uintptr_t)name##_return, "hook", code, 0)
SITE(first);
SITE(second);
SITE(third);
SITE(nested);
SITE(minimum);
SITE(maximum);
SITE(vacant);
SITE(original_obs);
SITE(stress);
typedef struct { uint64_t before[100], after[100]; } sample_t;
void probe(sample_t *, uint64_t, const char *);
void guest_probe(void (*)(void), void *);
void gate_register(uint64_t, const char *, int, uint64_t);
uintptr_t dm_bigstack_top(uintptr_t);
uint64_t dm_bigstack_call(uint64_t (*fn)(void *), void *arg);

static uint8_t image[16];
module_t g_mod[MAX_MOD] = {
    {.name = "other", .build_id = "unrelated"},
    {.name = "main", .base = image, .build_id = "0123456789abcdef0123456789abcdef"}
};
int g_nmod = 2;
static uint8_t *guest;
enum { GUEST_SIZE = 64 * 1024, STACK_SIZE = 512 * 1024 };
static _Thread_local int probes;
int dm_guest_as_contains(uintptr_t address) {
    ++probes;
    return address - (uintptr_t)guest < GUEST_SIZE;
}
double dm_log_elapsed(void) { return 0; }
uint32_t thr_cur_handle(void) { return 0; }
uint64_t now_ns(void) { abort(); }
uint64_t guest_ns(void) { abort(); }
void guest_clock_read_wait(void) { abort(); }
void dm_thread_returned(void) { abort(); }
void thr_svc_enter(uint64_t *regs, uint64_t pc) { abort(); }
void thr_svc_leave(void) { abort(); }
void dm_spin_wait(uint64_t gate, uint64_t site) { abort(); }
uint64_t svc_dispatch(int num, uint64_t *regs, uint64_t pc) { abort(); }

static _Thread_local int calls;
static _Thread_local uintptr_t outer;
static _Thread_local uint64_t serial;
static int legacy_calls;
static uintptr_t old_top;

static uint64_t old_entry(void *arg) {
    return old_top - (uintptr_t)&arg < STACK_SIZE;
}

static void old_gate(const uint64_t *regs) {
    CHECK(regs[19] == 19);
    ++legacy_calls;
}

// 从同布局门帧恢复衣装和配饰名参数，写入点由宿主接口给出。
static void names_sp(void) {
    uint64_t frame[128] = {0};
    frame[99] = (uintptr_t)&frame[100];
    CHECK(pjd_guest_sp(frame) == frame[99] + 16);
    for (int kind = 1; kind <= 2; ++kind) {
        uint32_t *field = (uint32_t *)(pjd_guest_sp(frame) + (kind == 1 ? 0xb0 : 0x88));
        *field = 769;
        pjd_names[kind][769] = kind == 1 ? "module" : "item";
        frame[0] = 0;
        pjd_name_gate(frame, kind);
        CHECK(frame[0] == (uintptr_t)pjd_names[kind][769]);
    }
}

static void compare(const char *site, int writes, int count) {
    sample_t sample;
    int prior = calls;
    probe(&sample, serial, site);
    CHECK(calls == prior + count);
    uint64_t *expected = sample.before;
    CHECK(expected[1] == expected[99] && expected[3] == serial);
    CHECK(expected[0] == 100 && expected[19] == 19);
    CHECK(expected[96] == 0x60000000 && expected[97] == 9 && expected[98] == 0x400000);
    if (site == vacant) expected[17] += 7;  // 模拟被搬到门后的原指令
    if (writes) {
        expected[0] = 0xfeed;
        expected[19] = 119;
        expected[48] = 0x1234;
        expected[49] = 0x5678;
        expected[96] = 0xa0000000;
        expected[97] = 1;
        expected[98] = 0x800000;
    }
    for (int i = 0; i < 100; ++i) CHECK(expected[i] == sample.after[i]);
}

static void validate(const uint64_t *regs) {
    CHECK(pjd_guest_sp(regs) == regs[1] && regs[99] == regs[1] - 16);
    CHECK(*(const uint64_t *)regs[99] == regs[29] && regs[29] == 29);
    CHECK(regs[3] == serial && regs[0] == 100 && regs[19] == 19);
    CHECK(regs[48] == 0x0909090909090909ull && regs[95] == 0x2020202020202020ull);
    CHECK(regs[96] == 0x60000000 && regs[97] == 9 && regs[98] == 0x400000);
    ++calls;
}

__attribute__((noinline)) static void deep_call(void) {
    volatile uint8_t scratch[400 * 1024];
    for (size_t i = 0; i < sizeof scratch; i += 4096) scratch[i] = (uint8_t)(i / 4096);
    for (size_t i = 0; i < sizeof scratch; i += 4096) CHECK(scratch[i] == i / 4096);
}

static void inner(uint64_t *regs, int event) {
    validate(regs);
    uintptr_t here = (uintptr_t)&regs;
    CHECK(event == 0 && here < regs[99] && regs[99] < outer && outer - here < 8192);
}

static void observe(uint64_t *regs, int event) {
    volatile uint64_t marker = 0xabcdef;
    validate(regs);
    uintptr_t here = (uintptr_t)&marker, sp = pjd_guest_sp(regs);
    CHECK(here > sp || sp - here > STACK_SIZE);  // 三类线程都切离原栈
    if (event == 1) {
        deep_call();
    } else if (event == 15) {
        regs[0] = 0xfeed;
        regs[19] = 119;
        regs[48] = 0x1234;
        regs[49] = 0x5678;
        regs[96] = 0xa0000000;
        regs[97] = 1;
        regs[98] = 0x800000;
        regs[18] = regs[29] = regs[30] = regs[99] = 0;  // 对只读槽写入不应影响返回
    } else {
        CHECK(event == 16 && !outer);
        outer = here;
        compare(nested, 0, 1);
        CHECK(marker == 0xabcdef && sp == pjd_guest_sp(regs));
        outer = 0;
    }
}

static void low(uint64_t *regs, int event) { validate(regs); CHECK(event == 0); }
static void high(uint64_t *regs, int event) { validate(regs); CHECK(event == 255); }
static void stress_read(uint64_t *regs, int event) { validate(regs); CHECK(event == 3); }

static void run_cases(void) {
    probes = 0;
    compare(first, 0, 1);
    compare(second, 1, 1);
    compare(third, 0, 2);
    compare(vacant, 0, 0);
    CHECK(!probes);
}

static void guest_cases(void) {
    CHECK(dm_bigstack_call(old_entry, NULL) == 1);
    run_cases();
}

static void *small_guest(void *unused) {
    old_top = dm_bigstack_top((uintptr_t)guest);
    CHECK(old_top && dm_bigstack_call(old_entry, NULL) == 0);
    guest_probe(guest_cases, guest + GUEST_SIZE);
    return NULL;
}

static void *ordinary(void *unused) {
    run_cases();
    return NULL;
}

static pthread_barrier_t ready;
static void *worker(void *id) {
    pthread_barrier_wait(&ready);
    for (int i = 0; i < 100000; ++i) {
        serial = ((uint64_t)(uintptr_t)id << 32) | i;
        compare(stress, 0, 1);
    }
    CHECK(calls == 100000 && !probes);
    return NULL;
}

int main(void) {
    names_sp();
    CHECK(pjd_main_base() == (uintptr_t)image && !strcmp(pjd_main_build(), g_mod[1].build_id));
    CHECK(!pjd_gate_present(18));
    REGISTER(first, 274);
    REGISTER(second, 3858);
    REGISTER(third, 4114);
    REGISTER(nested, 19);
    REGISTER(minimum, 0);
    REGISTER(maximum, 65535);
    REGISTER(vacant, 22);
    REGISTER(stress, (3 << 8) | 23);
    CHECK(pjd_gate_present(18) && pjd_gate_present(19) && !pjd_gate_present(21));
    CHECK(pjd_gate_present(0) && pjd_gate_present(255) && !pjd_gate_present(256));
    CHECK(!gate_obs_present(19));
    gate_register((uintptr_t)original_obs_return, "obs", 19, 0);
    gate_obs_set(19, old_gate);
    compare(original_obs, 0, 0);
    CHECK(legacy_calls == 1);
    compare(first, 0, 0);
    pjd_gate_set(18, observe);
    pjd_gate_set(19, inner);
    pjd_gate_set(0, low);
    pjd_gate_set(255, high);
    pjd_gate_set(23, stress_read);
    compare(minimum, 0, 1);
    compare(maximum, 0, 1);
    run_cases();
    puts("通过主线程、寄存器和标志位、门 0/18/19/255、事件 0/1/15/16/255、未登记回调、嵌套、原观察门");
    guest = mmap(NULL, GUEST_SIZE, PROT_READ | PROT_WRITE, MAP_ANONYMOUS | MAP_PRIVATE, -1, 0);
    CHECK(guest != MAP_FAILED);
    pthread_t threads[8];
    CHECK(!pthread_create(threads, NULL, small_guest, NULL));
    CHECK(!pthread_join(threads[0], NULL));
    CHECK(!pthread_create(threads, NULL, ordinary, NULL));
    CHECK(!pthread_join(threads[0], NULL));
    CHECK(!munmap(guest, GUEST_SIZE));
    puts("通过 64 KiB 客体栈、普通线程、每种线程用 400 KiB 回调栈");
    CHECK(!pthread_barrier_init(&ready, NULL, 8));
    for (uintptr_t i = 0; i < 8; ++i) CHECK(!pthread_create(&threads[i], NULL, worker, (void *)(i + 1)));
    for (int i = 0; i < 8; ++i) CHECK(!pthread_join(threads[i], NULL));
    CHECK(!pthread_barrier_destroy(&ready));
    pjd_gate_set(18, NULL);
    CHECK(pjd_gate_present(18));
    compare(third, 0, 0);
    puts("通过 8 线程各 100000 次完整寄存器对照，编号和各线程数据未串值");
    return 0;
}
