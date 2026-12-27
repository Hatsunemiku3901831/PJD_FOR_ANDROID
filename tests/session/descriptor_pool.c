// 复用运行层的真实分配循环，仅替换创建和分配两个 Vulkan 调用。
#undef _GNU_SOURCE
#include "gfx_vk_core.c"
#include <assert.h>

double dm_log_elapsed(void) { return 0; }

static const uint32_t expected[9] = {1024, 65536, 1024, 2048, 4096, 2048, 32768, 4096, 16384};
static unsigned divisor, created;

static VkResult fake_create(VkDevice device, const VkDescriptorPoolCreateInfo *info,
                            const VkAllocationCallbacks *callbacks, VkDescriptorPool *pool) {
    assert(info->maxSets == 4096 / divisor);
    assert(info->poolSizeCount == 9);
    for (unsigned i = 0; i < 9; ++i) {
        assert(info->pPoolSizes[i].type == i);
        assert(info->pPoolSizes[i].descriptorCount == expected[i] / divisor);
    }
    assert(created < 21);
    *pool = (VkDescriptorPool)(uintptr_t)++created;
    return VK_SUCCESS;
}

static VkResult fake_allocate(VkDevice device, const VkDescriptorSetAllocateInfo *info, VkDescriptorSet *set) {
    assert(info->descriptorPool == (VkDescriptorPool)(uintptr_t)created);
    *set = (VkDescriptorSet)(uintptr_t)1;
    return VK_SUCCESS;
}

static void check(const char *setting, unsigned scale) {
    if (setting) setenv("PJD_VK_COMPACT_DESCRIPTORS", setting, 1);
    else unsetenv("PJD_VK_COMPACT_DESCRIPTORS");
    divisor = scale;
    created = 0;
    ext_descriptor_pool_init();
    g_cur = 0;
    vksub_t *slot = &g_slot[g_cur];
    memset(slot, 0, sizeof *slot);

    // 组数恰好用满后才开第二个池。
    for (unsigned i = 0; i < 4096 / scale; ++i) assert(vk_alloc_set(VK_NULL_HANDLE));
    assert(created == 1);
    assert(vk_alloc_set(VK_NULL_HANDLE));
    assert(created == 2);

    // 分别把每一类描述符用满，下一次必须换池，不能先交给驱动。
    VkDescriptorSetLayout layout = (VkDescriptorSetLayout)(uintptr_t)1;
    for (unsigned type = 0; type < 9; ++type) {
        VkDescriptorSetLayoutBinding binding = {.descriptorType = type, .descriptorCount = expected[type] / scale};
        vk_dsl_register(layout, &binding, 1);
        slot->dp_cur = slot->ndp;
        unsigned before = created;
        assert(vk_alloc_set(layout));
        assert(created == before + 1);
        assert(vk_alloc_set(layout));
        assert(created == before + 2);
    }
    free(slot->dp);
}

int main(void) {
    vkCreateDescriptorPool = fake_create;
    vkAllocateDescriptorSets = fake_allocate;
    check(NULL, 1);
    check("0", 1);
    check("1", 8);
    check("0", 1);
    puts("descriptor pool PASS");
    return 0;
}
