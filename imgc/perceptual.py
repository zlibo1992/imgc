# -*- coding: utf-8 -*-
"""感知质量目标：找出“肉眼看不出差别”的最低质量，从而最大化压缩。

用 SSIM 衡量重编码后的画质损失，二分搜索满足阈值的最低 quality。
后端三档自动降级：
  1) scikit-image  —— 最准（加窗 SSIM）
  2) numpy         —— 分块 SSIM 近似，仅需 numpy
  3) 都没有        —— 本模块函数返回 None / False，调用方回退到固定质量
所以本功能对“缺库”是安全的：不会报错，只会退回普通压缩。
"""
import io

from PIL import Image

from .constants import _Q_MIN, _Q_MAX

# 后端探测结果缓存："skimage" | "numpy" | ""（无）；None 表示尚未探测
_BACKEND = None


def _detect_backend():
    global _BACKEND
    if _BACKEND is not None:
        return _BACKEND
    try:
        import numpy  # noqa: F401  分块 SSIM 与 skimage 都依赖 numpy
    except Exception:
        _BACKEND = ""                     # 连 numpy 都没有 → 无法算 SSIM
        return _BACKEND
    try:
        from skimage.metrics import structural_similarity  # noqa: F401
        _BACKEND = "skimage"
    except Exception:
        _BACKEND = "numpy"
    return _BACKEND


def ssim_backend():
    """返回可用后端名（'skimage'/'numpy'）；都不可用时返回 None。"""
    return _detect_backend() or None


# ===================== SSIM 计算 =====================
def _to_luma_arr(img):
    """PIL 图 → 灰度 float32 numpy 数组（SSIM 在亮度通道上算，稳定且够用）。"""
    import numpy as np
    converted = img.convert("L")
    arr = np.asarray(converted, dtype=np.float32)   # dtype 由 uint8→float32 必拷贝,可安全关闭
    converted.close()
    return arr


def _block_ssim(a, b, win=8):
    """纯 numpy 分块 SSIM：把图切成 win×win 不重叠块，逐块算 SSIM 再平均。

    是 skimage 加窗版的轻量近似，单调性足够支撑质量二分搜索。
    """
    h, w = a.shape
    h2, w2 = h - h % win, w - w % win
    if h2 < win or w2 < win:               # 图太小，退化为全局 SSIM
        h2, w2, win = h, w, min(h, w)
    a = a[:h2, :w2].reshape(h2 // win, win, w2 // win, win)
    b = b[:h2, :w2].reshape(h2 // win, win, w2 // win, win)
    mu_a = a.mean(axis=(1, 3))
    mu_b = b.mean(axis=(1, 3))
    va = a.var(axis=(1, 3))
    vb = b.var(axis=(1, 3))
    cov = (a * b).mean(axis=(1, 3)) - mu_a * mu_b
    c1 = (0.01 * 255) ** 2
    c2 = (0.03 * 255) ** 2
    smap = ((2 * mu_a * mu_b + c1) * (2 * cov + c2)) / \
           ((mu_a ** 2 + mu_b ** 2 + c1) * (va + vb + c2))
    return float(smap.mean())


def _ssim(ref_arr, dec_img):
    """ref_arr：参考图亮度数组；dec_img：解码回来的 PIL 图。返回 [0,1] 的 SSIM。"""
    backend = _detect_backend()
    dec_arr = _to_luma_arr(dec_img)
    if backend == "skimage":
        from skimage.metrics import structural_similarity
        return float(structural_similarity(ref_arr, dec_arr, data_range=255))
    return _block_ssim(ref_arr, dec_arr)


# ===================== 感知目标编码 =====================
def encode_perceptual(img, fmt, cfg, meta, encode_fn):
    """二分搜索满足 SSIM 阈值的最低质量，返回 (data, quality, ssim)。

    - 达标者中取最低质量（体积最小）。
    - 若连最高质量都不达标，则返回最高质量的结果作兜底。
    - 无 SSIM 后端时返回 None，调用方应回退到固定质量。
    encode_fn 由调用方传入（即 encode._encode），避免循环导入。

    提速：二分用快档编码(fast=True)估 SSIM——AVIF/JXL 慢编码器快数倍；命中后
    用目标档位(fast=False)重编码并重算真实 SSIM。快档画质略低，搜出的质量可能
    比慢档直搜偏高 1-2 档（体积略大），属可接受的次优——感知阈值本身是软目标。
    """
    if _detect_backend() == "":
        return None

    thr = float(cfg.get("perceptual_min_ssim", 0.98))
    ref_arr = _to_luma_arr(img)                    # 参考 = 已转正/缩放后的原图

    lo, hi = _Q_MIN, _Q_MAX
    best_q = None                                   # 达标里最低质量
    while lo <= hi:
        q = (lo + hi) // 2
        data = encode_fn(img, fmt, q, cfg, meta, fast=True)
        with Image.open(io.BytesIO(data)) as dec:
            s = _ssim(ref_arr, dec)
        if s >= thr:
            best_q = q
            hi = q - 1                             # 已达标 → 试更低质量、更小体积
        else:
            lo = q + 1                             # 不达标 → 提高质量
    if best_q is not None:
        # 目标档位重编码 + 重算真实 SSIM（快档结果只用于估质量）
        data = encode_fn(img, fmt, best_q, cfg, meta)
        with Image.open(io.BytesIO(data)) as dec:
            s = _ssim(ref_arr, dec)
        return (data, best_q, s)

    # 连最高质量都不达标：用最高质量兜底（尽量保画质）
    data = encode_fn(img, fmt, _Q_MAX, cfg, meta)
    with Image.open(io.BytesIO(data)) as dec:
        s = _ssim(ref_arr, dec)
    return (data, _Q_MAX, s)
