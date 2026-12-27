#include "CDigest.h"
#include "check.h"
#include <stdlib.h>
#include <string.h>

// 复用随内核编译的 liblzma，内部状态的布局只在此处可见。
struct pjdfa_hash { lzma_check_state state; };

pjdfa_hash *pjdfa_hash_create(void) {
    pjdfa_hash *hash = malloc(sizeof(*hash));
    if (hash) lzma_sha256_init(&hash->state);
    return hash;
}

void pjdfa_hash_update(pjdfa_hash *hash, const uint8_t *bytes, size_t count) {
    lzma_sha256_update(bytes, count, &hash->state);
}

void pjdfa_hash_finish(pjdfa_hash *hash, uint8_t digest[32]) {
    lzma_sha256_finish(&hash->state);
    memcpy(digest, hash->state.buffer.u8, 32);
}

void pjdfa_hash_destroy(pjdfa_hash *hash) {
    free(hash);
}
