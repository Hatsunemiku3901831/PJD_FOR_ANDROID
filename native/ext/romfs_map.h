#pragma once

// 表在挂载期内不变。路径在读表时按字节核对、消去 . 和 ..，查找时只做二分。
typedef struct { char *key, *target; } ext_row;
typedef struct ext_map {
    struct ext_map *next;
    char *name, *root;
    ext_row *rows;
    size_t count;
} ext_map;

static size_t ext_lower(const ext_map *map, const char *key) {
    size_t lo = 0, hi = map->count;
    while (lo < hi) {
        size_t mid = lo + (hi - lo) / 2;
        if (strcmp(map->rows[mid].key, key) < 0) lo = mid + 1;
        else hi = mid;
    }
    return lo;
}

static void ext_parent(char *path) {
    char *slash = strrchr(path, '/');
    if (slash == path) path[1] = 0;
    else *slash = 0;
}

static char *ext_target(const ext_map *map, const char *dir, char *rel) {
    if (!*rel || *rel == '/' || rel[1] == ':' || strchr(rel, '\\')) return NULL;
    char path[1024], *save = NULL;
    if (strlcpy(path, dir, sizeof path) >= sizeof path) return NULL;
    for (char *part = strtok_r(rel, "/", &save); part; part = strtok_r(NULL, "/", &save)) {
        if (!strcmp(part, ".")) continue;
        if (!strcmp(part, "..")) {
            if (!strcmp(path, map->root)) return NULL;
            ext_parent(path);
        } else {
            size_t n = strlen(path), length = strlen(part);
            if (n + length + 2 > sizeof path) return NULL;
            if (n > 1) path[n++] = '/';
            memcpy(path + n, part, length + 1);
        }
    }
    return strdup(path);
}

static void ext_parse_row(ext_map *map, const char *dir, char *line, size_t length) {
    size_t number = map->count + 1;
    if (!length || line[length - 1] != '\n' || memchr(line, '\r', length) ||
        memchr(line, 0, length) || !ext_utf8(line, length))
        die("fs overlay %s:%zu: expected UTF-8 and LF", map->name, number);
    line[length - 1] = 0;
    char *rel = strchr(line, '\t'), *size = rel ? strchr(rel + 1, '\t') : NULL;
    if (!size || !size[1] || size[1 + strspn(size + 1, "0123456789")])
        die("fs overlay %s:%zu: expected path, relative target and decimal size", map->name, number);
    *rel++ = 0;
    *size++ = 0;
    errno = 0;
    if (strtoull(size, NULL, 10) > INT64_MAX || errno)
        die("fs overlay %s:%zu: invalid size", map->name, number);
    char key[0x301];
    if (*line != '/' || strchr(line, '\\') || !norm_rest(line, key, sizeof key) || strcmp(line, key))
        die("fs overlay %s:%zu: invalid guest path %s", map->name, number, line);
    if (map->count && strcmp(map->rows[map->count - 1].key, key) >= 0)
        die("fs overlay %s:%zu: duplicate or unordered path %s", map->name, number, key);
    for (char *slash = key + 1; (slash = strchr(slash, '/')); slash++) {
        *slash = 0;
        size_t i = ext_lower(map, key);
        if (i < map->count && !strcmp(map->rows[i].key, key))
            die("fs overlay %s:%zu: file used as directory %s", map->name, number, key);
        *slash = '/';
    }
    char *target = ext_target(map, dir, rel);
    if (!target) die("fs overlay %s:%zu: invalid relative target for %s", map->name, number, key);
    char *guest = strdup(key);
    if (!guest) die("fs overlay %s:%zu: allocation failed", map->name, number);
    map->rows[map->count++] = (ext_row){guest, target};
}

static const ext_map *ext_open_map(const char *path) {
    static ext_map *maps;
    for (ext_map *map = maps; map; map = map->next) if (!strcmp(path, map->name)) return map;
    FILE *f = fopen(path, "r");
    if (!f) die("fs overlay %s: open failed: %s", path, strerror(errno));
    char *dir = realpath(path, NULL);
    if (!dir) die("fs overlay %s: realpath failed: %s", path, strerror(errno));
    ext_parent(dir);
    ext_map *map = calloc(1, sizeof *map);
    if (!map || !(map->name = strdup(path)) || !(map->root = strdup(dir)))
        die("fs overlay %s: allocation failed", path);
    ext_parent(map->root);
    ext_parent(map->root);
    char *line = NULL;
    size_t length = 0, cap = 0;
    ssize_t n;
    while ((n = getline(&line, &length, f)) >= 0) {
        if (map->count == cap) {
            cap = cap ? cap * 2 : 32;
            map->rows = realloc(map->rows, cap * sizeof *map->rows);
            if (!map->rows) die("fs overlay %s: allocation failed", path);
        }
        ext_parse_row(map, dir, line, (size_t)n);
    }
    if (!feof(f)) die("fs overlay %s:%zu: read failed", path, map->count + 1);
    fclose(f);
    free(line);
    free(dir);
    map->next = maps;
    maps = map;
    return map;
}

static int ext_map_prefix(const ext_map *map, size_t i, const char *prefix, size_t length) {
    return i < map->count && !strncmp(map->rows[i].key, prefix, length);
}

// 1 命中，0 未覆盖，-1 覆盖目标丢失。丢失不能退回更低的一层。
static int ext_map_lookup(const ext_map *map, const char *key, char *out, size_t n, struct stat *st) {
    size_t i = ext_lower(map, key);
    if (i < map->count && !strcmp(map->rows[i].key, key)) {
        const char *target = map->rows[i].target;
        char *real = realpath(target, NULL);
        size_t len = strlen(map->root);
        if (!real || strncmp(real, map->root, len) || (len > 1 && real[len] != '/') ||
            strlcpy(out, real, n) >= n || stat(real, st) || !S_ISREG(st->st_mode)) {
            LOG("[RED] fs overlay %s:%zu: %s missing or outside library: %s", map->name, i + 1, key, target);
            free(real);
            errno = ENOENT;
            return -1;
        }
        free(real);
        return 1;
    }
    // /a-b 和 /a.b 排在 /a/ 之前，必须单独查带斜杠的前缀。
    char prefix[0x302];
    int len = snprintf(prefix, sizeof prefix, "%s/", key);
    if (len >= (int)sizeof prefix || !ext_map_prefix(map, ext_lower(map, prefix), prefix, len)) return 0;
    st->st_mode = S_IFDIR;
    st->st_size = 0;
    strlcpy(out, map->name, n);
    return 1;
}
