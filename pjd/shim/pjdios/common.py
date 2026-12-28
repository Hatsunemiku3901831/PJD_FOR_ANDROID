"""装载器只在执行插件时提供本次解析的登记表。"""

_rows = {}


def hook_rows(kind, feature):
    return [row.fields for row in _rows.get((kind, feature), ())]


def require(condition, error):
    if not condition:
        raise ValueError(error)
