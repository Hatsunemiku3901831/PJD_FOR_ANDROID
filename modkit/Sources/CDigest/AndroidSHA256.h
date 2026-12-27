#pragma once

#include <arm_neon.h>
#include <asm/hwcap.h>
#include <sys/auxv.h>

// 只给整块处理函数启用 SHA-2，其余代码保留默认的 arm64 指令集。
__attribute__((target("sha2")))
static void sha256_blocks(lzma_sha256_state *hash, const uint8_t *bytes, size_t count) {
    // SHA-256 标准轮常数，取自 Vendor/CLzma/check/sha256.c（0BSD）。
    static const uint32_t k[64] = {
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
    uint32x4_t left = vld1q_u32(hash->state);
    uint32x4_t right = vld1q_u32(hash->state + 4);
    for (size_t offset = 0; offset < count; offset += 64) {
        uint32x4_t words[4];
        for (unsigned i = 0; i < 4; ++i)
            words[i] = vreinterpretq_u32_u8(vrev32q_u8(vld1q_u8(bytes + offset + i * 16)));

        uint32x4_t abcd = left, efgh = right;
        // 四个向量轮流保存最近的十六个大端字，每条指令处理四轮。
        #pragma clang loop unroll(full)
        for (unsigned group = 0; group < 16; ++group) {
            unsigned i = group & 3;
            uint32x4_t wk = vaddq_u32(words[i], vld1q_u32(k + group * 4));
            if (group < 12) {
                uint32x4_t partial = vsha256su0q_u32(words[i], words[(i + 1) & 3]);
                words[i] = vsha256su1q_u32(partial, words[(i + 2) & 3], words[(i + 3) & 3]);
            }
            uint32x4_t previous = abcd;
            abcd = vsha256hq_u32(abcd, efgh, wk);
            efgh = vsha256h2q_u32(efgh, previous, wk);
        }
        left = vaddq_u32(left, abcd);
        right = vaddq_u32(right, efgh);
    }
    vst1q_u32(hash->state, left);
    vst1q_u32(hash->state + 4, right);
    hash->size += count;
}
