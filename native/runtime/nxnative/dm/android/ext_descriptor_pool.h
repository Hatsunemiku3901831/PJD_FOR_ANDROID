#pragma once

// 启动时按上游各类容量等比缩放。分配函数内的同名局部量让建池与余量检查共用这份数值。
static struct {
    uint32_t sets, cap[9];
    int compact;
    unsigned created;
} ext_descriptor_pool;

static void ext_descriptor_pool_init(void) {
    const char *mode = getenv("PJD_VK_COMPACT_DESCRIPTORS");
    const char *lazy = getenv("DM_VK_ZEROCOPY_LAZY");
    const char *blocks = getenv("DM_VK_IMG_BLOCKS");
    ext_descriptor_pool.compact = mode && !strcmp(mode, "1");
    unsigned divisor = ext_descriptor_pool.compact ? 8 : 1;
    ext_descriptor_pool.sets = DP_SETS / divisor;
    for (int i = 0; i < 9; ++i) ext_descriptor_pool.cap[i] = DP_CAP[i] / divisor;
    VKLOG("[memory] lazy=%s image_blocks=%s compact=%d sets=%u",
          lazy ? lazy : "default", blocks ? blocks : "default",
          ext_descriptor_pool.compact, ext_descriptor_pool.sets);
}

static void ext_descriptor_created(int slot, int slot_pools) {
    if (!ext_descriptor_pool.compact) return;
    ++ext_descriptor_pool.created;
    VKLOG("[memory] descriptor_pool total=%u slot=%d slot_pools=%d",
          ext_descriptor_pool.created, slot, slot_pools);
}
