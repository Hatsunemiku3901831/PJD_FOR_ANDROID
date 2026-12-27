#pragma once

typedef struct { char *name; size_t order; } ext_name;
typedef struct { ext_name *items; size_t count, capacity; } ext_names;

static void ext_add_name(ext_names *names, const char *name, size_t length) {
    if (names->count == names->capacity) {
        names->capacity = names->capacity ? names->capacity * 2 : 32;
        names->items = realloc(names->items, names->capacity * sizeof *names->items);
        if (!names->items) die("fs overlay: directory allocation failed");
    }
    char *copy = strndup(name, length);
    if (!copy) die("fs overlay: directory name allocation failed");
    names->items[names->count] = (ext_name){copy, names->count};
    names->count++;
}

static void ext_map_children(ext_names *names, const ext_map *map, const char *key) {
    char prefix[0x302];
    int len = snprintf(prefix, sizeof prefix, "%s/", key);
    if (len >= (int)sizeof prefix) return;
    for (size_t i = ext_lower(map, prefix); ext_map_prefix(map, i, prefix, len); i++) {
        const char *child = map->rows[i].key + len;
        size_t length = strcspn(child, "/");
        ext_add_name(names, child, length);
        // 同一子目录的所有后代相邻，跳过它们。
        if (child[length]) {
            const char *first = map->rows[i].key;
            while (ext_map_prefix(map, i + 1, first, len + length + 1)) i++;
        }
    }
}

static void ext_loose_children(ext_names *names, const char *root, const char *key) {
    char parent[1024], guest[0x301];
    if (!root_path(root, key, parent, sizeof parent)) return;
    DIR *dir = opendir(parent);
    if (!dir) return;
    struct dirent *item;
    while ((item = readdir(dir))) {
        if (!strcmp(item->d_name, ".") || !strcmp(item->d_name, "..")) continue;
        if (guest_name(parent, item->d_name, guest, sizeof guest)) ext_add_name(names, guest, strlen(guest));
    }
    closedir(dir);
}

static int ext_by_order(const void *a, const void *b) {
    size_t i = ((const ext_name *)a)->order, j = ((const ext_name *)b)->order;
    return (i > j) - (i < j);
}

static int ext_by_name(const void *a, const void *b) {
    int cmp = strcmp(((const ext_name *)a)->name, ((const ext_name *)b)->name);
    return cmp ? cmp : ext_by_order(a, b);
}

static size_t ext_children(ext_names *names, const ext_mount *mount, const char *key) {
    // 散目录保留原来的收集次序和上限。覆盖优先级仍由 ext_lookup 决定。
    for (size_t i = mount->layers; i; i--) {
        const ext_root *root = &mount->roots[i - 1];
        if (root->map) ext_map_children(names, root->map, key);
        else ext_loose_children(names, root->path, key);
    }
    if (mount->image) {
        const ext_image *image = mount->image;
        const img_ent *dir = ext_find_image(image, key);
        if (dir && dir->type == ENT_DIR) for (size_t i = 0; i < dir->b; i++) {
            const img_ent *e = image->entries + dir->a + i;
            ext_add_name(names, image->names + e->name, e->nlen);
        }
    } else ext_loose_children(names, g_mnt[mount - ext_mounts].dir, key);
    if (!names->count) return 0;
    qsort(names->items, names->count, sizeof *names->items, ext_by_name);
    size_t n = 0;
    for (size_t i = 0; i < names->count; i++) {
        ext_name item = names->items[i];
        if (n && !strcmp(item.name, names->items[n - 1].name)) free(item.name);
        else names->items[n++] = item;
    }
    names->count = n;
    if (!mount->image && !mount->has_map) {
        qsort(names->items, n, sizeof *names->items, ext_by_order);
        if (n > 2048) {
            LOG("[RED] fs overlay: dropped %zu names in %s (2048 maximum)", n - 2048, key);
            return 2048;
        }
    }
    return n;
}

static Result ext_open_directory(uint64_t *out, int mode) {
    if (ext_hit.type != ENT_DIR) return RES_PATH_NOT_FOUND;
    ext_names names = {0};
    const ext_mount *mount = ext_hit.mount;
    size_t count = ext_children(&names, mount, ext_hit.key);
    dirh_t *h = calloc(1, sizeof *h);
    if (!h || !(h->snap = calloc(count ? count : 1, sizeof *h->snap))) die("fs overlay: snapshot allocation failed");
    h->mode = mode;
    h->ro = 1;
    for (size_t i = 0; i < count; i++) {
        char key[2048], path[1024];
        snprintf(key, sizeof key, "%s/%s", ext_hit.key, names.items[i].name);
        struct stat st;
        const img_ent *entry = NULL;
        if (!ext_lookup(mount, key, path, sizeof path, &st, &entry)) continue;
        if (!entry) zf_size(AT_FDCWD, path, &st);
        DirectoryEntry *dest = &h->snap[h->nsnap++];
        strlcpy(dest->name, names.items[i].name, sizeof dest->name);
        dest->type = S_ISDIR(st.st_mode) ? ENT_DIR : ENT_FILE;
        dest->size = dest->type == ENT_DIR ? 0 : st.st_size;
    }
    for (size_t i = 0; i < names.count; i++) free(names.items[i].name);
    free(names.items);
    *out = (uint64_t)h;
    return RES_OK;
}

static int ext_close_directory(uint64_t handle) {
    dirh_t *h = (dirh_t *)handle;
    if (h->d) return 0;
    free(h->snap);
    free(h);
    return 1;
}
