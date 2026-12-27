# NX2Android edb8b502185b 的影片队列修复。日版和美版共用 main 的 build ID，沿用日版原生的 720p。
import struct

from nso_asm import B


def words(*xs):
    return struct.pack('<' + 'I' * len(xs), *xs).hex()


def call(pc, target):
    return words(B(pc, target) | 0x80000000)


# 通知队列满时，读者给自己发消息会阻塞。这里利用 RET 之后的 12 字节空隙，先连同 RET 核对。
RET = 0xd65f03c0
SEND = 0x9f9ce0
CHECK = 0x6f9144
BUILD = '179265bd41f7781dac979e7770201124'
CUTS = {
    BUILD: [
        (CHECK - 4, words(RET, 0, 0, 0),
         words(RET, 0xb9402c08, 0x35ffffc8, B(CHECK + 8, SEND)),
         '影片队列已有待处理消息时直接返回'),
        (0x6fb564, words(0xf1001d1f), words(0xf1007d1f),
         '影片纹理复制重试的帧数上限从 7 提高到 31'),
        (0x6f8fd8, call(0x6f8fd8, SEND), call(0x6f8fd8, CHECK), '合并视频解码器的重复自通知'),
        (0x6f9340, call(0x6f9340, SEND), call(0x6f9340, CHECK), '合并音频解码器的重复自通知'),
    ],
}

# RET 原位照抄。其余指令由新的队列检查、重试阈值和目标地址编码，不取原字作模板。
RECIPE_SOURCES = {
    BUILD: {
        CHECK - 4: [(4, CHECK - 4), (12, None)],
        0x6fb564: [(4, None)],
        0x6f8fd8: [(4, None)],
        0x6f9340: [(4, None)],
    }
}
