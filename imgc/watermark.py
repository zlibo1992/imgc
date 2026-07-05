# -*- coding: utf-8 -*-
"""水印：文字 + 图片 Logo。

在流水线的"改尺寸之后、编码之前"叠加水印,因此水印大小相对最终尺寸稳定。
支持 9 宫格定位 + 平铺(tile)、透明度、描边。
文字水印找不到中文字体时自动退回默认位图字体(英文可用),契合"缺库/缺字体自动降级"的约定。
"""
import os

from PIL import Image, ImageColor, ImageDraw, ImageFont

from .constants import WM_POSITIONS_9

# ---- Logo 图片水印渲染扩展点 ----
# Logo 渲染经 register_logo_drawer 注册;未注册则 apply_watermark
# 收到 wm_image 时静默跳过(不渲 Logo)。
_PRO_LOGO_DRAWER = None


def register_logo_drawer(fn):
    """注册 Logo 渲染器(由扩展包调用)。

    签名:fn(overlay, cfg, logo_path, W, H, opacity, pos, margin) → None(直接画到 overlay 上)。
    """
    global _PRO_LOGO_DRAWER
    _PRO_LOGO_DRAWER = fn


# 自动查找的系统字体候选(优先含中文字形者)
_WIN_FONT_CANDIDATES = ["msyh.ttc", "msyhbd.ttc", "simhei.ttf", "simsun.ttc",
                        "deng.ttf", "arial.ttf"]
_OTHER_FONT_CANDIDATES = ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                          "/System/Library/Fonts/PingFang.ttc",
                          "/System/Library/Fonts/STHeiti Medium.ttc"]

_AUTO_FONT = None   # 缓存自动解析结果：None=未查，""=没找到，或字体路径


def _auto_font_path():
    global _AUTO_FONT
    if _AUTO_FONT is not None:
        return _AUTO_FONT or None
    fonts_dir = os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts")
    for name in _WIN_FONT_CANDIDATES:
        p = os.path.join(fonts_dir, name)
        if os.path.isfile(p):
            _AUTO_FONT = p
            return p
    for p in _OTHER_FONT_CANDIDATES:
        if os.path.isfile(p):
            _AUTO_FONT = p
            return p
    _AUTO_FONT = ""
    return None


def resolve_font_path(user_font=None):
    """用户指定字体优先(存在才用),否则自动找系统字体;都没有返回 None。"""
    if user_font and os.path.isfile(user_font):
        return user_font
    return _auto_font_path()


def watermark_font_status(cfg):
    """供主进程一次性检查:返回 (字体路径或None, 需要中文但缺字体)。"""
    fp = resolve_font_path(cfg.get("wm_font"))
    text = cfg.get("wm_text") or ""
    needs_cjk = any(ord(ch) > 127 for ch in text)
    return fp, (needs_cjk and not fp)


def _load_font(cfg, W, H):
    """返回 (font, px)。找不到 TTF 时退回默认位图字体。"""
    px = max(12, int(min(W, H) * float(cfg.get("wm_font_size") or 0.05)))
    fp = resolve_font_path(cfg.get("wm_font"))
    if fp:
        try:
            return ImageFont.truetype(fp, px), px
        except Exception:
            pass
    try:
        return ImageFont.load_default(), px       # 新版 Pillow 支持 size 参数则更好
    except Exception:
        return ImageFont.load_default(), px


def _parse_color(c, opacity):
    try:
        r, g, b = ImageColor.getrgb(c)[:3]
    except Exception:
        r, g, b = 255, 255, 255
    return (r, g, b, int(255 * max(0.0, min(1.0, opacity))))


def _anchor_xy(pos, W, H, bw, bh, margin):
    """按 9 宫格定位左上角坐标。"""
    left, right, cx = margin, W - bw - margin, (W - bw) // 2
    top, bottom, cy = margin, H - bh - margin, (H - bh) // 2
    xmap = {"nw": left, "w": left, "sw": left, "n": cx, "c": cx, "s": cx,
            "ne": right, "e": right, "se": right}
    ymap = {"nw": top, "n": top, "ne": top, "w": cy, "c": cy, "e": cy,
            "sw": bottom, "s": bottom, "se": bottom}
    return xmap.get(pos, right), ymap.get(pos, bottom)


def _tile_points(W, H, bw, bh, density=2.0):
    """平铺网格左上角坐标序列。density 越小块越密（间距 = 块尺寸 × density）。"""
    k = max(1.0, float(density or 2.0))
    step_x, step_y = max(1, int(bw * k)), max(1, int(bh * k))
    ys = range(step_y // 4, H, step_y)
    xs = range(step_x // 4, W, step_x)
    return [(x, y) for y in ys for x in xs]


def _rotated(layer, cfg):
    """按 wm_rotate 旋转水印图层(绕中心),返回新图层。负角逆时针。

    expand=True:画布扩大到容纳整个旋转图层,不裁切四角;调用方按返回图层实际尺寸
    定位/平铺(旋转后尺寸变大)。
    """
    try:
        ang = float(cfg.get("wm_rotate") or 0)
    except (TypeError, ValueError):
        ang = 0
    if not ang:
        return layer
    return layer.rotate(ang, resample=Image.BICUBIC, expand=True, fillcolor=(0, 0, 0, 0))


def _draw_text(overlay, cfg, text, W, H, opacity, pos, margin):
    font, px = _load_font(cfg, W, H)
    color = _parse_color(cfg.get("wm_color", "#FFFFFF"), opacity)
    stroke = cfg.get("wm_stroke")
    stroke_w = int(stroke) if stroke is not None else max(1, px // 16)  # 默认细描边保可读
    stroke_fill = (0, 0, 0, int(255 * max(0.0, min(1.0, opacity))))
    # 先在小画布上画单个文字块，便于整体旋转
    tmp = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(tmp)
    bbox = draw.textbbox((0, 0), text, font=font, stroke_width=stroke_w)
    bw, bh = bbox[2] - bbox[0], bbox[3] - bbox[1]
    draw.text((-bbox[0], -bbox[1]), text, font=font, fill=color,
              stroke_width=stroke_w, stroke_fill=stroke_fill)
    density = cfg.get("wm_tile_density", 2.0)

    if pos == "tile":
        block = tmp.crop((0, 0, bw, bh))
        block = _rotated(block, cfg)
        bw2, bh2 = block.size
        for x, y in _tile_points(W, H, bw2, bh2, density):
            overlay.alpha_composite(block, (x, y))
    else:
        block = tmp.crop((0, 0, bw, bh))     # 紧文字 bbox,与平铺一致
        block = _rotated(block, cfg)          # expand=True → 扩大画布、不裁角
        bx, by = block.size
        x, y = _anchor_xy(pos, W, H, bx, by, margin)
        overlay.alpha_composite(block, (x, y))


# Logo 图片水印渲染经扩展点提供(见模块顶部 register_logo_drawer)。


def apply_watermark(img, cfg):
    """按 cfg 叠加水印,返回处理后的图像。未启用或无内容时原样返回。"""
    if not cfg.get("watermark"):
        return img
    text = cfg.get("wm_text")
    logo = cfg.get("wm_image")
    if not text and not logo:
        return img

    base = img.convert("RGBA")
    W, H = base.size
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    opacity = float(cfg.get("wm_opacity", 0.5))
    pos = (cfg.get("wm_position") or "se").lower()
    if pos not in WM_POSITIONS_9 and pos != "tile":
        pos = "se"
    margin = int(min(W, H) * float(cfg.get("wm_margin", 0.03)))

    if logo and _PRO_LOGO_DRAWER is not None:
        _PRO_LOGO_DRAWER(overlay, cfg, logo, W, H, opacity, pos, margin)
    if text:
        _draw_text(overlay, cfg, text, W, H, opacity, pos, margin)

    out = Image.alpha_composite(base, overlay)
    # 保留带透明格式的 alpha;JPEG 等无 alpha 格式转回 RGB
    if img.mode in ("RGBA", "LA"):
        return out
    return out.convert("RGB")
