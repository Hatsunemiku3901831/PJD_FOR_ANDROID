// 取自旧工程 96b04b0 的 romfs_image.c。直接调用运行层文件接口，不启动游戏。
#include "hle.h"
#include <stdarg.h>
#include <sys/wait.h>
#include <unistd.h>

struct dm_flags g_flag;
uint64_t g_t0_ns;
double dm_log_elapsed(void) { return 0; }
uint64_t now_ns(void) { return 0; }
void dm_guest_write_prepare(void *addr, size_t len) { (void)addr; (void)len; }

static const char *expected_error;
static int root_warning, missing_target;

static void test_log(const char *fmt, ...) {
    char line[4096];
    va_list args; va_start(args, fmt);
    vsnprintf(line, sizeof line, fmt, args);
    va_end(args);
    fprintf(stderr, "%s\n", line);
    if (strstr(line, "DM_ROMFS_OVERLAY: dropped 1 roots")) root_warning++;
    if (strstr(line, "gone")) missing_target++;
}

static _Noreturn void test_die(const char *fmt, ...) {
    char message[1280];
    va_list args; va_start(args, fmt);
    vsnprintf(message, sizeof message, fmt, args);
    va_end(args);
    if (expected_error && strstr(message, expected_error)) _exit(0);
    fprintf(stderr, "%s\n", message);
    _exit(1);
}
#undef die
#define die test_die
#undef LOG
#define LOG test_log
#undef HLE_FORCE_BIG
#define HLE_FORCE_BIG(mangled, why, ret, cname, ...) static ret cname(__VA_ARGS__)
#include "hle_fs.c"
#include "hle_misc.c"

#define CHECK(expr) do { if (!(expr)) test_die("romfs_image.c:%d  %s", __LINE__, #expr); } while (0)
enum { BLOCK_SIZE = 4352 };

static void put(const char *name, const void *data, size_t size) {
    int fd = open(name, O_WRONLY | O_CREAT | O_EXCL, 0600);
    CHECK(fd >= 0);
    CHECK(write(fd, data, size) == (ssize_t)size);
    CHECK(!close(fd));
}

static void fixtures(void) {
    const char *dirs[] = {"work", "work/aoc", "work/aoc/4", "work/aoc/7", "work/aoc/7/data", "work/aoc/7/data/sub",
                          "work/first", "work/first/data", "work/second", "work/second/data", "work/base",
                          "work/files", "work/files/ba", "work/applied", "work/applied/7", "work/applied/7/out"};
    for (size_t i = 0; i < sizeof dirs / sizeof *dirs; i++) CHECK(!mkdir(dirs[i], 0700));
    uint8_t block[BLOCK_SIZE];
    for (size_t i = 0; i < sizeof block; i++) block[i] = (uint8_t)i;
    put("work/aoc/7/data/block", block, sizeof block);
    put("work/aoc/7/data/key", "base", 4);
    put("work/aoc/7/data/zero", "", 0);
    put("work/aoc/7/data/sub/leaf", "leaf", 4);
    CHECK(!mkdir("work/aoc/4/data", 0700));
    put("work/aoc/4/data/key", "wrong", 5);
    put("work/first/data/key", "first", 5);
    put("work/first/data/a", "A", 1);
    put("work/second/data/key", "second", 6);
    put("work/second/data/b", "BB", 2);
    put("work/base/a-b", "bottom", 6);
    put("work/files/ba/ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad", "abc", 3);
    put("work/applied/7/out/dot", "", 0);
    put("work/applied/7/out/key", "first", 5);
    CHECK(!rename("files.map", "work/applied/7/files.map"));

    uint8_t image[8192]; FILE *src = fopen("fixture.img", "rb");
    CHECK(src);
    size_t n = fread(image, 1, sizeof image, src);
    CHECK(feof(src) && n > BLOCK_SIZE && !fclose(src));
    put("work/aoc/9.img", image, n);
    put("work/aoc/4.img", image, n);
    put("work/aoc/1.img.part", image, n);
    put("work/cut.img", image, n - 1);
    image[0] = 'X';
    put("work/header.img", image, n);
    image[0] = 'D';
    uint64_t index; memcpy(&index, image + 8, sizeof index);
    CHECK(index < n - 24);
    // 测试输入按格式页写，不能跟着读取器内部的结构一起变。
    struct __attribute__((packed)) fixture_entry {
        uint64_t a, b;
        uint32_t name;
        uint16_t nlen;
        uint8_t type, flags;
    } *entry = (struct fixture_entry *)(image + index);
    _Static_assert(sizeof *entry == 24, "DMROMFS1 entry");
    entry[0].type = ENT_FILE;   // A file cannot be the root, even with an intact header.
    put("work/index.img", image, n);
    entry[0].type = ENT_DIR;
    uint64_t first = entry[1].a;
    entry[1].a = 1;  // data 目录的第一个孩子指回自身。
    put("work/cycle.img", image, n);
    entry[1].a = first;
    uint64_t block_offset = entry[first].a;
    entry[first].a = index - 1;
    put("work/range.img", image, n);
    entry[first].a = block_offset;

    // Place the first file across 4 GiB and the index above it. A sparse hole avoids copying a real multi-GB image.
    const uint64_t gap = (1ull << 32) - 32 - 256;
    uint64_t end = index + gap, count;
    memcpy(&count, image + 24, sizeof count);
    memcpy(image + 8, &end, sizeof end);
    for (uint64_t i = 1; i < count; i++) if (entry[i].type) entry[i].a += gap;
    put("work/wide.img", image, 32);
    int fd = open("work/wide.img", O_WRONLY);
    CHECK(fd >= 0 && pwrite(fd, image + 32, n - 32, gap + 32) == (ssize_t)(n - 32) && !close(fd));
}

static void text_file(const char *path, const char *text) {
    uint64_t h; int64_t size; char buf[16]; size_t got;
    CHECK(h_fs_OpenFile(&h, path, MODE_READ) == RES_OK);
    CHECK(h_fs_GetFileSize(&size, h) == RES_OK && size == (int64_t)strlen(text));
    CHECK(h_fs_ReadFile(&got, h, 0, buf, sizeof buf) == RES_OK && got == strlen(text));
    CHECK(!memcmp(buf, text, got));
    h_fs_CloseFile(h);
}

static void shared_fd(const char *path) {
    struct stat image, file; struct dirent *e; int count = 0;
    DIR *fds = opendir("/proc/self/fd");
    CHECK(fds && !stat(path, &image));
    while ((e = readdir(fds))) {
        if (e->d_name[0] == '.') continue;
        CHECK(!fstat(atoi(e->d_name), &file));
        if (image.st_dev == file.st_dev && image.st_ino == file.st_ino) count++;
    }
    closedir(fds);
    CHECK(count == 1);
}

// 开关只在进程第一次打开时读取。每种模式独立开进程，两条路径交替读。
static void fslog(int hash) {
    pid_t child = fork();
    CHECK(child >= 0);
    if (!child) {
        const char *log = hash ? "work/reads-hash.tsv" : "work/reads.tsv";
        setenv("DM_FSLOG", log, 1);
        if (hash) setenv("DM_FSLOG_HASH", "1", 1);
        else unsetenv("DM_FSLOG_HASH");
        setenv("DM_ROMFS", "work/aoc/7", 1);
        CHECK(h_fs_MountRom1("loose") == RES_OK);
        setenv("DM_ROMFS", "fixture.img", 1);
        CHECK(h_fs_MountRom1("rom") == RES_OK);
        const char *paths[] = {"loose:/data/block", "rom:/data/block", "loose:/data/key", "rom:/data/key"};
        uint64_t handles[4]; char bytes[80], expected[256], line[256];
        for (int i = 0; i < 4; i++) CHECK(h_fs_OpenFile(&handles[i], paths[i], MODE_READ) == RES_OK);
        FILE *f = fopen(log, "r");
        CHECK(f);
        // 两份相同的期望来自自制数据第 220 到 299 字节和 "base" 的后三字节。
        for (int i = 0; i < 8; i++) {
            int k = i % 4, offset = k < 2 ? 220 : 1, n = k < 2 ? 80 : 3;
            const char *sum = k < 2 ? "\t48977ae3dbabb055" : "\te759a4190572d2f8";
            CHECK(h_fs_ReadFileExact(handles[k], offset, bytes, n) == RES_OK);
            snprintf(expected, sizeof expected, "0.0000\t%s\t%d\t%d\t%p%s\n",
                     paths[k], offset, n, (void *)bytes, hash ? sum : "");
            CHECK(fgets(line, sizeof line, f) && !strcmp(line, expected));
        }
        for (int i = 0; i < 4; i++) h_fs_CloseFile(handles[i]);
        CHECK(!fgets(line, sizeof line, f) && !fclose(f));
        _exit(0);
    }
    int status;
    CHECK(waitpid(child, &status, 0) == child && WIFEXITED(status) && !WEXITSTATUS(status));
}

static void compare_reads(uint64_t loose, uint64_t packed) {
    const struct { int64_t offset; size_t count, expected; } cases[] = {
        {0, 0, 0}, {0, 19, 19}, {333, 61, 61}, {4095, 19, 19}, {4348, 21, 4},
        {4352, 31, 0}, {4353, 31, 0}, {1LL << 32, 1, 0},
    };
    for (size_t i = 0; i < sizeof cases / sizeof *cases; i++) {
        uint8_t a[64], b[64];
        memset(a, 0x55, sizeof a); memset(b, 0x55, sizeof b);
        size_t na = 99, nb = 99;
        CHECK(h_fs_ReadFile(&na, loose, cases[i].offset, a, cases[i].count) == RES_OK);
        CHECK(h_fs_ReadFile(&nb, packed, cases[i].offset, b, cases[i].count) == RES_OK);
        CHECK(na == cases[i].expected && nb == na && !memcmp(a, b, sizeof a));
        for (size_t j = 0; j < na; j++) CHECK(b[j] == (uint8_t)(cases[i].offset + j));
        for (size_t j = na; j < sizeof b; j++) CHECK(b[j] == 0x55);
    }
    CHECK(h_fs_ReadFileExact(loose, BLOCK_SIZE - 1, (uint8_t[2]){0}, 2) == RES_FAIL);
    CHECK(h_fs_ReadFileExact(packed, BLOCK_SIZE - 1, (uint8_t[2]){0}, 2) == RES_FAIL);
}

static void files(void) {
    uint64_t loose, packed, other; uint8_t want[BLOCK_SIZE], got[BLOCK_SIZE]; int64_t size; size_t n;
    setenv("DM_ROMFS", "work/aoc/7", 1);
    CHECK(h_fs_MountRom1("loose") == RES_OK);
    setenv("DM_ROMFS", "fixture.img", 1);
    CHECK(h_fs_MountRom1("rom") == RES_OK);
    CHECK(h_fs_OpenFile(&loose, "loose:/data/block", MODE_READ) == RES_OK);
    CHECK(h_fs_OpenFile(&packed, "rom:/data/block", MODE_READ) == RES_OK);
    CHECK(h_fs_OpenFile(&other, "rom:/data/key", MODE_READ) == RES_OK);
    shared_fd("fixture.img");
    h_fs_CloseFile(other);
    CHECK(h_fs_GetFileOpenMode(packed) == MODE_READ);
    CHECK(h_fs_GetFileSize(&size, loose) == RES_OK && size == BLOCK_SIZE);
    CHECK(h_fs_GetFileSize(&size, packed) == RES_OK && size == BLOCK_SIZE);
    compare_reads(loose, packed);
    CHECK(h_fs_ReadFileExact(loose, 0, want, sizeof want) == RES_OK);
    CHECK(h_fs_ReadFileExact(packed, 0, got, sizeof got) == RES_OK && !memcmp(got, want, sizeof want));
    h_fs_CloseFile(loose);
    setenv("DM_ROMFS", "work/wide.img", 1);
    CHECK(h_fs_MountRom1("wide") == RES_OK);
    CHECK(h_fs_OpenFile(&other, "wide:/data/block", MODE_READ) == RES_OK);
    CHECK(h_fs_ReadFileExact(other, 220, got, 80) == RES_OK && !memcmp(got, want + 220, 80));
    h_fs_CloseFile(other);
    text_file("wide:/data/key", "base");
    text_file("rom:/data/./sub/../key", "base");
    text_file("rom:/data/zero", "");
    CHECK(h_fs_ReadFileExact(packed, 4050, got, 96) == RES_OK && !memcmp(got, want + 4050, 96));
    memset(got, 0x55, 16);
    CHECK(h_fs_ReadFile(&n, packed, BLOCK_SIZE - 4, got, 16) == RES_OK && n == 4);
    CHECK(!memcmp(got, want + BLOCK_SIZE - 4, 4) && got[4] == 0x55);
    CHECK(h_fs_ReadFile(&n, packed, BLOCK_SIZE, got, 16) == RES_OK && !n);
    CHECK(h_fs_ReadFileExact(packed, BLOCK_SIZE - 4, got, 16) == RES_FAIL);
    CHECK(h_fs_WriteFile(packed, 0, "X", 1, NULL) != RES_OK);
    CHECK(h_fs_SetFileSize(packed, 1) != RES_OK);
    CHECK(h_fs_ReadFileExact(packed, 0, got, sizeof got) == RES_OK && !memcmp(got, want, sizeof want));
    h_fs_CloseFile(packed);
    CHECK(h_fs_OpenFile(&other, "rom:/data/key", MODE_WRITE) != RES_OK);
    CHECK(h_fs_OpenFile(&other, "rom:/data/key", MODE_APPEND) != RES_OK);
    CHECK(h_fs_OpenFile(&other, "rom:/data/key", MODE_READ | MODE_WRITE) != RES_OK);
    CHECK(h_fs_DeleteFile("rom:/data/key") != RES_OK);
    CHECK(h_fs_CreateFile("rom:/data/other", 1) != RES_OK);
    text_file("rom:/data/key", "base");
    CHECK(h_fs_OpenFile(&other, "loose:/data/Key", MODE_READ) == RES_PATH_NOT_FOUND);
    CHECK(h_fs_OpenFile(&other, "loose:/data/sub", MODE_READ) == RES_PATH_NOT_FOUND);
    CHECK(h_fs_OpenDirectory(&other, "loose:/missing", DIRMODE_DIR) == RES_PATH_NOT_FOUND);
    CHECK(h_fs_OpenDirectory(&other, "loose:/data/block", DIRMODE_DIR) == RES_PATH_NOT_FOUND);
    CHECK(h_fs_OpenFile(&other, "rom:/data/Key", MODE_READ) == RES_PATH_NOT_FOUND);
    CHECK(h_fs_OpenFile(&other, "rom:/data/sub", MODE_READ) == RES_PATH_NOT_FOUND);
    CHECK(h_fs_OpenDirectory(&other, "rom:/missing", DIRMODE_DIR) == RES_PATH_NOT_FOUND);
    CHECK(h_fs_OpenDirectory(&other, "rom:/data/block", DIRMODE_DIR) == RES_PATH_NOT_FOUND);
    int32_t type;
    CHECK(h_fs_GetEntryType(&type, "rom:/data/sub") == RES_OK && type == ENT_DIR);
    CHECK(h_fs_GetEntryType(&type, "rom:/data/block") == RES_OK && type == ENT_FILE);
    CHECK(h_fs_GetEntryType(&type, "rom:/data/no") == RES_PATH_NOT_FOUND);
    CHECK(h_fs_GetEntryType(&type, "loose:/data/no") == RES_PATH_NOT_FOUND);
}

enum { READERS = 16 };
static pthread_barrier_t barrier;

static void *reader(void *arg) {
    uint64_t handle;
    CHECK(h_fs_OpenFile(&handle, "rom:/data/block", MODE_READ) == RES_OK);
    pthread_barrier_wait(&barrier);
    pthread_barrier_wait(&barrier);
    for (int i = 0; i < 512; i++) {
        size_t n, offset = (173 * (uintptr_t)arg + 47 * i) % BLOCK_SIZE;
        uint8_t data[113];
        CHECK(h_fs_ReadFile(&n, handle, offset, data, sizeof data) == RES_OK);
        CHECK(n == (offset + sizeof data > BLOCK_SIZE ? BLOCK_SIZE - offset : sizeof data));
        for (size_t j = 0; j < n; j++) CHECK(data[j] == (uint8_t)(offset + j));
    }
    h_fs_CloseFile(handle);
    return NULL;
}

static void concurrent_reads(void) {
    pthread_t threads[READERS];
    CHECK(!pthread_barrier_init(&barrier, NULL, READERS + 1));
    for (uintptr_t i = 0; i < READERS; i++) CHECK(!pthread_create(&threads[i], NULL, reader, (void *)i));
    pthread_barrier_wait(&barrier);
    shared_fd("fixture.img");
    pthread_barrier_wait(&barrier);
    for (int i = 0; i < READERS; i++) CHECK(!pthread_join(threads[i], NULL));
    CHECK(!pthread_barrier_destroy(&barrier));
    shared_fd("fixture.img");
}

// Directory enumeration order differs between an image and readdir. Check each entry exactly once.
typedef struct { const char *name; int type, size; } expected_entry;
static void entries(const char *path, int mode, const expected_entry *want, int total) {
    int count = 0;
    for (int i = 0; i < total; i++) if (mode & (want[i].type == ENT_DIR ? DIRMODE_DIR : DIRMODE_FILE)) count++;
    uint64_t h; int64_t n; unsigned seen = 0;
    CHECK(h_fs_OpenDirectory(&h, path, mode) == RES_OK);
    for (int i = 0; i <= count; i++) {
        DirectoryEntry e;
        CHECK(h_fs_DirCount(&n, h) == RES_OK && n == count);
        CHECK(h_fs_ReadDirectory(&n, &e, h, 1) == RES_OK && n == (i < count));
        if (!n) break;
        int k = 0; while (k < total && strcmp(want[k].name, e.name)) k++;
        CHECK(k < total && !(seen & (1u << k)));
        CHECK(e.type == want[k].type && e.size == want[k].size);
        CHECK(mode & (e.type == ENT_DIR ? DIRMODE_DIR : DIRMODE_FILE));
        seen |= 1u << k;
    }
    h_fs_CloseDirectory(h);
}

static void directory(const char *path, int mode, int overlay) {
    const expected_entry want[] = {{"block", ENT_FILE, BLOCK_SIZE}, {"key", ENT_FILE, overlay ? 5 : 4},
                                   {"sub", ENT_DIR, 0}, {"zero", ENT_FILE, 0}, {"a", ENT_FILE, 1}, {"b", ENT_FILE, 2}};
    entries(path, mode, want, overlay ? 6 : 4);
}

static void overlays(void) {
    setenv("DM_ROMFS", "fixture.img", 1);
    setenv("DM_ROMFS_OVERLAY", "work/first:work/second", 1);
    CHECK(h_fs_MountRom1("view") == RES_OK);
    shared_fd("fixture.img");
    setenv("DM_ROMFS", "work/aoc/7", 1);
    CHECK(h_fs_MountRom1("looseview") == RES_OK);
    text_file("looseview:/data/key", "first");
    text_file("view:/data/key", "first");
    text_file("view:/data/a", "A");
    text_file("view:/data/b", "BB");
    text_file("view:/data/sub/leaf", "leaf");
    for (int mode = 1; mode <= (DIRMODE_DIR | DIRMODE_FILE); mode++) {
        directory("loose:/data", mode, 0);
        directory("rom:/data", mode, 0);
        directory("looseview:/data", mode, 1);
        directory("view:/data", mode, 1);
    }
    unsetenv("DM_ROMFS_OVERLAY");
}

static void mount_map(const char *name, const char *overlay) {
    setenv("DM_ROMFS_OVERLAY", overlay, 1);
    CHECK(h_fs_MountRom1(name) == RES_OK);
    unsetenv("DM_ROMFS_OVERLAY");
}

static void maps(void) {
    int32_t type; uint64_t h; int64_t n;
    setenv("DM_ROMFS", "fixture.img", 1);
    mount_map("mapped", "work/applied/7/files.map:work/base");
    text_file("mapped:/a-b", "abc");
    text_file("mapped:/a.b", "");
    text_file("mapped:/a/key", "first");
    text_file("mapped:/a/./sub/../key", "first");
    CHECK(h_fs_OpenFile(&h, "mapped:/a", MODE_READ) == RES_PATH_NOT_FOUND);
    CHECK(h_fs_OpenFile(&h, "mapped:/a/key", MODE_WRITE) != RES_OK);
    CHECK(h_fs_GetEntryType(&type, "mapped:/a") == RES_OK && type == ENT_DIR);
    CHECK(h_fs_GetEntryType(&type, "mapped:/a/key") == RES_OK && type == ENT_FILE);
    CHECK(h_fs_GetEntryType(&type, "mapped:/a/Key") == RES_PATH_NOT_FOUND);
    const expected_entry root[] = {{"a", ENT_DIR, 0}, {"a-b", ENT_FILE, 3}, {"a.b", ENT_FILE, 0}, {"data", ENT_DIR, 0}};
    const expected_entry child[] = {{"key", ENT_FILE, 5}};
    entries("mapped:/", DIRMODE_DIR | DIRMODE_FILE, root, 4);
    entries("mapped:/a", DIRMODE_DIR | DIRMODE_FILE, child, 1);

    // Only the map and image have /data. Sizes must come from the files, not column three.
    const char merge[] = "/data/a\tfirst/data/a\t1\n/data/b\tsecond/data/b\t2\n/data/key\tfirst/data/key\t99\n";
    put("work/merge.map", merge, sizeof merge - 1);
    mount_map("merged", "work/merge.map:work/base");
    text_file("merged:/data/key", "first");
    text_file("merged:/data/sub/leaf", "leaf");
    for (int mode = 1; mode <= (DIRMODE_DIR | DIRMODE_FILE); mode++) directory("merged:/data", mode, 1);

    FILE *f = fopen("work/many.map", "w");
    CHECK(f);
    for (int i = 0; i < 10000; i++)
        CHECK(fprintf(f, "/many/%04d\t%s\n", i, i % 2 ? "second/data/b\t2" : "first/data/a\t1") > 0);
    CHECK(!fclose(f));
    mount_map("large", "work/many.map");
    text_file("large:/many/0000", "A");
    text_file("large:/many/5001", "BB");
    text_file("large:/many/9999", "BB");
    CHECK(h_fs_OpenDirectory(&h, "large:/many", DIRMODE_FILE) == RES_OK);
    CHECK(h_fs_DirCount(&n, h) == RES_OK && n == 10000);
    h_fs_CloseDirectory(h);

    put("work/empty.map", "", 0);
    mount_map("empty", "work/empty.map:work/base");
    text_file("empty:/a-b", "bottom");
    text_file("empty:/data/key", "base");
    setenv("DM_ROMFS", "work/aoc/7", 1);
    mount_map("loosemap", "work/merge.map:work/base");
    directory("loosemap:/data", DIRMODE_DIR | DIRMODE_FILE, 1);
    setenv("DM_ROMFS", "fixture.img", 1);
    const char lost[] = "/data/key\tgone\t4\n";
    put("work/lost.map", lost, sizeof lost - 1);
    mount_map("lost", "work/lost.map:work/first");
    CHECK(h_fs_OpenFile(&h, "lost:/data/key", MODE_READ) == RES_PATH_NOT_FOUND);
    CHECK(h_fs_GetEntryType(&type, "lost:/data/key") == RES_PATH_NOT_FOUND);
    CHECK(missing_target > 0);

    // 先按段化简，最深只退到 work，ghost 在磁盘上不存在。
    const char relative[] = "/data/key\tghost/../../../first/data/key\t5\n/new\tout/../out/key\t5\n";
    put("work/applied/7/relative.map", relative, sizeof relative - 1);
    mount_map("relative", "work/applied/7/relative.map:work/second");
    text_file("relative:/data/key", "first");
    text_file("relative:/new", "first");
    mount_map("priority", "work/second:work/applied/7/relative.map");
    text_file("priority:/data/key", "second");
    text_file("priority:/new", "first");
}

// 每次只读一小批。镜像有 0000..2999，表有 1500..4499，后半重叠只出现一次。
static void check_many(const char *path, int count) {
    uint64_t h; int64_t n;
    uint8_t seen[4500] = {0};
    DirectoryEntry entries[31];
    CHECK(h_fs_OpenDirectory(&h, path, DIRMODE_FILE) == RES_OK);
    CHECK(h_fs_DirCount(&n, h) == RES_OK && n == count);
    int total = 0;
    for (;;) {
        CHECK(h_fs_ReadDirectory(&n, entries, h, 31) == RES_OK && n >= 0 && n <= 31);
        if (!n) break;
        for (int i = 0; i < n; i++) {
            DirectoryEntry *e = &entries[i];
            int k = atoi(e->name);
            CHECK(k >= 0 && k < count && !seen[k]++);
            char name[16]; snprintf(name, sizeof name, "%04d", k);
            CHECK(!strcmp(e->name, name) && e->type == ENT_FILE);
            CHECK(e->size == (count == 4500 && k >= 1500 ? 2 : 1));
            total++;
        }
    }
    CHECK(total == count && h_fs_DirCount(&n, h) == RES_OK && n == count);
    h_fs_CloseDirectory(h);
}

static void large_directories(void) {
    setenv("DM_ROMFS", "many.img", 1);
    CHECK(h_fs_MountRom1("many") == RES_OK);
    check_many("many:/many", 3000);
    text_file("many:/many/2999", "x");
    FILE *f = fopen("work/large.map", "w");
    CHECK(f);
    for (int i = 1500; i < 4500; i++) CHECK(fprintf(f, "/many/%04d\tsecond/data/b\t2\n", i) > 0);
    CHECK(!fclose(f));
    mount_map("comb", "work/large.map");
    check_many("comb:/many", 4500);
    text_file("comb:/many/1499", "x");
    text_file("comb:/many/1500", "BB");
    text_file("comb:/many/4499", "BB");
    shared_fd("many.img");
    setenv("DM_ROMFS", "fixture.img", 1);
}

static void directory_warnings(void) {
    setenv("DM_ROMFS", "work/aoc/7", 1);
    char overlays[2048] = "work/first";
    for (int i = 0; i < 64; i++) {
        char dir[32]; snprintf(dir, sizeof dir, "work/dir%d", i);
        CHECK(!mkdir(dir, 0700));
        strcat(overlays, ":"); strcat(overlays, dir);
    }
    mount_map("roots", overlays);
    uint64_t h;
    CHECK(h_fs_OpenDirectory(&h, "roots:/data", DIRMODE_FILE) == RES_OK);
    h_fs_CloseDirectory(h);
    CHECK(root_warning == 1);
    CHECK(!mkdir("work/oldroot", 0700) && !mkdir("work/oldroot/bulk", 0700));
    for (int i = 0; i < 2051; i++) {
        char name[48]; snprintf(name, sizeof name, "work/oldroot/bulk/%04d", i);
        put(name, "x", 1);
    }
    mount_map("legacy", "work/oldroot");
    check_many("legacy:/bulk", 2051);
    setenv("DM_ROMFS", "fixture.img", 1);
}

// 与上游 t_fs.c 一样模拟重挂。旧槽的覆盖和镜像不能跟进存档，别的挂载仍要能读。
static void reuse_mount_slot(void) {
    int slot = g_nmnt;
    uint64_t h;
    setenv("DM_ROMFS", "fixture.img", 1);
    mount_map("previous", "work/merge.map:work/first");
    text_file("previous:/data/key", "first");
    text_file("previous:/data/sub/leaf", "leaf");
    g_nmnt = slot;
    setenv("DM_SAVE", "work/reuse", 1);
    CHECK(h_fs_MountSave("save", NULL) == RES_OK);
    CHECK(h_fs_OpenFile(&h, "save:/data/key", MODE_READ) == RES_PATH_NOT_FOUND);
    CHECK(h_fs_OpenFile(&h, "save:/data/sub/leaf", MODE_READ) == RES_PATH_NOT_FOUND);
    CHECK(h_fs_CreateFile("save:/record", 2) == RES_OK);
    CHECK(h_fs_OpenFile(&h, "save:/record", MODE_WRITE) == RES_OK);
    CHECK(h_fs_WriteFile(h, 0, "ok", 2, NULL) == RES_OK);
    h_fs_CloseFile(h);
    text_file("save:/record", "ok");
    text_file("merged:/data/key", "first");
    text_file("rom:/data/sub/leaf", "leaf");
    shared_fd("fixture.img");
}

static void addons(void) {
    int ids[3]; size_t packed, loose;
    setenv("DM_AOC_DIR", "work/aoc", 1);
    CHECK(h_aoc_Count() == 3 && h_aoc_List(ids, 0, 3) == 3);
    CHECK(ids[0] == 4 && ids[1] == 7 && ids[2] == 9);
    CHECK(h_aoc_List(ids, 1, 1) == 1 && ids[0] == 7);
    CHECK(h_aoc_List(ids, 3, 3) == 0);
    CHECK(h_fs_QueryAocCache(&loose, 7) == RES_OK && h_fs_QueryAocCache(&packed, 9) == RES_OK && packed == loose);
    CHECK(h_fs_MountAoc("dup", 4, NULL, 0) == RES_OK);
    CHECK(h_fs_MountAoc("dir", 7, NULL, 0) == RES_OK);
    CHECK(h_fs_MountAoc("img", 9, NULL, 0) == RES_OK);
    CHECK(h_fs_MountAoc("absent", 1, NULL, 0) == RES_TARGET_NOT_FOUND);
    shared_fd("work/aoc/9.img");
    text_file("dup:/data/key", "base");
    text_file("dir:/data/key", "base");
    // Reads after a successful mount must use the validated index, without parsing the header again.
    int fd = open("work/aoc/9.img", O_WRONLY);
    CHECK(fd >= 0 && pwrite(fd, "X", 1, 0) == 1 && !close(fd));
    text_file("img:/data/key", "base");
}

// A failed mount terminates its process. Match the diagnostic, not just the exit status.
static void rejected(const char *variable, const char *value, const char *error) {
    pid_t pid = fork();
    CHECK(pid >= 0);
    if (!pid) {
        expected_error = error;
        setenv(variable, value, 1);
        h_fs_MountRom1("broken");
        _exit(1);
    }
    int status;
    CHECK(waitpid(pid, &status, 0) == pid && WIFEXITED(status) && WEXITSTATUS(status) == 0);
}

static void invalid_mounts(void) {
    const char *images[] = {"work/cut.img", "work/header.img", "work/index.img", "work/cycle.img", "work/range.img"};
    for (size_t i = 0; i < sizeof images / sizeof *images; i++) rejected("DM_ROMFS", images[i], images[i]);
    setenv("DM_ROMFS", "fixture.img", 1);
    const char *bad[] = {
        "/c\n", "/c\tfirst/data/a\n", "/c\tfirst/data/a\t1", "/b\tsecond/data/b\t2\n", "/a\tfirst/data/a\t1\n",
        "/c\t/absolute\t2\n", "/c\tC:\\absolute\t2\n", "/c\tfirst/data/a\t1\textra\n", "/c\t\t1\n",
        "/c\tout\t-1\n", "/c\tout\t1x\n", "/c\tout\t18446744073709551616\n", "/b/nested\tout\t1\n",
        "c\tfile\t1\n", "/c/../d\tfile\t1\n", "/c//d\tfile\t1\n", "/c/./d\tfile\t1\n", "/c\tfile\t0\r\n",
        "/c\t../../../outside\t1\n", "/c\tout/../../../../outside\t1\n",
    };
    for (size_t i = 0; i < sizeof bad / sizeof *bad; i++) {
        FILE *f = fopen("work/bad.map", "w");
        CHECK(f && fprintf(f, "/b\tfirst/data/a\t1\n%s", bad[i]) > 0 && !fclose(f));
        rejected("DM_ROMFS_OVERLAY", "work/bad.map", "work/bad.map:2");
    }
    FILE *f = fopen("work/long.map", "w");
    CHECK(f && fprintf(f, "/b\t%01020d\t1\n", 1) > 0 && !fclose(f));
    rejected("DM_ROMFS_OVERLAY", "work/long.map", "work/long.map:1");
    rejected("DM_ROMFS_OVERLAY", "work/absent.map", "work/absent.map");
    char overlay[4097]; memset(overlay, 'x', sizeof overlay - 1); overlay[sizeof overlay - 1] = 0;
    rejected("DM_ROMFS_OVERLAY", overlay, "DM_ROMFS_OVERLAY");
}

int main(void) {
    fixtures();
    fslog(0);
    fslog(1);
    files();
    concurrent_reads();
    overlays();
    maps();
    large_directories();
    directory_warnings();
    reuse_mount_slot();
    addons();
    invalid_mounts();
    CHECK(!rm_tree("work"));
    puts("通过 RomFS 镜像、散文件、读取日志、16 线程共用一个描述符、路径表、3000+3000 合并为 4500 项、DLC 和损坏输入检查");
    return 0;
}
