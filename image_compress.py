"""
图片极致压缩工具（面向：尽可能压小，用于保存 / 拷贝 / 传输）

本文件为入口兼门面：真正的实现拆分在 imgc/ 包中（constants/config/encode/core/batch/cli）。
保持两种用法不变：
  1) 命令行：
       python image_compress.py 图.png
       python image_compress.py ./photos -r -o out
       python image_compress.py 图.png --format AUTO            # 按内容自动选最优格式
       python image_compress.py 图.png --target-kb 200 --max-side 1920
       python image_compress.py ./photos -r --skip-existing     # 增量批处理，跳过已压过的
       python image_compress.py 图.png --keep-metadata          # 保留 EXIF/GPS
       python image_compress.py ./photos -r --dry-run           # 预演：只算不写盘

  2) 作为函数库导入：
       from image_compress import compress, compress_image, load_config
       compress(["a.png", "./photos"], recursive=True)
       compress_image("图.png", target_kb=200, max_side=1920)
       cfg = load_config("my_config.py"); cfg["quality"] = 70
       compress(["图.png"], config=cfg)

新特性：
  - output_format="AUTO"：图形/截图→无损 WEBP/PNG，照片→有损 AVIF（自动挑最优）
  - skip_if_larger：压后更大则放弃写出、保留原图（不再产出“越压越大”的废文件）
  - strip_metadata：默认剥离 EXIF/GPS，传输更安全；--keep-metadata 可保留
  - skip_existing：输出已存在则跳过，支持增量批处理
  - 批量进度条

配置项统一放在 config.py（详见该文件），函数/命令行传参可临时覆盖。

⚠️ 安全：config.py 用 AST 安全解析（仅字面量赋值，不执行任意代码），加载第三方配置无 RCE 风险。
⚠️ 本工具永不覆盖原图：输出一律为 “{原名}_compressed.{ext}”。
"""
from imgc import (DEFAULT_CONFIG, DEFAULT_CONFIG_PATH, collect_images,
                  compress, compress_image, load_config)
from imgc.cli import main

__all__ = [
    "compress", "compress_image", "load_config", "collect_images",
    "DEFAULT_CONFIG", "DEFAULT_CONFIG_PATH", "main",
]

if __name__ == "__main__":
    # exe 打包（PyInstaller）下多进程必需：spawn 子进程会重新执行入口，需此守卫路由到 worker
    import multiprocessing
    multiprocessing.freeze_support()
    main()
