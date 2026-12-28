from . import common as _common


def sites():
    return _common.hook_rows("observe", "long-lyrics")
