#pragma once

#include <arm_neon.h>
#include <asm/hwcap.h>
#include <sys/auxv.h>

// 只给整块处理函数启用 SHA-2，其余代码保留默认的 arm64 指令集。
__attribute__((target("sha2")))
static void sha256_blocks(lzma_sha256_state *hash, const uint8_t *bytes, size_t count) {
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
            uint32x4_t wk = vaddq_u32(words[i], vld1q_u32(sha256_k + group * 4));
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
