#pragma once

struct ext_root {
    char *path;
    const ext_map *map;
};

static void ext_set_overlay(int index, const char *list) {
    ext_mount *mount = &ext_mounts[index];
    char *roots = strdup(list), *save = NULL;
    if (!roots) die("DM_ROMFS_OVERLAY: allocation failed");
    size_t bytes = strlen(list), total = 0;
    int mapped = 0;
    for (char *root = strtok_r(roots, ":", &save); root; root = strtok_r(NULL, ":", &save)) {
        total++;
        const char *suffix = strrchr(root, '.');
        if (suffix && !strcmp(suffix, ".map")) mapped = 1;
    }
    if ((mount->image || mapped) && bytes >= sizeof g_mnt[0].overlay)
        die("DM_ROMFS_OVERLAY: %zu bytes, maximum is %zu", bytes, sizeof g_mnt[0].overlay - 1);
    for (size_t i = 0; i < mount->layers; i++) free(mount->roots[i].path);
    free(mount->roots);
    mount->layers = 0;
    mount->has_map = mapped;
    mount->roots = calloc(total, sizeof *mount->roots);
    if (total && !mount->roots) die("DM_ROMFS_OVERLAY: allocation failed");
    memcpy(roots, list, bytes + 1);
    for (char *root = strtok_r(roots, ":", &save); root; root = strtok_r(NULL, ":", &save)) {
        if (!mount->image && !mapped && (mount->layers == 64 || root - roots + strlen(root) >= sizeof g_mnt[0].overlay))
            break;
        ext_root *r = &mount->roots[mount->layers++];
        if (!(r->path = strdup(root))) die("DM_ROMFS_OVERLAY: allocation failed");
        const char *suffix = strrchr(root, '.');
        if (suffix && !strcmp(suffix, ".map")) r->map = ext_open_map(root);
    }
    if (mount->layers < total)
        LOG("[RED] DM_ROMFS_OVERLAY: dropped %zu roots (64 roots, %zu bytes maximum)",
            total - mount->layers, sizeof g_mnt[0].overlay - 1);
    free(roots);
}

// 路径查找和随后消费这次命中的 HLE 操作都在 PATH_LOCK 内，与上游的 g_hit 一样。
static struct {
    ext_mount *mount;
    const img_ent *entry;
    int type;
    char key[1024];
} ext_hit;

static int ext_view(int index, int create) {
    ext_hit.mount = NULL;
    ext_hit.entry = NULL;
    return !create && (ext_mounts[index].image || ext_mounts[index].layers);
}

static int ext_lookup(const ext_mount *mount, const char *key, char *out, size_t n,
                      struct stat *st, const img_ent **entry) {
    for (size_t i = 0; i < mount->layers; i++) {
        const ext_root *root = &mount->roots[i];
        if (root->map) {
            int hit = ext_map_lookup(root->map, key, out, n, st);
            if (hit) return hit > 0;
        } else if (root_path(root->path, key, out, n) && !stat(out, st)) return 1;
    }
    const char *dir = g_mnt[mount - ext_mounts].dir;
    if (mount->image) {
        const img_ent *item = ext_find_image(mount->image, key);
        if (item) {
            *entry = item;
            st->st_mode = item->type == ENT_DIR ? S_IFDIR : S_IFREG;
            st->st_size = item->type == ENT_DIR ? 0 : (off_t)item->b;
            strlcpy(out, key, n);
            return 1;
        }
    } else if (root_path(dir, key, out, n) && !stat(out, st)) return 1;
    errno = ENOENT;
    return 0;
}

static int ext_path(int index, const char *rest, char *out, size_t n) {
    if (!norm_rest(rest, ext_hit.key, sizeof ext_hit.key)) return 0;
    ext_hit.mount = &ext_mounts[index];
    struct stat st;
    int found = ext_lookup(ext_hit.mount, ext_hit.key, out, n, &st, &ext_hit.entry);
    // 查找时可能试过多个散目录，不能用其中一个的末级目录 fd 代替命中的目标。
    g_hit_dir = NULL;
    g_hit = NULL;
    if (found) ext_hit.type = S_ISDIR(st.st_mode) ? ENT_DIR : ENT_FILE;
    return found;
}

static int ext_virtual_file(void) {
    return ext_hit.entry || (ext_hit.mount && ext_hit.type == ENT_DIR);
}

static Result ext_open_hit(uint64_t *out, const char *path) {
    return ext_open_image(out, path, (int)(ext_hit.mount - ext_mounts), ext_hit.entry);
}

static Result ext_entry_type(int32_t *out) {
    *out = ext_hit.type;
    return RES_OK;
}
