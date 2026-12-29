#pragma once
#include "gfx_vk.h"
#include <stdlib.h>
#include <string.h>

// 只保留按值的 NVN 描述。宿主会回收 vkimg_t，使用时必须重新按存储查找。
typedef struct {
    tex_t key;
    uintptr_t identity;
} ext_texture;

static vkimg_t *ext_texture_find(ext_texture *ref) {
    if (!ref->identity) return NULL;
    if (mtl_addr((uintptr_t)ref->key.mem, 1, NULL, NULL)) {
        vkimg_t *im = vk_tex(&ref->key);
        if (im && im->gpu_w && (uintptr_t)im->img == ref->identity) return im;
    }
    *ref = (ext_texture){0};
    return NULL;
}

// 调用方在上传和整批改动结束时各放一道屏障。所有矩形互不重叠。
static void ext_texture_copy(vkimg_t *src, vkimg_t *dst, int sx, int sy, int dx, int dy, unsigned w, unsigned h) {
    VkImageSubresourceLayers layer = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, 1};
    VkImageCopy r = {layer, {sx, sy, 0}, layer, {dx, dy, 0}, {w, h, 1}};
    vkCmdCopyImage(vk_cmd(), src->img, VK_IMAGE_LAYOUT_GENERAL, dst->img, VK_IMAGE_LAYOUT_GENERAL, 1, &r);
    dst->gpu_w = 1;
}

static void ext_texture_write(vkimg_t *dst, int x, int y, unsigned w, unsigned h, const void *data, size_t bytes) {
    VkBuffer buffer;
    VkDeviceSize offset;
    void *p = vk_scratch(bytes, 16, &buffer, &offset);
    memcpy(p, data, bytes);
    VkBufferImageCopy r = {offset, 0, 0, {VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, 1}, {x, y, 0}, {w, h, 1}};
    vkCmdCopyBufferToImage(vk_cmd(), buffer, dst->img, VK_IMAGE_LAYOUT_GENERAL, 1, &r);
    dst->gpu_w = 1;
}

#ifndef DM_RELEASE
// 调试核对只在没有打开绘制通道的上传回调中用。复用本次提交的可见缓冲，逐段覆盖。
static void ext_texture_read(vkimg_t *src, int x, int y, unsigned w, unsigned h, VkBuffer buffer, VkDeviceSize offset) {
    VkBufferImageCopy r = {offset, 0, 0, {VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, 1}, {x, y, 0}, {w, h, 1}};
    vkCmdCopyImageToBuffer(vk_cmd(), src->img, VK_IMAGE_LAYOUT_GENERAL, buffer, 1, &r);
}

static void ext_texture_wait(void) {
    extern pthread_mutex_t g_vk_queue_mu;
    void vk_cmd_split(void);
    int vk_cmd_parts_left(void);
    if (!vk_cmd_parts_left() || (getenv("DM_VK_SUBMIT_SPLIT") && !atoi(getenv("DM_VK_SUBMIT_SPLIT"))))
        die("texture check: split submission unavailable");
    VkMemoryBarrier barrier = {VK_STRUCTURE_TYPE_MEMORY_BARRIER, NULL,
                               VK_ACCESS_TRANSFER_WRITE_BIT, VK_ACCESS_HOST_READ_BIT};
    vkCmdPipelineBarrier(vk_cmd(), VK_PIPELINE_STAGE_TRANSFER_BIT, VK_PIPELINE_STAGE_HOST_BIT,
                         0, 1, &barrier, 0, NULL, 0, NULL);
    vk_cmd_split();
    pthread_mutex_lock(&g_vk_queue_mu);
    VKCHK(vkQueueWaitIdle(V.q));
    pthread_mutex_unlock(&g_vk_queue_mu);
}
#endif
