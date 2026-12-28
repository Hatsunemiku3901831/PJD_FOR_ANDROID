#pragma once

#include <immintrin.h>

// 仅此函数启用扩展。SHA256RNDS2 的两组状态字从高位到低位分别是 ABEF 和 CDGH。
__attribute__((target("sha,ssse3,sse4.1")))
static void sha256_blocks(lzma_sha256_state *hash, const uint8_t *bytes, size_t count) {
    const __m128i reverse = _mm_setr_epi8(3, 2, 1, 0, 7, 6, 5, 4, 11, 10, 9, 8, 15, 14, 13, 12);
    __m128i abcd = _mm_loadu_si128((const __m128i *)hash->state);
    __m128i efgh = _mm_loadu_si128((const __m128i *)(hash->state + 4));
    __m128i left = _mm_shuffle_epi32(_mm_unpacklo_epi64(abcd, efgh), _MM_SHUFFLE(0, 1, 2, 3));
    __m128i right = _mm_shuffle_epi32(_mm_unpackhi_epi64(abcd, efgh), _MM_SHUFFLE(0, 1, 2, 3));
    for (size_t offset = 0; offset < count; offset += 64) {
        __m128i words[4];
        for (unsigned i = 0; i < 4; ++i) {
            __m128i block = _mm_loadu_si128((const __m128i *)(bytes + offset + i * 16));
            words[i] = _mm_shuffle_epi8(block, reverse);
        }

        __m128i abef = left, cdgh = right;
        #pragma clang loop unroll(full)
        for (unsigned group = 0; group < 16; ++group) {
            unsigned i = group & 3;
            __m128i wk = _mm_add_epi32(words[i], _mm_loadu_si128((const __m128i *)(sha256_k + group * 4)));
            if (group < 12) {
                // 四个向量保存最近的十六个字。W[t-7] 起的四个字跨过后两个向量。
                __m128i tail = words[(i + 3) & 3];
                __m128i middle = _mm_alignr_epi8(tail, words[(i + 2) & 3], 4);
                __m128i partial = _mm_sha256msg1_epu32(words[i], words[(i + 1) & 3]);
                words[i] = _mm_sha256msg2_epu32(_mm_add_epi32(partial, middle), tail);
            }
            cdgh = _mm_sha256rnds2_epu32(cdgh, abef, wk);
            abef = _mm_sha256rnds2_epu32(abef, cdgh, _mm_srli_si128(wk, 8));
        }
        left = _mm_add_epi32(left, abef);
        right = _mm_add_epi32(right, cdgh);
    }
    __m128i abef = _mm_shuffle_epi32(left, _MM_SHUFFLE(0, 1, 2, 3));
    __m128i cdgh = _mm_shuffle_epi32(right, _MM_SHUFFLE(0, 1, 2, 3));
    _mm_storeu_si128((__m128i *)hash->state, _mm_unpacklo_epi64(abef, cdgh));
    _mm_storeu_si128((__m128i *)(hash->state + 4), _mm_unpackhi_epi64(abef, cdgh));
    hash->size += count;
}
