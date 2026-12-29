from pjdios.common import hook_rows


# 未装特定 DLC 时也要先查挂在 dlc_patch 下的表。
def cuts(main_text, ctx):
    return hook_rows("cut", "dlc-patch")
