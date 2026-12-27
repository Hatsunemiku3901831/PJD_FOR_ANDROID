#pragma once

// 与目录同号时只登记镜像。安装时的 .img.part 和非十进制编号不算。
static inline int ext_aoc_image(const char *base, int index, char *out, size_t size) {
    struct stat st;
    return base && *base && snprintf(out, size, "%s/%d.img", base, index) < (int)size &&
           !stat(out, &st) && S_ISREG(st.st_mode);
}

static inline int ext_aoc_skip(const char *base, const char *name, long id, char **end, int limit) {
    if (id < 1 || id > limit || name[0] < '1' || name[0] > '9') return 1;
    char path[1024];
    if (!strcmp(*end, ".img")) {
        if (!ext_aoc_image(base, (int)id, path, sizeof path)) return 1;
        *end += 4;
        return 0;
    }
    struct stat st;
    return **end || ext_aoc_image(base, (int)id, path, sizeof path) ||
           snprintf(path, sizeof path, "%s/%s", base, name) >= (int)sizeof path ||
           stat(path, &st) || !S_ISDIR(st.st_mode);
}

// 无权列目录时，上游已经逐个找过目录，补齐只有镜像的编号。
static inline void ext_aoc_hidden(const char *base, int *ids, int *count, int limit) {
    char path[1024];
    int dirs = *count, next = 0;
    for (int i = 1; i <= limit; i++) {
        if (next < dirs && ids[next] == i) next++;
        else if (ext_aoc_image(base, i, path, sizeof path)) ids[(*count)++] = i;
    }
}
