# -*- coding: utf-8 -*-
"""图像准备、格式自动选择、元数据处理与编码。"""
import io

from PIL import Image, ImageOps

from .constants import _ALPHA_FORMATS, _LOSSLESS_FORMATS, _Q_MIN, _Q_MAX, _MIN_SIDE


# ===================== 可用格式探测 =====================
# 缓存：插件在包 import 时已注册（imgc/__init__.py），首次探测后即可复用，
# 避免每次调用都 Image.init() + 重建集合。
_AVAILABLE_FORMATS = None


def available_formats():
    """当前 Pillow（含已装插件）能写出的格式集合，如 {'JPEG','PNG','WEBP','AVIF','JXL'}。
    结果缓存：插件在包导入时已注册，运行期不变。"""
    global _AVAILABLE_FORMATS
    if _AVAILABLE_FORMATS is None:
        Image.init()                    # Pillow 懒注册：确保内置(WEBP等)与插件都已登记进 Image.SAVE
        _AVAILABLE_FORMATS = frozenset(Image.SAVE.keys())
    return _AVAILABLE_FORMATS


# ===================== 图像准备：转正 + 转模式 + 缩放 =====================
def _resample():
    """兼容不同 Pillow 版本的高质量重采样枚举。"""
    return getattr(Image, "LANCZOS", getattr(getattr(Image, "Resampling", Image), "LANCZOS", 1))


def apply_resize(img, cfg):
    """按 cfg 的 resize_mode 改尺寸。返回处理后的图像（可能是原图）。
      none    : 不改
      max_side: 限最长边（默认只缩不放）—— 兼容旧 max_side 用法
      percent : 按 resize_percent 百分比缩放
      exact   : 精确到 resize_w×resize_h；只给一边则另一边按比例
      fit     : 等比缩放使其"恰好装进" resize_w×resize_h 框内
    resize_allow_upscale=False 时，任何模式都不会把图放大（超出原尺寸则截到原尺寸）。
    """
    mode = (cfg.get("resize_mode") or "none").lower()
    if mode == "none" and cfg.get("max_side"):
        mode = "max_side"                     # 只设了 max_side、没设 resize_mode → 走最长边模式
    if mode == "none":
        return img

    w, h = img.size
    allow_up = bool(cfg.get("resize_allow_upscale"))
    rs = _resample()

    def _clamp(tw, th):
        tw, th = max(1, int(round(tw))), max(1, int(round(th)))
        if not allow_up:                      # 不允许放大：目标不得超过原尺寸
            tw, th = min(tw, w), min(th, h)
        return tw, th

    if mode == "max_side":
        ms = cfg.get("max_side")
        if not ms:
            return img
        longest = max(w, h)
        if longest <= ms and not allow_up:
            return img
        scale = ms / longest
        tw, th = _clamp(w * scale, h * scale)
    elif mode == "percent":
        p = float(cfg.get("resize_percent") or 100)
        tw, th = _clamp(w * p / 100.0, h * p / 100.0)
    elif mode == "exact":
        rw, rh = cfg.get("resize_w"), cfg.get("resize_h")
        if rw and rh:
            tw, th = rw, rh                    # 拉伸到精确宽高
        elif rw:
            tw, th = rw, h * rw / w            # 只给宽 → 高按比例
        elif rh:
            tw, th = w * rh / h, rh            # 只给高 → 宽按比例
        else:
            return img
        tw, th = _clamp(tw, th)
    elif mode == "fit":
        rw, rh = cfg.get("resize_w"), cfg.get("resize_h")
        if not rw and not rh:
            return img
        rw = rw or 10**9
        rh = rh or 10**9
        scale = min(rw / w, rh / h)
        if scale >= 1 and not allow_up:
            return img
        tw, th = _clamp(w * scale, h * scale)
    else:
        return img

    if (tw, th) == (w, h):
        return img
    return img.resize((tw, th), rs)


def _prepare(img, cfg, fmt):
    """EXIF 转正、按输出格式转模式、按 cfg 改尺寸。返回处理后的新图像。"""
    if cfg.get("auto_orient", True):
        img = ImageOps.exif_transpose(img)          # 按 EXIF 方向转正
    if fmt in _ALPHA_FORMATS:
        # 支持透明的格式：保留 alpha，仅把调色板等特殊模式转成通用模式
        if img.mode in ("P", "PA"):
            img = img.convert("RGBA")
        elif img.mode not in ("RGB", "RGBA", "L", "LA"):
            img = img.convert("RGB")
    else:
        # JPEG 不支持 alpha，统一走 RGB
        if img.mode not in ("RGB", "L"):
            img = img.convert("RGB")
    img = apply_resize(img, cfg)
    return img


# ===================== 自动格式选择 =====================
def _has_alpha(img):
    return img.mode in ("RGBA", "LA", "PA") or (img.mode == "P" and "transparency" in img.info)


def resolve_auto_format(img, cfg):
    """
    按图像内容自动选最优格式，返回 (fmt, lossless)。
      - 图形/截图/logo（颜色数少、边缘锐利）→ 无损 WEBP/PNG（保边缘，压得也小）
      - 照片（颜色连续丰富）→ 有损 AVIF（同画质最小），无 AVIF 退 WEBP，再退 JPEG
      - 设了 target_kb 时一律走有损（目标体积优先）
    """
    avail = available_formats()
    alpha = _has_alpha(img)
    target = cfg.get("target_kb")

    # 缩略图上统计颜色数：多于阈值 → 返回 None → 判为“照片”
    probe = img.convert("RGB")
    try:
        probe.thumbnail((200, 200), Image.NEAREST)
        is_graphic = probe.getcolors(maxcolors=4096) is not None
    finally:
        probe.close()

    if is_graphic and not target:
        fmt = "WEBP" if "WEBP" in avail else "PNG"
        return fmt, True

    # 照片 / 目标体积模式 → 有损，选能用的最小格式
    if "AVIF" in avail:
        fmt = "AVIF"
    elif "WEBP" in avail:
        fmt = "WEBP"
    else:
        fmt = "JPEG"
    if alpha and fmt == "JPEG":                       # 带透明但只有 JPEG 可用 → 换支持 alpha 的
        fmt = "WEBP" if "WEBP" in avail else "PNG"
    return fmt, False


# ===================== 元数据（EXIF/ICC）收集 =====================
def collect_meta(img, cfg, fmt):
    """按配置决定保留哪些元数据。strip_metadata=True（默认）返回 None → 全部剥离。"""
    if cfg.get("strip_metadata", True):
        return None
    if fmt == "JXL":                                  # JXL 插件对 exif 支持不稳定，保留元数据请用 WEBP/PNG
        return None
    meta = {}
    try:
        exif = img.getexif()
        if exif:
            if 274 in exif:                           # 方向已烘进像素，重置方向标记避免二次旋转
                exif[274] = 1
            b = exif.tobytes()
            if b:
                meta["exif"] = b
    except Exception:
        pass
    icc = img.info.get("icc_profile")
    if icc:
        meta["icc_profile"] = icc
    return meta or None


def _apply_meta(kw, fmt, meta):
    """把元数据并入 save 参数（按格式支持情况）。"""
    if not meta:
        return kw
    if fmt in ("JPEG", "WEBP", "AVIF", "PNG"):
        if "exif" in meta:
            kw["exif"] = meta["exif"]
        if "icc_profile" in meta:
            kw["icc_profile"] = meta["icc_profile"]
    return kw


# ===================== 单次编码为字节 =====================
def _encode(img, fmt, quality, cfg, meta=None, fast=False):
    """把图像编码成指定格式的二进制。cfg['lossless'] 为真且格式支持时走无损。

    fast=True 用更快但体积略大的档位（AVIF speed↑/JXL effort↓/WEBP method↓），
    仅供 target_kb / 感知搜索的中间步骤加速；最终结果必须用 fast=False 编码，
    以保证画质与体积目标不受快档影响。JPEG/PNG 无档位概念，fast 对它们无效。
    """
    buf = io.BytesIO()
    lossless = bool(cfg.get("lossless")) and fmt in _LOSSLESS_FORMATS
    if fmt == "JPEG":
        kw = dict(format="JPEG", quality=quality,
                  optimize=cfg["jpg_optimize"],
                  progressive=cfg["jpg_progressive"],
                  subsampling=cfg["jpg_subsampling"])
    elif fmt == "WEBP":
        kw = dict(format="WEBP", method=1 if fast else cfg["webp_method"])
        if lossless:
            kw["lossless"] = True
        else:
            kw.update(quality=quality, lossless=False)
    elif fmt == "AVIF":
        kw = dict(format="AVIF", quality=quality)
        if fast:
            kw["speed"] = 10                     # 搜索：speed 10 比 default(6) 快 ~3x，体积仅 +2%
    elif fmt == "JXL":
        kw = dict(format="JXL")
        if lossless:
            kw["lossless"] = True
        else:
            kw["quality"] = quality
        if fast:
            kw["effort"] = 2                     # 搜索：低 effort 编码快数倍，体积略大
    elif fmt == "PNG":
        kw = dict(format="PNG", optimize=True)        # PNG 恒为无损
    else:
        raise ValueError(f"不支持的输出格式：{fmt}")
    _apply_meta(kw, fmt, meta)
    img.save(buf, **kw)
    data = buf.getvalue()
    # JPEG 无损再优化（mozjpeg）：像素不变、体积更小。缺库时 optimize_jpeg 原样返回。
    if fmt == "JPEG" and cfg.get("mozjpeg", True):
        from .jpeg_opt import optimize_jpeg
        data = optimize_jpeg(data)
    return data


# ===================== 目标体积逼近：先二分质量，仍超标则降尺寸 =====================
def _encode_to_target(img, fmt, cfg, target_bytes, meta=None):
    """返回 (data, final_size)：在 <= target_bytes 前提下尽量保留画质/尺寸。

    提速：质量二分用快档编码(fast=True)估体积——AVIF/JXL/WEBP 慢编码器快数倍。
    确定质量后用目标档位(fast=False)编码最终结果；慢档压得更小，故最终体积
    必 <= 快档体积 <= target（插件异常反超时退一档质量兜底）。降尺寸仍用 LANCZOS
    保画质（降尺寸次数少，非性能瓶颈）。
    """
    working = img
    while True:
        # 二分找"不超标的最高质量"——搜索用快档加速
        best_q = None
        lo, hi = _Q_MIN, _Q_MAX
        while lo <= hi:
            q = (lo + hi) // 2
            data = _encode(working, fmt, q, cfg, meta, fast=True)
            if len(data) <= target_bytes:
                best_q = q
                lo = q + 1          # 还有余量，尝试更高质量
            else:
                hi = q - 1
        if best_q is not None:
            # 用目标档位在 best_q 编码最终结果（慢档 <= 快档，必仍达标）
            data = _encode(working, fmt, best_q, cfg, meta)
            if len(data) <= target_bytes:
                return data, working.size
            # 极端情况：慢档反超 → 退一档质量兜底
            return _encode(working, fmt, max(_Q_MIN, best_q - 1), cfg, meta), working.size
        # 快档最低质量仍超标：慢档压得更小，先试慢档最低质量，避免不必要的降尺寸
        data = _encode(working, fmt, _Q_MIN, cfg, meta)
        if len(data) <= target_bytes:
            return data, working.size
        # 慢档最低也超标 → 缩尺寸后重试
        w, h = working.size
        if max(w, h) <= _MIN_SIDE:
            # 已缩到下限仍超标，返回最低质量兜底(data 与 266 行同参数编码,复用即可)
            return data, working.size
        working = working.resize((max(1, int(w * 0.8)), max(1, int(h * 0.8))), _resample())


# ===================== 动图保帧编码 =====================
def _encode_animated(im, fmt, cfg):
    """把多帧动图逐帧处理（转正/缩放/水印）后编码为 animated 格式，返回 (data, first_frame_size)。

    仅支持 WEBP（动图保帧的默认目标；GIF 未纳入输出格式 choices）。逐帧 _prepare +
    apply_watermark，再用 save_all=True 串成动图；duration/loop 取自动图 info。
    感知/目标体积模式不作用于动图——由调用方告警并退回固定 quality。
    """
    from .watermark import apply_watermark   # 延迟 import，避免 encode ↔ watermark 循环

    n = getattr(im, "n_frames", 1) or 1
    frames = []
    durations = []
    loop = im.info.get("loop", 0)
    for i in range(n):
        im.seek(i)
        frame = _prepare(im, cfg, fmt)
        frame = apply_watermark(frame, cfg)
        frames.append(frame)
        d = im.info.get("duration")
        durations.append(d if d and d > 0 else 100)

    buf = io.BytesIO()
    lossless = bool(cfg.get("lossless")) and fmt in _LOSSLESS_FORMATS
    kw = dict(format=fmt, save_all=True, append_images=frames[1:],
              duration=durations, loop=loop)
    if fmt == "WEBP":
        kw["method"] = cfg["webp_method"]
        if lossless:
            kw["lossless"] = True
        else:
            kw["quality"] = cfg["quality"]
            kw["lossless"] = False
    frames[0].save(buf, **kw)
    return buf.getvalue(), frames[0].size
