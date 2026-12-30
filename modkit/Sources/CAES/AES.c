#include "CAES.h"
#include <string.h>

#if defined(__aarch64__)
#include <arm_neon.h>
#pragma clang attribute push(__attribute__((target("aes"))), apply_to=function)
typedef uint8x16_t Block;
static inline uint32_t sub_rot(uint32_t last) {
    // 四列相同，ShiftRows 不影响 SubWord。
    Block word = vreinterpretq_u8_u32(vdupq_n_u32((last >> 8) | (last << 24)));
    return vgetq_lane_u32(vreinterpretq_u32_u8(vaeseq_u8(word, vdupq_n_u8(0))), 0);
}

static inline Block encrypt(Block b, const Block k[11]) {
    for (int i = 0; i < 9; ++i) b = vaesmcq_u8(vaeseq_u8(b, k[i]));
    return veorq_u8(vaeseq_u8(b, k[9]), k[10]);
}

static inline Block inverse_mix(Block b) { return vaesimcq_u8(b); }
static inline Block decrypt(Block b, const Block k[11]) {
    for (int i = 10; i > 1; --i) b = vaesimcq_u8(vaesdq_u8(b, k[i]));
    return veorq_u8(vaesdq_u8(b, k[1]), k[0]);
}
#elif defined(__x86_64__)
#include <wmmintrin.h>
#pragma clang attribute push(__attribute__((target("aes"))), apply_to=function)
typedef __m128i Block;
static inline uint32_t sub_rot(uint32_t last) {
    Block word = _mm_aeskeygenassist_si128(_mm_set1_epi32(last), 0);
    return _mm_cvtsi128_si32(_mm_srli_si128(word, 12));
}

static inline Block encrypt(Block b, const Block k[11]) {
    b = _mm_xor_si128(b, k[0]);
    for (int i = 1; i < 10; ++i) b = _mm_aesenc_si128(b, k[i]);
    return _mm_aesenclast_si128(b, k[10]);
}

static inline Block inverse_mix(Block b) { return _mm_aesimc_si128(b); }
static inline Block decrypt(Block b, const Block k[11]) {
    b = _mm_xor_si128(b, k[10]);
    for (int i = 9; i > 0; --i) b = _mm_aesdec_si128(b, k[i]);
    return _mm_aesdeclast_si128(b, k[0]);
}
#endif

static void expand(const uint8_t key[16], Block k[11]) {
    static const uint8_t rcon[] = {1, 2, 4, 8, 16, 32, 64, 128, 27, 54};
    uint32_t w[4];
    memcpy(w, key, 16);
    memcpy(k, key, 16);
    for (int i = 0; i < 10; ++i) {
        w[0] ^= sub_rot(w[3]) ^ rcon[i];
        for (int j = 1; j < 4; ++j) w[j] ^= w[j-1];
        memcpy(k+i+1, w, 16);
    }
}

void pjdfa_aes_ecb(int inverse, const uint8_t key[16], uint8_t *data, size_t size) {
    Block k[11], b;
    expand(key, k);
    if (inverse) for (int i = 1; i < 10; ++i) k[i] = inverse_mix(k[i]);
    for (size_t i = 0; i < size; i += 16) {
        memcpy(&b, data+i, 16);
        b = inverse ? decrypt(b, k) : encrypt(b, k);
        memcpy(data+i, &b, 16);
    }
}

void pjdfa_aes_ctr(const uint8_t key[16], const uint8_t upper[8], uint64_t offset,
                   void *data, size_t size) {
    Block k[11];
    expand(key, k);
    uint8_t *p = data;
    uint64_t counter[2], index = offset >> 4;
    memcpy(counter, upper, 8);
    size_t skip = offset & 15;
    while (size) {
        counter[1] = __builtin_bswap64(index++);
        Block b;
        memcpy(&b, counter, 16);
        b = encrypt(b, k);
        if (!skip && size >= 16) {
            Block plain;
            memcpy(&plain, p, 16);
            plain ^= b;
            memcpy(p, &plain, 16);
            size -= 16;
            p += 16;
        } else {
            for (; skip < 16 && size; ++skip, --size) *p++ ^= ((uint8_t *)&b)[skip];
            skip = 0;
        }
    }
}
#pragma clang attribute pop
