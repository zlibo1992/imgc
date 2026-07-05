# 图片极致压缩工具

把图片压到尽可能小,用于**保存 / 拷贝 / 传输**。三种用法:命令行、图形界面、Python 库。

- **绝不覆盖原图**:输出一律另存为 `{原名}_compressed.{ext}`(或按重命名模板)。
- 单文件门面 `image_compress.py` + `imgc/` 包,批量自动多进程并行。
- 缺可选依赖自动降级,不报错(AVIF/JXL/HEIC/numpy/skimage/mozjpeg/tkinterdnd2)。

---

## 安装

```bash
# 方式一:只装依赖,用 python image_compress.py / python gui.py 运行
pip install -r requirements.txt

# 方式二:可编辑安装(开发/测试友好,得到 imgc-cli / imgc-gui 命令)
pip install -e .
pip install -e ".[avif,jxl,perceptual,gui]"   # 按需补可选依赖;或 ".[all]" 一键装齐
```

装完后:命令行 `imgc-cli 图.jpg …`(等价 `python image_compress.py …`)、图形界面 `imgc-gui`(等价 `python gui.py`)、库 `from imgc import compress`。下文示例统一用 `python image_compress.py …` 写法。

| 依赖 | 作用 | 缺了会怎样 |
|------|------|-----------|
| **Pillow** | 图像处理核心 | 必需 |
| pillow-avif-plugin | AVIF 编解码(同画质最小) | `--format AVIF` 不可用,其余照常 |
| pillow-jxl-plugin | JXL 编解码(无损最小) | `--format JXL` 不可用,其余照常 |
| numpy | 感知目标 `--perceptual` | 自动退回固定质量,不报错 |
| scikit-image | 更准的加窗 SSIM | 用 numpy 近似,效果稍逊仍可用 |
| mozjpeg-lossless-optimization | JPEG 无损再优化(默认开) | 自动跳过该步,JPEG 照常输出 |
| pillow-heif | 读 HEIC/HEIF(iPhone 照片) | 跳过 `.heic/.heif` 输入 |
| tkinterdnd2 | GUI 拖拽文件 | GUI 改用"添加文件/文件夹"按钮 |

---

## 快速上手

```bash
python image_compress.py 图.jpg                 # 单张
python image_compress.py ./相册 -r               # 文件夹递归
python image_compress.py 图.png --format AUTO    # 自动选格式(图形→无损WEBP,照片→AVIF)
python image_compress.py 图.jpg --perceptual     # 感知目标:搜"看不出差别"的最低质量
python image_compress.py 图.jpg --target-kb 200  # 压到约 200KB 以内
python image_compress.py ./相册 -r --dry-run     # 预演:只算不写盘
python image_compress.py ./相册 -r --resize-mode fit --resize-w 1920 --resize-h 1080  # 批量改尺寸
python image_compress.py ./相册 -r --name "{name}_{seq}" --seq-pad 3                 # 批量重命名
python image_compress.py 图.jpg --watermark --wm-text "© 2026" --wm-pos se  # 水印
python image_compress.py 图.jpg --preset photo   # 配置预设(photo/web/screenshot)
python gui.py                                    # 图形界面
```

更多(改尺寸 / 重命名 / 报告导出 / 库 API)见下文对应章节。

---

## 功能一览

| 功能 | 说明 | 开关 |
|------|------|------|
| 多格式编码 | JPEG / WEBP / AVIF / JXL / PNG | `--format` |
| **AUTO 自动选格式** | 按内容判照片/图形,自动挑最优格式 | `--format AUTO` |
| **感知目标** | SSIM 二分搜"肉眼无差别"的最低质量 | `--perceptual` `--min-ssim` |
| 目标体积 | 自动降质量、必要时降尺寸逼近指定 KB | `--target-kb` |
| 无损编码 | 零像素损失(仅 WEBP/JXL/PNG) | `--lossless` |
| **JPEG 无损再优化** | mozjpeg 重建最优 Huffman,像素不变再省几个% | 默认开,`--no-mozjpeg` 关 |
| **预演 dry-run** | 只算"预计省多少/几张跳过",不写任何文件 | `--dry-run` |
| 等比缩放 / 批量改尺寸 | 最长边 / 百分比 / 精确宽高 / 适配框内 | `--max-side` `--resize-mode` 等 |
| **批量重命名** | 模板占位符 `{name}{seq}{date}{time}{parent}` | `--name` |
| **加水印** | 文字水印(Logo 暂不支持),九宫格/平铺、透明度、描边 | `--watermark` 等 |
| **图形界面** | Tkinter GUI,水印实时预览、配置导入/导出 | `python gui.py` |
| **配置预设** | 内置 photo/web/screenshot + 用户自定义 | `--preset` |
| EXIF 转正 / HEIC 输入 | 手机照片转正烘进像素;读 iPhone `.heic/.heif` | 自动 |
| **GIF 动图保帧** | 多帧动图保帧为 animated WebP(显式 JPEG/AVIF/JXL/PNG 取首帧告警) | 自动检测 |
| 元数据剥离 | 去 EXIF/GPS/设备型号 | `--strip-metadata` |
| 压后更大放弃 / 跳过已处理 | 不产"越压越大";增量批处理 | `--skip-larger` `--skip-existing` |
| 压缩报告 / 导出 | 总量/均省/最佳最差;JSON/CSV/Markdown | `--report out.json` |
| 并行处理 | 多张图自动多进程 | `--workers` |

---

## 格式怎么选

| 场景 | 建议 | 理由 |
|------|------|------|
| 拿不准 / 混合图库 | `--format AUTO` | 自动判照片走 AVIF、图形走无损 WEBP |
| 照片、要最小 | AVIF | 同画质体积最小 |
| 照片、要最广兼容 | JPEG | 到处都能读 |
| 截图 / logo / 线稿 | 无损 WEBP | 保边缘锐利、体积也小 |

> ⚠️ AUTO 是启发式(按缩略图颜色数分照片/图形)。渐变多的截图可能被当照片走有损、文字略糊。拿不准就显式指定格式。

---

## 核心功能要点

- **感知目标 `--perceptual`**:二分搜索满足 SSIM 阈值的最低质量,在"看不出差别"前提下压到最小。阈值 `--min-ssim`(默认 0.98):

  | 阈值 | 档位 | 体积 |
  |------|------|------|
  | 0.99 | 视觉无损 | 较大 |
  | 0.98 | 高质(默认) | — |
  | 0.95 | 均衡 | 较小 |
  | 0.92 | 激进 | 最小 |

  搜索用快档估质量、命中后慢档定稿一次。需 numpy(最好 scikit-image),缺库退回固定质量并告警。`--lossless` / `--target-kb` 生效时忽略。

- **压缩报告**:批量结束自动打印:

  ```
  ════════════════════════════════════════════
    压缩报告
  ────────────────────────────────────────────
    处理 3 张：写出 3
    总体积：2.01 MB → 669.7 KB（总省 67.4%，省下 1.35 MB）
    平均单张省：69.1%
    最佳：graphic.png 省 96.4%
    最差：photo.jpg 省 33.5%
    按格式：AVIF×2（均省 55%），WEBP×1（均省 96%）
    耗时：3.8s
  ════════════════════════════════════════════
  ```

  加 `--report out.json`(或 `.csv` / `.md`)导出每张图结果(路径/状态/体积/比例/格式/质量/SSIM/尺寸)。CSV 用 utf-8-sig,Excel 友好;Markdown 适合贴文档。

- **JPEG 无损再优化**:输出 JPEG 时默认用 mozjpeg 重建最优 Huffman 表,像素零改动再省几个 %(已 optimize 约 5%,未优化可达 12%)。与所有模式自动叠加,缺库跳过,`--no-mozjpeg` 关。仅作用 JPEG。

- **预演 dry-run `--dry-run`**:跑完整流程但不写任何文件,只打印预计总省/每张比例/哪些会被跳过。会真实编码以给准确体积,故耗时与正式跑相当。

- **批量改尺寸**:`--resize-mode` 选 `max_side`/`percent`/`exact`/`fit`,配 `--resize-w/-h` 或 `--resize-percent`。默认只缩不放,`--allow-upscale` 放大。改尺寸在水印之前,水印大小相对最终尺寸稳定。

- **批量重命名**:`--name` 传模板(不含扩展名),占位符 `{name}`/`{seq}`/`{date}`/`{time}`/`{parent}`,`--seq-start`/`--seq-pad` 控序号。序号主进程分配(并行稳定),同目录重名自动 `-1/-2`。

- **加水印**:`--wm-text` 文字(Logo `--wm-image` 暂不支持,传入告警忽略)。`--wm-pos` 九宫格 `nw…se` 或 `tile` 平铺,配 `--wm-opacity`/`--wm-color`/`--wm-font-size`/`--wm-stroke`/`--wm-font`/`--wm-margin`。默认自动查找系统中文字体,找不到退回默认字体并告警。

---

## 图形界面

```bash
python gui.py          # 或装后 imgc-gui
```

选文件/文件夹 → 分组勾参数(基本/尺寸/重命名/水印/其他)→ [预演] 或 [开始压缩] → 实时进度 + 报告。**双预览对比**:点选文件后中部显原图、右侧显压缩+水印后真实效果(跑完整流水线含编码→解码)。压缩跑在后台线程,界面不冻,可中途停止。装了 `tkinterdnd2` 可拖拽文件进窗口。"其他"标签页支持配置导入/导出(与 CLI 共享参数,双向无损往返)、保存自定义预设、报告导出路径。

---

## 配置

所有默认值在根目录 `config.py`,直接改值即生效;命令行参数 / 函数传参临时覆盖。也可复制 `my_config.py` 用 `-c my_config.py` 指定。优先级:`默认值 < config.py < 预设 < 命令行参数`。

内置预设 `--preset`:`photo`(AVIF q60)/ `web`(AUTO+1920)/ `screenshot`(无损 WEBP),可被任意显式参数覆盖。GUI 里"保存为预设…"可存自定义预设(持久化到 `%APPDATA%\imgc_presets.json`,CLI `--preset 名字` 加载,`--preset-file` 指定别的文件)。

---

## 库用法

```python
from image_compress import compress, compress_image, load_config

r = compress_image("图.png", target_kb=200, max_side=1920, output_format="WEBP")
print(r["orig_kb"], r["final_kb"], r["ratio"], r["format"])

results = compress(["a.jpg", "./相册"], recursive=True, perceptual=True)
```

结果 dict 字段:`input, out_path, txt_path, orig_kb, final_kb, ratio, final_size, format, quality, ssim, skipped`(`skipped`:`None`=正常写出 / `"exists"`=输出已存在 / `"larger"`=压后更大保留原图)。

---

## 打包为 exe

```bash
python build_exe.py                       # CLI + GUI,onedir(默认,启动快)
python build_exe.py --target cli          # 只打命令行版
python build_exe.py --target gui          # 只打图形界面版
python build_exe.py --mode onefile        # 单文件(分发方便,启动稍慢)
```

产物在 `dist/`。脚本自动检测已装可选依赖并随包收集,自动排除 PyQt5/PyQt6/PySide2/PySide6/matplotlib(避免 Anaconda 多 Qt 冲突)。`config.py` 内嵌进 exe,运行时用参数/界面覆盖。

---

## 安全提示

- **`config.py` 用 AST 安全解析**(仅字面量赋值,不执行任意代码),加载第三方配置无 RCE 风险。
- 工具**从不覆盖原图**,始终另存 `_compressed`。

---

## 测试与开发

`pytest` 跑全部测试(可选编解码插件按已装情况自动 skip)。项目结构、测试细节、打包说明见 [`CONTRIBUTING.md`](CONTRIBUTING.md)。

---

## 贡献

当前独立开发阶段,**暂不合并外部 PR,只收 Issue**。流程与原因见 [`CONTRIBUTING.md`](CONTRIBUTING.md)。

## 授权

本项目以 **AGPL-3.0** 开源,见 `LICENSE`。任何人可自由使用、修改、再分发,但修改后再分发(含网络服务)必须以同样协议开源。
