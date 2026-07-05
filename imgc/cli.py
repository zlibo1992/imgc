# -*- coding: utf-8 -*-
"""命令行入口。"""
import argparse
import sys

from .batch import compress
from .config import load_config
from .constants import WM_POSITIONS, IS_PRO


def main():
    parser = argparse.ArgumentParser(
        description="图片极致压缩：EXIF转正 → 可选缩放 → 单次编码(JPEG/WEBP/AVIF/JXL/PNG/AUTO)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("inputs", nargs="+", help="图片文件或文件夹（可多个）")
    parser.add_argument("-c", "--config", default=None, help="配置文件路径（默认根目录 config.py）")
    parser.add_argument("-o", "--out-dir", default=None, help="输出目录（覆盖配置文件）")
    parser.add_argument("--name", dest="output_name", default=None,
                        help="重命名模板，占位符 {name}{seq}{date}{time}{parent}，如 \"{name}_{seq}\"")
    parser.add_argument("--seq-start", dest="rename_seq_start", type=int, default=None, help="序号起始（默认1）")
    parser.add_argument("--seq-pad", dest="rename_seq_pad", type=int, default=None, help="序号补零位数（默认3）")
    parser.add_argument("-r", "--recursive", action="store_true", default=None, help="文件夹递归查找")
    parser.add_argument("--format", dest="output_format", default=None,
                        choices=["AUTO", "JPEG", "WEBP", "AVIF", "JXL", "PNG",
                                 "auto", "jpeg", "webp", "avif", "jxl", "png"],
                        help="输出格式；AUTO=按图像内容自动选最优")
    parser.add_argument("--preset", default=None,
                        help="配置预设：内置 photo/web/screenshot 或自定义预设名（GUI 保存的）；可被任意显式参数覆盖")
    parser.add_argument("--preset-file", dest="preset_file", default=None,
                        help="自定义预设文件路径（默认 %%APPDATA%%\\imgc_presets.json）")
    parser.add_argument("--quality", type=int, default=None, help="输出质量 0-100")
    parser.add_argument("--lossless", action="store_true", default=None,
                        help="无损编码（仅 WEBP/JXL/PNG，忽略 quality/target-kb）")
    parser.add_argument("--perceptual", action="store_true", default=None,
                        help="感知目标：自动搜“看不出差别”的最低质量（需 numpy；缺库自动退回固定质量）")
    parser.add_argument("--min-ssim", dest="perceptual_min_ssim", type=float, default=None,
                        help="感知目标的 SSIM 阈值：0.99≈视觉无损 / 0.98 高质 / 0.95 均衡 / 0.92 激进")
    parser.add_argument("--max-side", type=int, default=None, help="最长边像素上限（等比缩小）")
    parser.add_argument("--resize-mode", default=None,
                        choices=["none", "max_side", "percent", "exact", "fit"],
                        help="改尺寸模式：percent 按比例 / exact 精确宽高 / fit 适配框内")
    parser.add_argument("--resize-w", type=int, default=None, help="exact/fit 目标宽（可只给一边）")
    parser.add_argument("--resize-h", type=int, default=None, help="exact/fit 目标高")
    parser.add_argument("--resize-percent", type=float, default=None, help="percent 模式百分比（50=缩半）")
    parser.add_argument("--allow-upscale", action="store_true", default=None, help="允许放大（默认只缩不放）")
    parser.add_argument("--target-kb", type=int, default=None, help="目标体积 KB（自动逼近）")
    parser.add_argument("--workers", type=int, default=None, help="并行进程数（0=自动，1=串行）")
    parser.add_argument("--report", dest="report_path", default=None,
                        help="导出批量结果报告（.json/.csv/.md，按扩展名决定格式）")
    parser.add_argument("--no-progress", action="store_true", default=None, help="不显示进度条")
    # 文本导出：默认关闭（与 config.py 一致）；--text 开启，--no-text 显式关闭（向后兼容）
    txt = parser.add_mutually_exclusive_group()
    txt.add_argument("--text", dest="make_text", action="store_true", default=None,
                     help="额外导出压缩结果的 Base64 文本(.txt)")
    txt.add_argument("--no-text", dest="make_text", action="store_false", default=None,
                     help="不生成 Base64 文本(.txt)（默认）")
    parser.add_argument("--no-mozjpeg", action="store_true", default=None,
                        help="关闭 JPEG 的 mozjpeg 无损再优化（默认开启，缺库自动跳过）")
    parser.add_argument("--dry-run", action="store_true", default=None,
                        help="预演：只计算“预计省多少/几张跳过”，不写任何文件")

    # 水印
    wm = parser.add_argument_group("水印")
    wm.add_argument("--watermark", action="store_true", default=None, help="启用水印（需配合 --wm-text 或 --wm-image）")
    wm.add_argument("--wm-text", default=None, help="文字水印内容")
    wm.add_argument("--wm-image", default=None, help="图片/Logo 水印（PNG 路径）[暂不支持]")
    wm.add_argument("--wm-pos", dest="wm_position", default=None,
                    choices=WM_POSITIONS,
                    help="位置：九宫格或 tile 平铺")
    wm.add_argument("--wm-opacity", type=float, default=None, help="透明度 0-1")
    wm.add_argument("--wm-margin", type=float, default=None, help="距边比例（占最短边）")
    wm.add_argument("--wm-font", default=None, help="文字水印字体 TTF 路径")
    wm.add_argument("--wm-font-size", type=float, default=None, help="字号比例（占最短边）")
    wm.add_argument("--wm-color", default=None, help="文字颜色，如 #FFFFFF")
    wm.add_argument("--wm-stroke", type=int, default=None, help="描边宽 px")
    wm.add_argument("--wm-scale", type=float, default=None, help="Logo 宽占图宽比例 [暂不支持]")
    wm.add_argument("--wm-tile-density", type=float, default=None,
                    help="平铺间距倍数：越小越密（1.5=密，2=默认，3=稀疏）[暂不支持]")
    wm.add_argument("--wm-rotate", type=int, default=None,
                    help="水印旋转角度 -90~90（平铺时常配 30° 防盗图斜铺）[暂不支持]")

    # 元数据：互斥开关
    meta = parser.add_mutually_exclusive_group()
    meta.add_argument("--strip-metadata", dest="strip_metadata", action="store_true", default=None,
                      help="剥离 EXIF/GPS 等元数据（默认，传输更安全）")
    meta.add_argument("--keep-metadata", dest="strip_metadata", action="store_false", default=None,
                      help="保留 EXIF/ICC 等元数据")
    # 压后更大：互斥开关
    larger = parser.add_mutually_exclusive_group()
    larger.add_argument("--skip-larger", dest="skip_if_larger", action="store_true", default=None,
                        help="压后更大则放弃写出、保留原图（默认）")
    larger.add_argument("--keep-larger", dest="skip_if_larger", action="store_false", default=None,
                        help="即使压后更大也照常写出")
    # 已存在输出：互斥开关
    exist = parser.add_mutually_exclusive_group()
    exist.add_argument("--skip-existing", dest="skip_existing", action="store_true", default=None,
                       help="输出已存在则跳过（增量批处理）")
    exist.add_argument("--overwrite", dest="skip_existing", action="store_false", default=None,
                       help="覆盖已存在的输出（默认）")

    args = parser.parse_args()

    # 默认(未启用高级档):Logo/平铺密度/旋转参数会被压缩层 _enforce_community 复位,
    # 此处显式告警,避免用户照着 --help 传入后静默失效。
    if not IS_PRO:
        _ignored_pro = []
        if args.wm_image is not None:
            _ignored_pro.append(('--wm-image', 'Logo 图片水印'))
        if args.wm_scale is not None:
            _ignored_pro.append(('--wm-scale', 'Logo 宽比例'))
        if args.wm_tile_density is not None:
            _ignored_pro.append(('--wm-tile-density', '平铺密度'))
        if args.wm_rotate is not None:
            _ignored_pro.append(('--wm-rotate', '旋转角度'))
        if _ignored_pro:
            print('⚠️ 以下参数暂不支持，已忽略：', file=sys.stderr)
            for _flag, _desc in _ignored_pro:
                print(f'     {_flag}（{_desc}）', file=sys.stderr)
            print('     暂不支持：Logo 图片水印 / 平铺密度 / 旋转防盗图斜铺。', file=sys.stderr)

    # lossless 与 target-kb 同时指定:lossless 优先(target_kb 被忽略),告警以免用户误以为体积目标生效
    if args.lossless and args.target_kb:
        print('⚠️ --lossless 与 --target-kb 同时指定：lossless 优先，--target-kb 将被忽略',
              file=sys.stderr)

    # 命令行参数 → overrides（仅传用户显式指定的；布尔互斥项 None 表示未指定）
    overrides = {
        "out_dir": args.out_dir,
        "output_name": args.output_name,
        "rename_seq_start": args.rename_seq_start,
        "rename_seq_pad": args.rename_seq_pad,
        "recursive": args.recursive,
        "output_format": args.output_format.upper() if args.output_format else None,
        "quality": args.quality,
        "lossless": True if args.lossless else None,
        "perceptual": True if args.perceptual else None,
        "perceptual_min_ssim": args.perceptual_min_ssim,
        "max_side": args.max_side,
        "resize_mode": args.resize_mode,
        "resize_w": args.resize_w,
        "resize_h": args.resize_h,
        "resize_percent": args.resize_percent,
        "resize_allow_upscale": True if args.allow_upscale else None,
        "target_kb": args.target_kb,
        "workers": args.workers,
        "report_path": args.report_path,
        "make_text": args.make_text,
        "progress": False if args.no_progress else None,
        "mozjpeg": False if args.no_mozjpeg else None,
        "dry_run": True if args.dry_run else None,
        "watermark": True if args.watermark else None,
        "wm_text": args.wm_text,
        "wm_image": args.wm_image,
        "wm_position": args.wm_position,
        "wm_opacity": args.wm_opacity,
        "wm_margin": args.wm_margin,
        "wm_font": args.wm_font,
        "wm_font_size": args.wm_font_size,
        "wm_color": args.wm_color,
        "wm_stroke": args.wm_stroke,
        "wm_scale": args.wm_scale,
        "wm_tile_density": args.wm_tile_density,
        "wm_rotate": args.wm_rotate,
        "strip_metadata": args.strip_metadata,
        "skip_if_larger": args.skip_if_larger,
        "skip_existing": args.skip_existing,
    }
    try:
        cfg = load_config(args.config, preset=args.preset, preset_file=args.preset_file, **overrides)
    except ValueError as e:
        print(f"❌ 配置错误：{e}", file=sys.stderr)
        sys.exit(2)
    compress(args.inputs, config=cfg)
