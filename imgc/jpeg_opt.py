# -*- coding: utf-8 -*-
"""JPEG 无损再优化（mozjpeg）。

对已编码的 JPEG 字节重建最优 Huffman 表，零像素改动、纯减体积，
可与 quality / target_kb / perceptual 任意模式叠加。
缺库（mozjpeg-lossless-optimization 未安装）时原样返回，绝不报错——
契合本项目“找不到所需库自动降级”的一贯约定。
"""

# 后端探测结果缓存：None=未检测，""=无后端，"mozjpeg"=可用
_BACKEND = None


def _detect_backend():
    global _BACKEND
    if _BACKEND is not None:
        return _BACKEND
    try:
        import mozjpeg_lossless_optimization  # noqa: F401
        _BACKEND = "mozjpeg"
    except Exception:
        _BACKEND = ""
    return _BACKEND


def mozjpeg_backend():
    """返回后端名（"mozjpeg"）或 None（不可用）。供主进程一次性探测/提示。"""
    return _detect_backend() or None


def optimize_jpeg(data):
    """对 JPEG 字节做无损再优化。无后端、优化失败或反而变大时，原样返回入参。"""
    if _detect_backend() != "mozjpeg":
        return data
    try:
        import mozjpeg_lossless_optimization as m
        out = m.optimize(data)
        return out if out and len(out) < len(data) else data
    except Exception:
        return data
