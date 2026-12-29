// 用自制小贴图执行真实的拷格和写格命令，替换 Vulkan 设备和内存池。
#define DM_RELEASE 1
#include "../../native/session/font.c"
#include <assert.h>
#include <sys/stat.h>
#include <unistd.h>

static vkimg_t fake_images[4];
static uint8_t pixels[4][80][80], scratch[1600];
static unsigned copied, written, hashed;
static int pool_live = 1;

void pjd_log(const char *fmt, ...) {}
_Noreturn void pjd_die(const char *fmt, ...) { abort(); }
int mtl_addr(uint64_t a, uint64_t n, void **buf, uint64_t *off) { return pool_live; }
vkimg_t *vk_tex(const tex_t *key) { return &fake_images[key->serial]; }
VkCommandBuffer vk_cmd(void) { return VK_NULL_HANDLE; }
void vk_img_barrier_all(VkCommandBuffer cb) {}
void vk_ubd_read(uint64_t addr, uint64_t n, uint8_t *dst) { ++hashed; memset(dst, 0, n); }
void *vk_scratch(VkDeviceSize n, VkDeviceSize align, VkBuffer *buf, VkDeviceSize *offset) {
    assert(n == 1600 && align == 16);
    *buf = VK_NULL_HANDLE;
    *offset = 0;
    return scratch;
}

static void copy(VkCommandBuffer cb, VkImage from, VkImageLayout a, VkImage to, VkImageLayout b,
                 uint32_t n, const VkImageCopy *r) {
    assert(n == 1 && r->extent.depth == 1 && r->extent.width == 40 && r->extent.height == 40);
    for (int y = 0; y < 40; ++y)
        memcpy(&pixels[(uintptr_t)to - 1][r->dstOffset.y + y][r->dstOffset.x],
               &pixels[(uintptr_t)from - 1][r->srcOffset.y + y][r->srcOffset.x], 40);
    ++copied;
}

static void write_block(VkCommandBuffer cb, VkBuffer from, VkImage to, VkImageLayout layout,
                        uint32_t n, const VkBufferImageCopy *r) {
    assert(n == 1 && r->imageExtent.width == 40 && r->imageExtent.height == 40);
    assert(r->imageOffset.x == 0 && r->imageOffset.y == 1512);
    for (int y = 0; y < 40; ++y)
        memcpy(&pixels[(uintptr_t)to - 1][y][0], scratch + y * 40, 40);
    ++written;
}

PFN_vkCmdCopyImage vkCmdCopyImage = copy;
PFN_vkCmdCopyBufferToImage vkCmdCopyBufferToImage = write_block;

static void arrive(int slot) {
    vkimg_t *im = &fake_images[slot];
    *im = (vkimg_t){.img = (VkImage)(uintptr_t)(slot + 1), .gpu_w = 1};
    font_atlas[slot] = (ext_texture){.key.serial = slot, .identity = (uintptr_t)im->img};
    font_fill(slot);
}

static void check_table(const char *text, int expected) {
    FILE *file = fopen("work/tables/font.tsv", "wb");
    assert(file && fputs(text, file) >= 0 && !fclose(file));
    pjd_font_table t = {0};
    int error = pjd_read_font("work", &t);
    if (!error) error = font_validate(&t);
    assert(error == expected);
    free(t.cells);
    free(t.points);
}

static void tables(void) {
    mkdir("work", 0700);
    mkdir("work/tables", 0700);
    check_table("", 0);
    check_table("cell\t0\t4056\t76\t1396\nextra\t2197\n", 0);
    check_table("extra\t2197\ncell\t0\t0\t0\t0\n", 2);
    check_table("extra\t200b\n", 1);
    check_table("extra\t10000\n", 1);
    check_table("extra\t2197\nextra\t2197\n", 2);
    check_table("cell\t0\t4057\t0\t0\n", 1);
    check_table("cell\t0\t0\t4060\t0\n", 1);
    check_table("cell\t0\t2\t0\t0\n", 1);
    check_table("cell\t0\t0\t0\t0\ncell\t0\t0\t36\t36\n", 2);
    check_table("cell\t0\t0\t0\t1512\nextra\t2197\n", 2);
    uint16_t points[55];
    for (int i = 0; i < 55; ++i) points[i] = font_codes[i];
    pjd_font_table t = {.points = points, .point_count = 55};
    assert(font_validate(&t) == 55);
    t.point_count = 54;
    assert(!font_validate(&t));
    unlink("work/tables/font.tsv");
    rmdir("work/tables");
}

int main(void) {
    tables();
    const uint64_t size = 4096 * 4096;
    vkimg_t im = {.fmt = VK_FORMAT_BC3_UNORM_BLOCK, .w = 4096, .h = 4096, .levels = 1, .layers = 1};
    VkBufferImageCopy r = {.imageExtent = {4096,4096,1}, .imageSubresource.layerCount = 1};
    tex_t key = {0};
    ext_texture_uploaded(&im, &key, &r, 0, size);
    assert(!hashed && !copied && !written);
    uint16_t cell[4] = {4, 8, 40, 40}, code = 0x2197;
    font_table = (pjd_font_table){&cell, &code, 1, 1};
    assert(font_candidate(&im, &r, size));
    assert(!font_candidate(&im, &r, size - 1));
    im.levels = 2;
    ext_texture_uploaded(&im, &key, &r, 0, size);
    im.levels = 1;
    im.fmt = VK_FORMAT_BC2_UNORM_BLOCK;
    ext_texture_uploaded(&im, &key, &r, 0, size);
    assert(!hashed && !copied && !written);

    pixels[2][8][4] = 31;
    pixels[2][47][43] = 32;
    pixels[3][8][4] = 71;
    font_extra[0][0][0] = 91;
    font_extra[1][0][1599] = 92;
    arrive(0);
    arrive(3);
    assert(!copied && !written);
    arrive(2);
    assert(copied == 1 && written == 1);
    assert(pixels[0][40][40] == 31 && pixels[0][79][79] == 32 && pixels[0][0][0] == 91);
    assert(!pixels[0][39][40] && !pixels[0][40][39] && !pixels[0][0][1]);
    arrive(1);
    assert(copied == 2 && written == 2 && pixels[1][40][40] == 71 && pixels[1][39][39] == 92);
    pixels[2][8][4] = 123;
    arrive(2);
    assert(copied == 3 && pixels[0][40][40] == 123);
    memset(pixels[0], 0, sizeof pixels[0]);
    arrive(0);
    assert(written == 4 && pixels[0][40][40] == 123 && pixels[0][0][0] == 91);
    pool_live = 0;
    font_fill(0);
    assert(!font_atlas[0].identity && copied == 4);
    pool_live = 1;
    fake_images[2].img = (VkImage)(uintptr_t)8;
    arrive(0);
    assert(!font_atlas[2].identity && copied == 4);
    arrive(2);
    assert(copied == 5 && written == 5);
    puts("font ok");
}
