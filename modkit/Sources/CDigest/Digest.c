#include "CDigest.h"
#include "check.h"
#include <stdlib.h>
#include <string.h>

#if defined(__linux__) && (defined(__aarch64__) || defined(__x86_64__))
// SHA-256 标准轮常数，取自 Vendor/CLzma/check/sha256.c（0BSD）。
static const uint32_t sha256_k[64] = {
    0x428A2F98, 0x71374491, 0xB5C0FBCF, 0xE9B5DBA5,
    0x3956C25B, 0x59F111F1, 0x923F82A4, 0xAB1C5ED5,
    0xD807AA98, 0x12835B01, 0x243185BE, 0x550C7DC3,
    0x72BE5D74, 0x80DEB1FE, 0x9BDC06A7, 0xC19BF174,
    0xE49B69C1, 0xEFBE4786, 0x0FC19DC6, 0x240CA1CC,
    0x2DE92C6F, 0x4A7484AA, 0x5CB0A9DC, 0x76F988DA,
    0x983E5152, 0xA831C66D, 0xB00327C8, 0xBF597FC7,
    0xC6E00BF3, 0xD5A79147, 0x06CA6351, 0x14292967,
    0x27B70A85, 0x2E1B2138, 0x4D2C6DFC, 0x53380D13,
    0x650A7354, 0x766A0ABB, 0x81C2C92E, 0x92722C85,
    0xA2BFE8A1, 0xA81A664B, 0xC24B8B70, 0xC76C51A3,
    0xD192E819, 0xD6990624, 0xF40E3585, 0x106AA070,
    0x19A4C116, 0x1E376C08, 0x2748774C, 0x34B0BCB5,
    0x391C0CB3, 0x4ED8AA4A, 0x5B9CCA4F, 0x682E6FF3,
    0x748F82EE, 0x78A5636F, 0x84C87814, 0x8CC70208,
    0x90BEFFFA, 0xA4506CEB, 0xBEF9A3F7, 0xC67178F2,
};

#if defined(__aarch64__)
#include "AndroidSHA256.h"
#define SHA256_AVAILABLE (getauxval(AT_HWCAP) & HWCAP_SHA2)
#else
#include <cpuid.h>
#include "X86SHA256.h"

// 装载时检查一次，短块和不支持扩展的处理器继续用 liblzma。
static int x86_sha256;
__attribute__((constructor))
static void check_sha256_cpu(void) {
    unsigned a, b, c, d;
    x86_sha256 = __get_cpuid(1, &a, &b, &c, &d)
        && (c & bit_SSSE3) && (c & bit_SSE4_1)
        && __get_cpuid_count(7, 0, &a, &b, &c, &d) && (b & bit_SHA);
}
#define SHA256_AVAILABLE x86_sha256
#endif
#endif

// 复用随内核编译的 liblzma，内部状态的布局只在此处可见。
struct pjdfa_hash { lzma_check_state state; };

pjdfa_hash *pjdfa_hash_create(void) {
    pjdfa_hash *hash = malloc(sizeof(*hash));
    if (hash) lzma_sha256_init(&hash->state);
    return hash;
}

void pjdfa_hash_update(pjdfa_hash *hash, const uint8_t *bytes, size_t count) {
#ifdef SHA256_AVAILABLE
    if (count >= 64 && SHA256_AVAILABLE) {
        // 用原来的缓冲区补完上次的短块，直接从输入读取后续整块。
        lzma_sha256_state *sha = &hash->state.state.sha256;
        size_t head = (64 - (sha->size & 63)) & 63;
        lzma_sha256_update(bytes, head, &hash->state);
        size_t full = (count - head) & ~(size_t)63;
        sha256_blocks(sha, bytes + head, full);
        bytes += head + full;
        count -= head + full;
    }
#endif
    lzma_sha256_update(bytes, count, &hash->state);
}

void pjdfa_hash_finish(pjdfa_hash *hash, uint8_t digest[32]) {
    lzma_sha256_finish(&hash->state);
    memcpy(digest, hash->state.buffer.u8, 32);
}

void pjdfa_hash_destroy(pjdfa_hash *hash) {
    free(hash);
}
