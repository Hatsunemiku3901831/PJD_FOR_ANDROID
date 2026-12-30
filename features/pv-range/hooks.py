from pjdios.common import hook_rows, require


def cuts(main_text, ctx):
    rows = hook_rows("cut", "pv-range")
    require(len(rows) == 5 and rows[0][2] == rows[1][2], "两处枚举和三处标志表改写须配套")
    # 长段原指令只在本机从已核过摘要和 build ID 的 main 读取。
    return [(at, before or main_text[at:at + len(code) // 2].hex(), code, note)
            for at, before, code, note in rows]


def observers(main_text, ctx):
    rows = hook_rows("observe", "pv-range")
    limits = hook_rows("cut", "pv-range")[:2]
    require(len(rows) == 2 and all(row[0] + 4 == limit[0] for row, limit in zip(rows, limits)),
            "跳号入口应紧邻两处枚举上界")
    return rows
