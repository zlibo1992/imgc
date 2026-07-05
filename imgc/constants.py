# -*- coding: utf-8 -*-
"""常量与默认配置（无外部依赖，供全包共享）。"""
import os

# 高级档开关:False=默认(基础档);True=启用高级档(Logo 水印等)。
# 用环境变量 IMGC_PRO=1 临时启用,方便对比两版 UI。
IS_PRO = os.environ.get("IMGC_PRO", "").strip() in ("1", "true", "yes")

# 各输出格式对应的扩展名
_FORMAT_EXT = {"JPEG": ".jpg", "WEBP": ".webp", "AVIF": ".avif", "JXL": ".jxl", "PNG": ".png"}
# 支持无损编码的格式
_LOSSLESS_FORMATS = {"WEBP", "JXL", "PNG"}
# 支持透明通道的格式
_ALPHA_FORMATS = {"WEBP", "AVIF", "JXL", "PNG"}

# 目标体积模式下，质量二分的搜索范围与最小可缩到的尺寸
_Q_MIN, _Q_MAX = 10, 95
_MIN_SIDE = 320

# 水印位置：九宫格 9 个 + "tile" 平铺（CLI choices / 水印校验共用，避免多处重复定义）
WM_POSITIONS = ["nw", "n", "ne", "w", "c", "e", "sw", "s", "se", "tile"]
WM_POSITIONS_9 = frozenset(WM_POSITIONS) - {"tile"}   # 仅九宫格（不含 tile）

# 配置文件默认路径：包所在目录的上一级（即 image_compress/ 根目录）下的 config.py
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_CONFIG_PATH = os.path.join(_ROOT, "config.py")

# 兜底默认配置（config.py 缺失或缺字段时使用）
DEFAULT_CONFIG = {
    "output_format": "JPEG",   # 也可填 "AUTO"：按图像内容自动选最优格式
    "quality": 75,
    "lossless": False,
    "perceptual": False,        # 感知目标：搜“看不出差别”的最低质量（需 numpy，最好装 scikit-image）
    "perceptual_min_ssim": 0.98,  # SSIM 阈值：0.99≈视觉无损，0.98 高质，0.95 均衡，0.92 激进
    "mozjpeg": True,            # JPEG 无损再优化（需 mozjpeg-lossless-optimization；缺库自动跳过，不报错）
    "dry_run": False,           # 预演：只计算“预计省多少/几张跳过”，不写任何文件
    # 水印（默认关闭；启用需 watermark=True 且至少给 wm_text 或 wm_image）
    "watermark": False,
    "wm_text": None,            # 文字水印内容
    "wm_image": None,           # 图片/Logo 水印（PNG 路径）
    "wm_position": "se",        # nw/n/ne/w/c/e/sw/s/se 九宫格，或 tile 平铺
    "wm_opacity": 0.5,          # 透明度 0-1
    "wm_margin": 0.03,          # 距边距离，占最短边比例
    "wm_font": None,            # 文字水印字体 TTF 路径；None=自动找系统中文字体
    "wm_font_size": 0.05,       # 字号，占最短边比例
    "wm_color": "#FFFFFF",      # 文字颜色
    "wm_stroke": None,          # 描边宽(px)；None=自动细描边保可读
    "wm_scale": 0.15,           # Logo 宽度占图宽比例
    "wm_tile_density": 2.0,     # 平铺间距倍数：值越小水印越密（1.5=密，2=默认，3=稀疏）
    "wm_rotate": 0,             # 水印旋转角度（-90~90，0=不转；平铺时常用 30°防盗图斜铺）
    "max_side": None,
    "resize_mode": "none",      # none/max_side/percent/exact/fit（none 时若设了 max_side 则按 max_side）
    "resize_w": None,           # exact/fit 模式的目标宽（可只给一边）
    "resize_h": None,           # exact/fit 模式的目标高
    "resize_percent": None,     # percent 模式的百分比（50=缩半，200=放大一倍，需 allow_upscale）
    "resize_allow_upscale": False,  # 是否允许放大（默认只缩不放）
    "target_kb": None,
    "auto_orient": True,
    "strip_metadata": True,    # 剥离 EXIF/GPS 等元数据（传输更安全、更小）
    "skip_if_larger": True,    # 压缩后若比原图还大，则放弃写出、保留原图
    "skip_existing": False,    # 输出已存在则跳过（增量批处理用；改了参数记得关掉或删旧输出）
    "progress": True,          # 批量时显示进度条
    "jpg_optimize": True,
    "jpg_progressive": False,
    "jpg_subsampling": "4:2:0",
    "webp_method": 6,
    "make_text": False,       # 额外生成压缩结果的 Base64 文本(.txt)；默认关闭，CLI --text 开启
    "out_dir": None,
    "output_name": None,        # 重命名模板，如 "{name}_{seq}"；None=沿用 {原名}_compressed
                                # 占位符：{name} 原名 / {seq} 序号 / {date} / {time} / {parent} 父目录名
    "rename_seq_start": 1,      # 序号起始
    "rename_seq_pad": 3,        # 序号补零位数（3 → 001）；0 = 不补零
    "recursive": False,
    "workers": 0,
    "report_path": None,        # 批量结果报告导出路径（.json/.csv，按扩展名决定格式；None=不导出）
    "supported_exts": [".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff", ".tif", ".gif",
                       ".heic", ".heif"],
}

# 配置预设：常用场景的参数组合。优先级 DEFAULT_CONFIG < config.py < 预设 < 传参。
# CLI --preset photo|web|screenshot 加载；任何显式参数都会覆盖预设对应项。
PRESETS = {
    "photo": {                # 照片：AVIF 同画质最小，剥离元数据（需 pillow-avif-plugin）
        "output_format": "AVIF",
        "quality": 60,
        "strip_metadata": True,
        "skip_if_larger": True,
    },
    "web": {                  # Web 发布：AUTO 选格式 + 限最长边 1920 + 剥离元数据
        "output_format": "AUTO",
        "max_side": 1920,
        "strip_metadata": True,
        "skip_if_larger": True,
    },
    "screenshot": {           # 截图/图形/logo：无损 WEBP 保边缘锐利（Pillow 内置，无需插件）
        "output_format": "WEBP",
        "lossless": True,
        "strip_metadata": True,
    },
}


def _enforce_community(cfg):
    """压缩层强制:默认(未启用高级档)时把 Logo/平铺密度/旋转字段复位,不论从 GUI/CLI/API 哪进来。

    与 GUI 的 IS_PRO 显隐(仅"建议")互补 —— 这里是"墙":即便 config.py 里写了
    wm_image,默认跑出来也没有 Logo 水印。
    报告导出不受影响,此处不动 report_path。
    IS_PRO=True 时原样返回(不改调用方 dict)。
    """
    if IS_PRO:
        return cfg
    cfg = dict(cfg)                       # 不改调用方的 dict
    # 未启用高级档时复位:Logo 图片水印 / 平铺密度调参 / 旋转防盗图斜铺
    cfg["wm_image"] = None
    cfg["wm_rotate"] = 0
    cfg["wm_tile_density"] = DEFAULT_CONFIG["wm_tile_density"]
    return cfg
