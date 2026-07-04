# -*- coding: utf-8 -*-
"""
imgc —— 图片极致压缩工具包。

模块划分：
  constants  常量与默认配置
  config     配置加载（load_config）
  encode     图像准备 / 自动格式选择 / 元数据 / 编码
  core       单张压缩（compress_image）/ 文件收集 / 并行 worker
  batch      批量压缩 + 进度条（compress）
  cli        命令行入口（main）

导入本包即会：注册可选编解码插件（AVIF/JXL）、修正 Windows 控制台编码。
子进程 import 本包时同样生效，保证并行 worker 里 AVIF/JXL 可用。
"""
import sys

# 注册可选编解码器插件（装了才有对应格式；没装则该格式不可用，其余照常）
try:
    import pillow_avif  # noqa: F401  -> 提供 AVIF
except ImportError:
    pass
try:
    import pillow_jxl  # noqa: F401  -> 提供 JXL (JPEG XL)
except ImportError:
    pass
try:
    import pillow_heif  # -> 提供 HEIC/HEIF 输入（iPhone 照片）
    pillow_heif.register_heif_opener()
except Exception:
    pass

# Windows 控制台默认 GBK，重设为 UTF-8 以正常输出 emoji / 中文 / 进度条方块
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

from .batch import compress                                    # noqa: E402
from .config import load_config                                # noqa: E402
from .constants import DEFAULT_CONFIG, DEFAULT_CONFIG_PATH      # noqa: E402
from .core import collect_images, compress_image               # noqa: E402

__all__ = [
    "compress", "compress_image", "load_config", "collect_images",
    "DEFAULT_CONFIG", "DEFAULT_CONFIG_PATH",
]
