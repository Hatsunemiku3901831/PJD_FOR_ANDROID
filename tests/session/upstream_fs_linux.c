// 仅用来在 WSL 的 x86_64 上跑上游 t_fs.c，不编进产品。
#include "hle.h"
#include <mach/mach.h>
#include <sys/clonefile.h>
#include <sys/wait.h>
#include <fcntl.h>
#include <errno.h>
#include <unistd.h>

// 上游用例直接调用 C 函数，无需生成 ARM64 换栈入口。
#undef HLE_FORCE_BIG
#define HLE_FORCE_BIG(mangled, why, ret, cname, ...) static ret cname(__VA_ARGS__)
#define MACH_PORT_NULL 0
#if __has_include("tests/t_common_stub.c")
#include "tests/t_common_stub.c"
#else
double dm_log_elapsed(void) { return 0; }
#endif
#include "tests/t_fs.c"

int clonefile(const char *from, const char *to, uint32_t flags) {
    if (flags) abort();
    pid_t child = fork();
    if (child < 0) return -1;
    if (!child) {
        execlp("cp", "cp", "-a", "--", from, to, (char *)NULL);
        _exit(127);
    }
    int status;
    if (waitpid(child, &status, 0) < 0) return -1;
    if (status) { errno = EIO; return -1; }
    return 0;
}

int renamex_np(const char *from, const char *to, unsigned flags) {
    if (flags != RENAME_SWAP) abort();
    return renameat2(AT_FDCWD, from, AT_FDCWD, to, RENAME_EXCHANGE);
}

// 正常文件读写用不到 Mach 地址诊断。若用到，不能伪造成功。
mach_port_t mach_task_self(void) { abort(); }
kern_return_t vm_region_64(task_t task, vm_address_t *addr, vm_size_t *size, vm_region_flavor_t flavor,
                           vm_region_info_t info, mach_msg_type_number_t *count, mach_port_t *obj) { abort(); }
