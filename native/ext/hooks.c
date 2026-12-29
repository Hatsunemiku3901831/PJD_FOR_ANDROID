#include "hooks.h"
#include "dm.h"
#include <sys/mman.h>
#include <unistd.h>

static dm_hook_callback callbacks[256];
static unsigned char present[256];

void dm_hook_register(int code) {
    if ((unsigned)code > 65535) die("hook code out of range %d", code);
    present[code & 255] = 1;
}

void dm_hook_set(int id, dm_hook_callback callback) {
    if ((unsigned)id > 255) die("hook number out of range %d", id);
    callbacks[id] = callback;
}

int dm_hook_present(int id) {
    return (unsigned)id <= 255 && present[id];
}

// 普通线程和客体线程都可能执行这些回调。每线程首次使用时分配，线程退出时释放。
enum { HOOK_STACK = 512 * 1024, HOOK_GUARD = 16384 };
static pthread_key_t stack_key;
static pthread_once_t stack_once = PTHREAD_ONCE_INIT;

static void release_stack(void *top) {
    munmap((uint8_t *)top - HOOK_STACK - HOOK_GUARD, HOOK_STACK + HOOK_GUARD);
}

static void init_stack_key(void) {
    if (pthread_key_create(&stack_key, release_stack)) die("hook stack key");
}

static uint8_t *stack_top(void) {
    pthread_once(&stack_once, init_stack_key);
    uint8_t *top = pthread_getspecific(stack_key);
    if (top) return top;
    uint8_t *base = mmap(NULL, HOOK_STACK + HOOK_GUARD, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANON, -1, 0);
    if (base == MAP_FAILED || mprotect(base, HOOK_GUARD, PROT_NONE)) die("hook stack mapping");
    top = base + HOOK_STACK + HOOK_GUARD;
    if (pthread_setspecific(stack_key, top)) die("hook stack registration");
    return top;
}

// x0、w1 原样进回调。把旧栈和返回地址放在新栈顶，回调不依赖客体栈剩余容量。
void dm_hook_call(uint64_t *regs, int event, dm_hook_callback fn, void *top);
__asm__(
    ".text\n"
    ".p2align 2\n"
    ".globl dm_hook_call\n"
    ".hidden dm_hook_call\n"
    "dm_hook_call:\n"
    "    mov x9, sp\n"
    "    mov sp, x3\n"
    "    stp x9, x30, [sp, #-16]!\n"
    "    blr x2\n"
    "    ldp x9, x30, [sp]\n"
    "    mov sp, x9\n"
    "    ret\n");

#ifndef DM_RELEASE
static unsigned char measured[256];
dm_hook_callback dm_hook_measure(int id) { measured[id] = 1; return callbacks[id]; }

uint32_t thr_cur_handle(void);
static void stack_report(int code, const uint8_t *top) {
    // 在原栈回读整片观察栈，每个线程和门号独立取峰值。按 16 字节对齐向上取整。
    static _Thread_local size_t peaks[256];
    static const uint8_t block[4096] = {[0 ... 4095] = 0xa5};
    const uint8_t *p = top - HOOK_STACK;
    while (p < top && !memcmp(p, block, sizeof block)) p += sizeof block;
    while (p < top && !memcmp(p, block, 16)) p += 16;
    size_t used = top - p;
    unsigned id = code & 255;
    if (used > peaks[id]) {
        peaks[id] = used;
        LOG("[hook-stack] tid=%d guest=%x gate=%u event=%d used=%zu free=%zu", gettid(),
            thr_cur_handle(), id, code >> 8, used, HOOK_STACK - used);
    }
}
#endif

void dm_hook_dispatch(int code, uint64_t *regs) {
    dm_hook_callback fn = callbacks[code & 255];
    if (!fn) return;
    // entry.S 的 800 字节帧紧邻改写块保存的 x29、x30，末尾 8 字节空闲。
    uintptr_t entry_sp = (uintptr_t)regs + 800;
    regs[99] = entry_sp;
    uint64_t fp = regs[29], lr = regs[30];
    uint8_t *top = stack_top();
    if ((uintptr_t)top - entry_sp <= HOOK_STACK) fn(regs, code >> 8);
    else {
#ifndef DM_RELEASE
        if (measured[code & 255]) memset(top - HOOK_STACK, 0xa5, HOOK_STACK);
#endif
        dm_hook_call(regs, code >> 8, fn, top);
#ifndef DM_RELEASE
        if (measured[code & 255]) stack_report(code, top);
#endif
    }
    // entry.S 不加载 x18。x29、x30 仍要恢复，尤其是返回改写块的链接地址。
    regs[29] = fp;
    regs[30] = lr;
}
