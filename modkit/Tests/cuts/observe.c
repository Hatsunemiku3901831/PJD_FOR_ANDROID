// 仅链接到 Linux 自制输入的 pjdmod 试验副本。记录实际成功的写入，包括 Foundation 的临时文件和删除。
// 进程只改自己的试验目录。父进程按记录编号重跑，中断时不执行 Swift defer。
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/sendfile.h>
#include <sys/stat.h>
#include <sys/time.h>
#include <unistd.h>

static const char *root;
static int at, ordinal;
__attribute__((constructor)) static void start(void) {
    root = getenv("PJD_CUT_ROOT");
    if (root) at = atoi(getenv("PJD_CUT_AT"));
}

static void note(const char *call, int dir, const char *name) {
    if (!root) return;
    int saved = errno;
    char path[PATH_MAX], link[64];
    if (!name || name[0] != '/') {
        snprintf(link, sizeof link, "/proc/self/fd/%d", dir);
        ssize_t n = readlink(dir == AT_FDCWD ? "/proc/self/cwd" : link, path, sizeof path - 1);
        if (n < 0) _exit(81);
        path[n] = 0;
        if (name) snprintf(path + n, sizeof path - n, "/%s", name);
        name = path;
    }
    size_t n = strlen(root);
    if (!strncmp(name, root, n) && (name[n] == '/' || !name[n])) {
        fprintf(stderr, "%d\t%s\t%s\n", ++ordinal, call, name + n);
        if (at == ordinal) _exit(86);
        if (-at == ordinal) {
            char token;
            if (read(atoi(getenv("PJD_CUT_PAUSE")), &token, 1) != 1) _exit(82);
        }
    }
    errno = saved;
}

#define AFTER(fn, fd, path) do { if (r >= 0) note(#fn, fd, path); return r; } while (0)
#define NEXT(fn) ((__typeof__(&fn))dlsym(RTLD_NEXT, #fn))

int open(const char *p, int flags, ...) {
    mode_t mode = 0;
    if (flags & O_CREAT) {
        va_list args;
        va_start(args, flags);
        mode = va_arg(args, mode_t);
        va_end(args);
    }
    int r = NEXT(open)(p, flags, mode);
    if (flags & (O_CREAT | O_TRUNC)) AFTER(open, r, NULL);
    return r;
}

int openat(int fd, const char *p, int flags, ...) {
    mode_t mode = 0;
    if (flags & O_CREAT) {
        va_list args;
        va_start(args, flags);
        mode = va_arg(args, mode_t);
        va_end(args);
    }
    int r = NEXT(openat)(fd, p, flags, mode);
    if (flags & (O_CREAT | O_TRUNC)) AFTER(openat, r, NULL);
    return r;
}

int mkstemp(char *p) {
    int r = NEXT(mkstemp)(p);
    AFTER(mkstemp, r, NULL);
}
ssize_t write(int fd, const void *buf, size_t bytes) {
    ssize_t r = NEXT(write)(fd, buf, bytes);
    if (fd > 2 && r > 0) note("write", fd, NULL);
    return r;
}
ssize_t pwrite(int fd, const void *buf, size_t bytes, off_t pos) {
    ssize_t r = NEXT(pwrite)(fd, buf, bytes, pos);
    AFTER(pwrite, fd, NULL);
}
ssize_t sendfile(int out, int in, off_t *pos, size_t count) {
    ssize_t r = NEXT(sendfile)(out, in, pos, count);
    if (r > 0) note("sendfile", out, NULL);
    return r;
}
int ftruncate(int fd, off_t len) {
    int r = NEXT(ftruncate)(fd, len);
    AFTER(ftruncate, fd, NULL);
}
int fsync(int fd) {
    int r = NEXT(fsync)(fd);
    AFTER(fsync, fd, NULL);
}
int mkdir(const char *p, mode_t mode) {
    int r = NEXT(mkdir)(p, mode);
    AFTER(mkdir, AT_FDCWD, p);
}
int rename(const char *from, const char *to) {
    int r = NEXT(rename)(from, to);
    AFTER(rename, AT_FDCWD, to);
}
int renameat(int fd, const char *from, int out, const char *to) {
    int r = NEXT(renameat)(fd, from, out, to);
    AFTER(renameat, out, to);
}
int unlink(const char *p) {
    int r = NEXT(unlink)(p);
    AFTER(unlink, AT_FDCWD, p);
}
int unlinkat(int fd, const char *p, int flags) {
    int r = NEXT(unlinkat)(fd, p, flags);
    AFTER(unlinkat, fd, p);
}
int rmdir(const char *p) {
    int r = NEXT(rmdir)(p);
    AFTER(rmdir, AT_FDCWD, p);
}

int chmod(const char *p, mode_t mode) {
    int r = NEXT(chmod)(p, mode);
    AFTER(chmod, AT_FDCWD, p);
}
int fchmod(int fd, mode_t mode) {
    int r = NEXT(fchmod)(fd, mode);
    AFTER(fchmod, fd, NULL);
}
int chown(const char *p, uid_t owner, gid_t group) {
    int r = NEXT(chown)(p, owner, group);
    AFTER(chown, AT_FDCWD, p);
}
int fchown(int fd, uid_t owner, gid_t group) {
    int r = NEXT(fchown)(fd, owner, group);
    AFTER(fchown, fd, NULL);
}
int futimens(int fd, const struct timespec when[2]) {
    int r = NEXT(futimens)(fd, when);
    AFTER(futimens, fd, NULL);
}
int utimes(const char *p, const struct timeval when[2]) {
    int r = NEXT(utimes)(p, when);
    AFTER(utimes, AT_FDCWD, p);
}
int link(const char *from, const char *to) {
    int r = NEXT(link)(from, to);
    AFTER(link, AT_FDCWD, to);
}
