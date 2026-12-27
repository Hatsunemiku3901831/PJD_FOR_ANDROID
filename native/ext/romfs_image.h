#pragma once
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

typedef struct {
    uint64_t a, b;
    uint32_t name;
    uint16_t nlen;
    uint8_t type, flags;
} __attribute__((packed)) img_ent;
_Static_assert(sizeof(img_ent) == 24, "DMROMFS1 entry");

typedef struct ext_image {
    struct ext_image *next;
    dev_t device;
    ino_t inode;
    int fd;
    size_t count, dirs, files, dir_bytes, file_bytes;
    img_ent *entries;
    const char *names;
} ext_image;

typedef struct ext_root ext_root;
typedef struct {
    ext_image *image;
    char **log_paths;
    ext_root *roots;
    size_t layers;
    int has_map;
} ext_mount;

// 上游的挂载表在进程内常驻。附表沿用相同下标和 PATH_LOCK，不改原结构。
static ext_mount ext_mounts[MAX_MOUNT];

static int ext_utf8(const char *s, size_t length) {
    const uint8_t *p = (const uint8_t *)s, *end = p + length;
    while (p < end) {
        unsigned c = *p++;
        if (c < 0x80) continue;
        if (c < 0xc2 || c > 0xf4) return 0;
        int n = c < 0xe0 ? 1 : c < 0xf0 ? 2 : 3;
        if (end - p < n || (c == 0xe0 && *p < 0xa0) || (c == 0xed && *p >= 0xa0) ||
            (c == 0xf0 && *p < 0x90) || (c == 0xf4 && *p >= 0x90)) return 0;
        while (n--) if ((*p++ & 0xc0) != 0x80) return 0;
    }
    return 1;
}

static int ext_compare(const char *a, size_t alen, const char *b, size_t blen) {
    int cmp = memcmp(a, b, alen < blen ? alen : blen);
    return cmp ? cmp : (alen > blen) - (alen < blen);
}

static void ext_check_index(ext_image *m, const char *path, size_t pool, uint64_t end) {
    size_t next = 1;
    for (size_t i = 0; i < m->count; i++) {
        const img_ent *e = &m->entries[i];
        if (!i && (e->type != ENT_DIR || e->nlen)) die("fs image %s: invalid root directory", path);
        if (i >= next || (uint64_t)e->name + e->nlen > pool || e->type > ENT_FILE || e->flags > e->type)
            die("fs image %s: invalid index entry %zu", path, i);
        const char *name = m->names + e->name;
        if (i && (!e->nlen || e->nlen > 0x300 || memchr(name, 0, e->nlen) || memchr(name, '/', e->nlen) ||
                  (e->nlen <= 2 && !memcmp(name, "..", e->nlen)) || !ext_utf8(name, e->nlen)))
            die("fs image %s: invalid name at entry %zu", path, i);
        size_t padded = (e->nlen + 3u) & ~3u;
        if (e->type == ENT_FILE) {
            if (e->a < 32 || e->a > end || e->b > end - e->a)
                die("fs image %s: file range at entry %zu crosses data bounds", path, i);
            m->files++;
            m->file_bytes += 0x20 + padded;
        } else {
            // 广度优先的子项连续占用余下编号，不能回指、重用或跳过条目。
            if (e->a != next || e->b > m->count - next)
                die("fs image %s: directory cycle or invalid child range at entry %zu", path, i);
            next += e->b;
            m->dirs++;
            m->dir_bytes += 0x18 + padded;
        }
    }
    for (size_t i = 0; i < m->count; i++) {
        const img_ent *dir = &m->entries[i];
        if (dir->type != ENT_DIR) continue;
        for (size_t j = 1; j < dir->b; j++) {
            const img_ent *a = &m->entries[dir->a + j - 1], *b = a + 1;
            if (ext_compare(m->names + a->name, a->nlen, m->names + b->name, b->nlen) >= 0)
                die("fs image %s: duplicate or unordered name at entry %zu", path, (size_t)(b - m->entries));
        }
    }
}

static void ext_read_index(int fd, const char *path, void *buf, size_t bytes, off_t off) {
    while (bytes) {
        ssize_t n = pread(fd, buf, bytes, off);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) die("fs image %s: %s at offset %lld", path, n ? strerror(errno) : "truncated", (long long)off);
        buf = (char *)buf + n;
        bytes -= n;
        off += n;
    }
}

// 多个挂载名、缓存大小查询共用同一描述符。只把完整索引读进内存。
static ext_image *ext_image_at(const char *path) {
    static ext_image *images;
    struct stat st;
    if (stat(path, &st)) {
        const char *suffix = strrchr(path, '.');
        if (suffix && !strcmp(suffix, ".img")) die("fs image %s: %s", path, strerror(errno));
        return NULL;
    }
    if (!S_ISREG(st.st_mode)) return NULL;
    for (ext_image *m = images; m; m = m->next)
        if (m->device == st.st_dev && m->inode == st.st_ino) return m;
    int fd = open(path, O_RDONLY | O_CLOEXEC);
    if (fd < 0 || fstat(fd, &st)) die("fs image %s: open failed: %s", path, strerror(errno));
    if (fd >= (int)sizeof g_fmode) die("fs image %s: descriptor exceeds host table", path);
    struct { char magic[8]; uint64_t start, bytes, count; } header;
    _Static_assert(sizeof header == 32, "DMROMFS1 header");
    ext_read_index(fd, path, &header, sizeof header, 0);
    if (memcmp(header.magic, "DMROMFS1", 8)) die("fs image %s: invalid DMROMFS1 header", path);
    if (header.start < sizeof header || header.start > (uint64_t)st.st_size ||
        header.bytes != (uint64_t)st.st_size - header.start || !header.count ||
        header.count > UINT32_MAX || header.count > header.bytes / sizeof(img_ent))
        die("fs image %s: index out of bounds or truncated", path);
    ext_image *m = calloc(1, sizeof *m);
    if (!m || !(m->entries = malloc(header.bytes))) die("fs image %s: index allocation failed", path);
    ext_read_index(fd, path, m->entries, header.bytes, (off_t)header.start);
    m->count = header.count;
    m->names = (const char *)(m->entries + m->count);
    ext_check_index(m, path, header.bytes - m->count * sizeof(img_ent), header.start);
    m->device = st.st_dev;
    m->inode = st.st_ino;
    m->fd = fd;
    g_fmode[fd] = MODE_READ;
    m->next = images;
    images = m;
    LOG("fs image %s: files=%zu directories=%zu bytes=%lld", path, m->files, m->dirs, (long long)st.st_size);
    return m;
}

static int ext_mount_image(int i, const char *path) {
    ext_mounts[i].image = ext_image_at(path);
    return ext_mounts[i].image != NULL;
}

static int ext_image_tables(const char *path, size_t *dirs, size_t *dbytes, size_t *files, size_t *fbytes) {
    PATH_LOCK();
    const ext_image *m = ext_image_at(path);
    if (!m) return 0;
    *dirs = m->dirs;
    *dbytes = m->dir_bytes;
    *files = m->files;
    *fbytes = m->file_bytes;
    return 1;
}

static const img_ent *ext_find_image(const ext_image *m, const char *path) {
    const img_ent *entry = m->entries;
    while (*path) {
        if (entry->type != ENT_DIR) return NULL;
        path++;
        const char *end = strchr(path, '/');
        if (!end) end = path + strlen(path);
        size_t lo = entry->a, hi = lo + entry->b;
        entry = NULL;
        while (lo < hi) {
            size_t mid = lo + (hi - lo) / 2;
            const img_ent *e = m->entries + mid;
            int cmp = ext_compare(m->names + e->name, e->nlen, path, end - path);
            if (!cmp) { entry = e; break; }
            if (cmp < 0) lo = mid + 1;
            else hi = mid;
        }
        if (!entry) return NULL;
        path = end;
    }
    return entry;
}

// 高位标记镜像并保存挂载号和条目号。低 16 位为常驻描述符，沿用上游的模式表。
#define EXT_IMAGE_HANDLE(h) (((h) >> 58) == 1)
#define EXT_IMAGE_MOUNT(h) (ext_mounts[((h) >> 48) & 0x1ff])
#define EXT_IMAGE_INDEX(h) ((uint32_t)((h) >> 16))
#define EXT_IMAGE_ENTRY(h) (EXT_IMAGE_MOUNT(h).image->entries[EXT_IMAGE_INDEX(h)])
_Static_assert(MAX_MOUNT <= 512, "image handle mount bits");

static Result ext_open_image(uint64_t *out, const char *path, int mount_index, const img_ent *entry) {
    if (!entry || entry->type != ENT_FILE) return RES_PATH_NOT_FOUND;
    if (entry->flags) {
        LOG("[RED] fs image %s: %s marked damaged during extraction", g_mnt[mount_index].dir, path);
        return RES_FAIL;
    }
    ext_mount *m = &ext_mounts[mount_index];
    size_t index = entry - m->image->entries;
    *out = (1ull << 58) | ((uint64_t)mount_index << 48) | ((uint64_t)index << 16) | (unsigned)m->image->fd;
    fslog_init();
    if (g_fslog) {
        pthread_mutex_lock(&g_fslog_lock);
        if (!m->log_paths) m->log_paths = calloc(m->image->count, sizeof *m->log_paths);
        if (!m->log_paths) die("fs image: path table allocation failed");
        if (!m->log_paths[index]) m->log_paths[index] = strdup(path);
        pthread_mutex_unlock(&g_fslog_lock);
    }
    if (g_flag.fs) LOG("fs open [%.2fs] %s mode=1 → image entry %zu", (now_ns() - g_t0_ns) / 1e9, path, index);
    return RES_OK;
}

typedef struct { uint64_t handle; int64_t offset; } ext_read;

// 只调整交给 pread 的范围。写保护重试、计量和日志格式继续由 h_fs_ReadFile 处理。
static int ext_prepare_read(ext_read *original, uint64_t *h, int64_t *off, size_t *size) {
    *original = (ext_read){*h, *off};
    if (!EXT_IMAGE_HANDLE(*h)) return 1;
    if (*off < 0) return 0;
    const img_ent *e = &EXT_IMAGE_ENTRY(*h);
    *h &= 0xffff;
    uint64_t pos = (uint64_t)*off < e->b ? (uint64_t)*off : e->b;
    if (*size > e->b - pos) *size = e->b - pos;
    *off = (int64_t)(e->a + pos);
    return 1;
}

// 在上游的 g_fslog_lock 里切换共享 fd 对应的逻辑文件名。
static void ext_log_path(uint64_t h) {
    if (EXT_IMAGE_HANDLE(h) && (h & 0xffff) < 4096)
        g_fdpath[h & 0xffff] = EXT_IMAGE_MOUNT(h).log_paths[EXT_IMAGE_INDEX(h)];
}

static Result ext_image_size(uint64_t h, int64_t *out) {
    *out = (int64_t)EXT_IMAGE_ENTRY(h).b;
    return RES_OK;
}
