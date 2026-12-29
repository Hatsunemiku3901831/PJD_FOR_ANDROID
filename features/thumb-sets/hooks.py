from pjdios.common import hook_rows, require


def cuts(main_text, ctx):
    load, poll = hook_rows("cut", "thumb-sets")
    ready, batch, release = hook_rows("observe", "thumb-sets")
    gate = ready[1] & 255
    require(gate != 0 and [ready[1], batch[1], release[1]] == [gate | n << 8 for n in (1, 2, 3)],
            "小图门号或次序有误")
    require(ready[0] + 4 == load[0], "小图请求门应紧邻批量请求")
    call = int.from_bytes(bytes.fromhex(poll[2]), "little")
    require(call == 0x94000000 | (((batch[0] - poll[0]) // 4) & 0x3ffffff), "批量等待入口与观察门不符")
    return [load, poll]


def observers(main_text, ctx):
    return hook_rows("observe", "thumb-sets")
