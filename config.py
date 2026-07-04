# -*- coding: utf-8 -*-
"""
图片压缩配置文件
直接修改下面的值即可；函数传参 / 命令行参数可临时覆盖这里的设置。
目标：在可接受画质下尽可能压小，用于保存 / 拷贝 / 传输。
"""

# ===== 输出格式 =====
output_format = "JPEG"   # JPEG(兼容最好) / WEBP(更小) / AVIF(同画质最小) / JXL / PNG / AUTO
                         # AUTO = 按图像内容自动选：图形/截图→无损 WEBP/PNG，照片→有损 AVIF
                         # AVIF 需 pillow-avif-plugin，JXL 需 pillow-jxl-plugin
quality = 75             # 输出质量 0-100，越低越小（启用 target_kb 或 lossless 时被忽略）
lossless = False         # 无损编码（仅 WEBP/JXL/PNG）：零像素损失，忽略 quality/target_kb

# ===== 感知目标（画质自适应，压缩率天花板）=====
perceptual = False       # True = 自动搜“肉眼看不出差别”的最低质量（比固定 quality 更省更稳）
                         # 需要 numpy（最好再装 scikit-image 更准）；缺库会自动退回固定 quality
                         # 优先级：lossless / target_kb 生效时忽略本项
perceptual_min_ssim = 0.98  # SSIM 阈值：0.99≈视觉无损 / 0.98 高质 / 0.95 均衡 / 0.92 激进（越低越小）

# ===== 缩放（对体积影响最大）=====
max_side = None          # 最长边像素上限，超过则等比缩小；None = 保持原分辨率
                         # 例：网页/预览设 1920，缩略图设 800

# ===== 改尺寸（进阶，比 max_side 更灵活）=====
resize_mode = "none"     # none / max_side / percent / exact / fit
                         #   percent = 按百分比；exact = 精确宽高(可只给一边)；fit = 等比装进宽高框
                         # none 且设了 max_side 时，自动按 max_side 处理
resize_w = None          # exact/fit 的目标宽
resize_h = None          # exact/fit 的目标高
resize_percent = None    # percent 的百分比：50=缩一半，200=放大一倍(需 allow_upscale)
resize_allow_upscale = False  # 是否允许放大；默认只缩不放，避免拉糊

# ===== 目标体积（自动逼近）=====
target_kb = None         # 目标体积 KB：设定后自动降质量、必要时降尺寸逼近该值
                         # None = 不启用（用固定 quality）；例：200 = 压到约 200KB 内

# ===== 方向 =====
auto_orient = True       # 按 EXIF 自动转正（手机照片常带旋转标记，否则输出会转向）

# ===== 水印（默认关闭）=====
watermark = False        # 总开关；启用后需至少设 wm_text 或 wm_image
wm_text = None           # 文字水印内容，如 "© 2026 我的相册"
wm_image = None          # 图片/Logo 水印（PNG 路径）
wm_position = "se"       # nw/n/ne/w/c/e/sw/s/se 九宫格，或 "tile" 平铺
wm_opacity = 0.5         # 透明度 0-1
wm_margin = 0.03         # 距边距离（占最短边比例）
wm_font = None           # 文字字体 TTF 路径；None=自动找系统中文字体（缺则退默认字体）
wm_font_size = 0.05      # 字号（占最短边比例）
wm_color = "#FFFFFF"     # 文字颜色
wm_stroke = None         # 描边宽 px；None=自动细描边（提升可读性）
wm_scale = 0.15          # Logo 宽度占图宽比例
wm_tile_density = 2.0    # 平铺间距倍数：值越小水印越密（1.5=密，2=默认，3=稀疏）
wm_rotate = 0            # 水印旋转角度（-90~90，0=不转；平铺时常用 30° 防盗图斜铺）

# ===== 元数据 / 安全 =====
strip_metadata = True    # 剥离 EXIF/GPS/设备型号等（传输更安全、还能再小一点）；改 False 保留

# ===== 结果保护 / 增量 =====
skip_if_larger = True    # 压后若比原图还大，则放弃写出、保留原图（不产出“越压越大”的废文件）
skip_existing = False    # 输出已存在则跳过（增量批处理用）。注意：改了参数想重压，请设 False 或删旧输出
progress = True          # 批量时显示进度条

# ===== JPG 细节 =====
jpg_optimize = True      # 底层优化，不损画质再减 5~10%
jpg_progressive = False  # 非渐进式，体积更小、兼容更好
jpg_subsampling = "4:2:0"  # 色度子采样，画质几乎无损、体积更小
mozjpeg = True           # JPEG 用 mozjpeg 无损再优化（像素不变，再省几个百分点）
                         # 需 mozjpeg-lossless-optimization；缺库自动跳过、不报错

# ===== WEBP 细节 =====
webp_method = 6          # 压缩级别 0-6，越高压得越小（也越慢）

# ===== 文本 & 批量 =====
make_text = False        # 额外生成压缩结果的 Base64 文本(.txt)；默认关闭，CLI 用 --text 开启
out_dir = None           # 输出目录；None = 各图片所在目录

# ===== 批量重命名 =====
output_name = None       # 命名模板；None = 沿用 {原名}_compressed
                         # 占位符：{name}原名 {seq}序号 {date}日期 {time}时间 {parent}父目录名
                         # 例："{name}_{seq}" / "{date}_{seq}" / "photo_{seq}"
rename_seq_start = 1      # 序号起始
rename_seq_pad = 3       # 序号补零位数：3 → 001/002…；0 = 不补零

recursive = False        # 文件夹是否递归查找子目录
workers = 0              # 并行进程数：0/None=自动(按CPU核数)，1=串行不并行，N=指定进程数
dry_run = False          # True = 预演：只算“预计省多少/几张跳过”，不写任何文件（先看效果再正式跑）

# 支持的输入图片格式
supported_exts = [".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff", ".tif", ".gif",
                  ".heic", ".heif"]
