import difflib

MASK = "******"


def unified_diff(expected, actual, fromfile="平台配置", tofile="线上配置"):
    """计算 unified diff 文本；无差异返回空串。"""
    if expected == actual:
        return ""
    return "".join(difflib.unified_diff(
        (expected or "").splitlines(keepends=True),
        (actual or "").splitlines(keepends=True),
        fromfile=fromfile, tofile=tofile))
