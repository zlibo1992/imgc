# 图片极致压缩工具

把图片压到尽可能小,用于**保存 / 拷贝 / 传输**。

- **绝不覆盖原图**:输出一律另存为 `{原名}_compressed.{ext}`(或按重命名模板)。
- **三种用法**:命令行(`python image_compress.py …` 或装后 `imgc-cli …`)、图形界面(`python gui.py` 或 `imgc-gui`)、或作为库 `from image_compress import compress`。
- 单文件门面 + `imgc/` 包结构,批量自动多进程并行。

---

## 安装

两种方式任选其一:

```bash
# 方式一:只装依赖(不打包,用 python image_compress.py / python gui.py 运行)
pip install -r requirements.txt

# 方式二:可编辑安装本包(开发/测试友好,装完得到 imgc-cli / imgc-gui 命令)
pip install -e .
# 按需补可选依赖:pip install -e ".[avif,jxl,perceptual,gui]"   或 ".[all]" 一键装齐
```

装完后:
- 命令行:`imgc-cli 图.jpg …`(等价 `python image_compress.py 图.jpg …`)
- 图形界面:`imgc-gui`(等价 `python gui.py`)
- 库:`from imgc import compress` 或 `from image_compress import compress`

> 下文示例统一用 `python image_compress.py …` 写法;方式二安装后均可换成 `imgc-cli`。

| 依赖 | 作用 | 缺了会怎样 |
|------|------|-----------|
| **Pillow** | 图像处理核心 | 必需 |
| pillow-avif-plugin | AVIF 编解码(同画质最小) | 对应 `--format AVIF` 不可用,其余照常 |
| pillow-jxl-plugin | JXL 编解码(无损最小) | 对应 `--format JXL` 不可用,其余照常 |
| numpy | 感知目标 `--perceptual` | 无则该模式**自动退回固定质量**,不报错 |
| scikit-image | 更准的加窗 SSIM | 无则用 numpy 近似,效果稍逊仍可用 |
| mozjpeg-lossless-optimization | JPEG 无损再优化(默认开) | 无则**自动跳过**该步,JPEG 照常输出,不报错 |
| pillow-heif | 读 HEIC/HEIF(iPhone 照片) | 无则跳过 `.heic/.heif` 输入,其余照常 |
| tkinterdnd2 | GUI 拖拽文件 | 无则 GUI 改用“添加文件/文件夹”按钮 |

进度条、压缩报告、dry-run 预演、AUTO 选格式、改尺寸、重命名、水印均为内置实现(水印用 Pillow 自带)。

---

## 快速上手

```bash
# 按默认 config.py 压缩单张 / 整个文件夹
python image_compress.py 图.jpg
python image_compress.py ./相册 -r

# 自动选最优格式(图形→无损WEBP,照片→AVIF)
python image_compress.py 图.png --format AUTO

# 感知目标:自动搜“看不出差别”的最低质量,压得最狠又稳
python image_compress.py 图.jpg --perceptual

# 压到约 200KB 以内
python image_compress.py 图.jpg --target-kb 200

# 预演:先看“预计省多少/几张跳过”,不写盘
python image_compress.py ./相册 -r --dry-run

# 批量改尺寸(百分比 / 精确宽高 / 适配框内)
python image_compress.py ./相册 -r --resize-mode percent --resize-percent 50
python image_compress.py ./相册 -r --resize-mode fit --resize-w 1920 --resize-h 1080

# 批量重命名(模板占位符)
python image_compress.py ./相册 -r --name "{name}_{seq}" --seq-pad 3

# 加水印(文字 / Logo)
python image_compress.py 图.jpg --watermark --wm-text "© 2026 我的相册" --wm-pos se
python image_compress.py 图.jpg --watermark --wm-image logo.png --wm-pos ne --wm-opacity 0.6

# 配置预设:photo(AVIF最小) / web(AUTO+限1920) / screenshot(无损WEBP)
python image_compress.py 图.jpg --preset photo
python image_compress.py ./相册 -r --preset web

# 导出批量结果报告(JSON/CSV/Markdown,按扩展名)
python image_compress.py ./相册 -r --report report.json

# 图形界面(选文件→勾参数→跑,带水印实时预览)
python gui.py
```

---

## 功能一览

| 功能 | 说明 | 开关 |
|------|------|------|
| 多格式编码 | JPEG / WEBP / AVIF / JXL / PNG | `--format` |
| **AUTO 自动选格式** | 按内容判照片/图形,自动挑最优格式 | `--format AUTO` |
| **感知目标 (A)** | 用 SSIM 搜“肉眼无差别”的最低质量 | `--perceptual` `--min-ssim` |
| 目标体积 | 自动降质量、必要时降尺寸逼近指定 KB | `--target-kb` |
| 无损编码 | 零像素损失(仅 WEBP/JXL/PNG) | `--lossless` |
| **JPEG 无损再优化 (B)** | mozjpeg 重建最优 Huffman,像素不变再省几个% | 默认开,`--no-mozjpeg` 关 |
| **预演 dry-run (H)** | 只算“预计省多少/几张跳过”,不写任何文件 | `--dry-run` |
| 等比缩放 | 限制最长边,对体积影响最大 | `--max-side` |
| **批量改尺寸** | 百分比 / 精确宽高 / 适配框内 / 可放大 | `--resize-mode` 等 |
| **批量重命名** | 模板占位符 `{name}{seq}{date}{time}{parent}` | `--name` |
| **加水印** | 文字 + Logo,九宫格/平铺、透明度、描边 | `--watermark` 等 |
| **图形界面** | Tkinter GUI,水印实时预览、无损开关、感知阈值滑块、配置导入/导出 | `python gui.py` / `imgc-gui` |
| **配置预设** | 内置 photo/web/screenshot + 用户自定义预设（GUI 保存、CLI 加载） | `--preset` |
| EXIF 转正 | 手机照片按方向标记转正并烘进像素 | `auto_orient`(默认开) |
| HEIC 输入 | 读 iPhone 的 `.heic/.heif`(需 pillow-heif) | 自动识别 |
| **GIF 动图保帧** | 多帧动图保帧为 animated WebP（动效保留）；显式 JPEG/AVIF/JXL/PNG 不支持多帧 → 取首帧并告警 | 自动检测 |
| 元数据剥离 | 去 EXIF/GPS/设备型号,更安全更小 | `--strip-metadata` / `--keep-metadata` |
| 压后更大就放弃 | 保留原图,不产“越压越大”的废文件 | `--skip-larger` / `--keep-larger` |
| 跳过已处理 | 输出已存在则跳过,增量批处理 | `--skip-existing` / `--overwrite` |
| 进度条 | 批量时原地刷新 | `--no-progress` 关闭 |
| **压缩报告 (E)** | 批量后打印总量/均省/最佳最差/按格式/耗时 | 内置 |
| **报告导出** | 批量结果导出 JSON/CSV/Markdown（每张图体积/比例/格式/质量/SSIM/状态） | `--report out.json` |
| 并行处理 | 多张图自动多进程 | `--workers` |
| Base64 文本 | 额外导出压缩结果的 `.txt`（默认关闭） | `--text` 开启 |

---

## 格式怎么选

| 场景 | 建议 | 理由 |
|------|------|------|
| 拿不准 / 混合图库 | `--format AUTO` | 自动判照片走 AVIF、图形走无损 WEBP |
| 照片、要最小 | AVIF | 同画质体积最小 |
| 照片、要最广兼容 | JPEG | 到处都能读 |
| 截图 / logo / 线稿 | 无损 WEBP | 保边缘锐利、体积也小 |

> ⚠️ **AUTO 是启发式**(按缩略图颜色数分照片/图形)。渐变多的截图可能被当照片走有损、文字略糊。拿不准就显式指定格式。

---

## 感知目标模式 (A)

`--perceptual` 不再用固定质量,而是**二分搜索满足 SSIM 阈值的最低质量**——在“看不出差别”的前提下压到最小。明细行会显示实际选中的质量与 SSIM:

```
[1/1] ✅ 图.jpg  →  图_compressed.webp
        464.6 KB → 294.7 KB（省 36.6%, WEBP, 1200×900, q90, SSIM 0.960）
```

阈值(`--min-ssim`,默认 0.98):

| 阈值 | 档位 | 体积 |
|------|------|------|
| 0.99 | 视觉无损 | 较大 |
| 0.98 | 高质(默认) | — |
| 0.95 | 均衡 | 较小 |
| 0.92 | 激进 | 最小 |

**缺库处理**:需要 numpy(最好再装 scikit-image)。若都没装,自动退回固定 `quality` 并告警一次,**不会报错**。
优先级:`--lossless` / `--target-kb` 生效时忽略感知模式。每张图需多次试编码,但搜索阶段用**快档**估质量(AVIF speed=10 / JXL effort=2 / WEBP method=1),命中后仅用慢档定稿一次,显著快于全程慢档搜索;`--target-kb` 体积逼近同理。

---

## 压缩报告 (E)

批量结束自动打印:

```
══════════════════════════════════════════
  压缩报告
──────────────────────────────────────────
  处理 3 张：写出 3
  总体积：2.01 MB → 669.7 KB（总省 67.4%，省下 1.35 MB）
  平均单张省：69.1%
  最佳：graphic.png 省 96.4%
  最差：photo.jpg 省 33.5%
  按格式：AVIF×2（均省 55%），WEBP×1（均省 96%）
  耗时：3.8s
══════════════════════════════════════════
```

单文件走逐条明细 + 一行耗时。

**导出报告**:加 `--report out.json`(或 `.csv` / `.md`)把每张图结果导出为结构化文件——含输入/输出路径、状态(ok/exists/larger/error)、体积、比例、格式、质量、SSIM、尺寸、是否动图。便于脚本后处理或对比不同参数效果。JSON/CSV 适合程序解析(CSV 用 utf-8-sig,Excel 友好),Markdown 适合直接贴文档/汇报。

---

## JPEG 无损再优化 (B)

输出 JPEG 时,默认用 **mozjpeg** 对编码结果重建最优 Huffman 表:**像素零改动**,体积再省几个百分点(已 `optimize` 的约 5%,未优化的可达 12%)。因为是无损后处理,它与 `--quality` / `--target-kb` / `--perceptual` 所有模式自动叠加——目标体积会更容易达标,感知模式的 SSIM 完全不受影响。

- 需 `mozjpeg-lossless-optimization`;**缺库自动跳过**,JPEG 照常输出,不报错。
- 关闭:`--no-mozjpeg`(或 config 里 `mozjpeg = False`)。
- 仅作用于 JPEG;WEBP/AVIF/JXL/PNG 不受影响。

---

## 预演 dry-run (H)

`--dry-run` 跑完整压缩流程但**不写任何文件**(不产出图片、不产出 `.txt`),只打印预演报告:预计总省、每张比例、哪些会因“压后更大/已存在”被跳过。适合大批量正式跑之前先看效果、核对参数。

```
🔍 预演模式（dry-run）：只计算不写盘，不会产生任何文件
══════════════════════════════════════════
  预演报告（dry-run，未写任何文件）
──────────────────────────────────────────
  处理 2 张：将写出 1，跳过 1
  预计总体积：465.9 KB → 66.6 KB（总省 85.7%，省下 399.2 KB）
  ...
```

> 预演会真实编码以给出准确体积,故耗时与正式跑相当,只是省去写盘。

---

## 批量改尺寸

`--resize-mode` 选模式,配合宽高/百分比:

| 模式 | 参数 | 效果 |
|------|------|------|
| `max_side` | `--max-side 1920` | 限最长边(等比) |
| `percent` | `--resize-percent 50` | 按百分比(50=缩半,200=放大) |
| `exact` | `--resize-w 800 --resize-h 600` | 精确宽高(只给一边则另一边按比例) |
| `fit` | `--resize-w 1920 --resize-h 1080` | 等比缩放"装进"宽高框内 |

默认**只缩不放**;要放大加 `--allow-upscale`。改尺寸在水印之前,水印大小相对最终尺寸稳定。

---

## 批量重命名

`--name` 传命名模板(不含扩展名,扩展名由输出格式决定):

| 占位符 | 含义 | 占位符 | 含义 |
|--------|------|--------|------|
| `{name}` | 原文件名 | `{date}` | 日期 YYYYMMDD |
| `{seq}` | 序号(全批统一) | `{time}` | 时间 HHMMSS |
| `{parent}` | 父目录名 | | |

```bash
python image_compress.py ./相册 -r --name "{name}_{seq}" --seq-start 1 --seq-pad 3
# → cat_001.jpg, dog_002.jpg …
```

序号在主进程按输入顺序分配(并行下稳定);同目录重名自动追加 `-1/-2`。留空则沿用 `{原名}_compressed`。

---

## 加水印

文字、Logo 皆可,可同时叠加:

```bash
# 文字水印(右下,含中文)
python image_compress.py 图.jpg --watermark --wm-text "© 我的相册" --wm-pos se --wm-opacity 0.6
# Logo 图片水印
python image_compress.py 图.jpg --watermark --wm-image logo.png --wm-pos ne --wm-scale 0.15
```

| 参数 | 说明 |
|------|------|
| `--wm-text` / `--wm-image` | 文字内容 / Logo(PNG)路径,可同时给 |
| `--wm-pos` | `nw n ne w c e sw s se` 九宫格,或 `tile` 平铺 |
| `--wm-opacity` | 透明度 0-1(默认 0.5) |
| `--wm-color` `--wm-font-size` `--wm-stroke` | 文字颜色 / 字号比例 / 描边 px |
| `--wm-font` | 文字字体 TTF 路径 |
| `--wm-scale` | Logo 宽占图宽比例(默认 0.15) |

**字体处理**:默认自动查找系统中文字体(Windows msyh.ttc 等)。找不到且文字含中文时,退回默认字体并告警一次,**不会报错**。

---

## 图形界面(GUI)

```bash
python gui.py          # 或装后 imgc-gui
```

选文件/文件夹 → 分组勾选参数(基本/尺寸/重命名/水印/其他)→ [预演] 或 [开始压缩] → 实时进度 + 报告。

**双预览对比**:左侧文件列表点选任一图片,中部显示**原图**,右侧显示**压缩+水印后的实际效果**(跑完整流水线含编码→解码,真实反映 JPEG 画质损失和水印位置)。改参数后自动防抖刷新,也可手动点"刷新预览"。水印颜色用**调色盘按钮**点选(系统原生取色器)。

各标签页要点:

| 标签 | 控件 |
|------|------|
| 基本 | 输出格式 / 质量 / **感知目标** / **无损编码**(仅 WEBP/JXL/PNG) / 目标体积 / **感知阈值滑块**(0.90–0.999,拖动实时显示 SSIM) / **配置预设**(内置 photo/web/screenshot + 用户自定义,可保存/删除) |
| 尺寸 | 模式(不改/最长边/百分比/精确宽高/适配框内)、宽高、百分比、允许放大 |
| 重命名 | 命名模板、序号补零位数 |
| 水印 | 文字 + Logo、九宫格/平铺位置、透明度、颜色、字号/Logo 比例、平铺密度、旋转 |
| 其他 | 剥离元数据 / 压后更大保留原图 / 跳过已存在 / Base64 文本 / **导入·导出 config.py** / **报告导出路径** |

**配置导入/导出**(其他标签页):一键把当前界面设置导出为 `config.py`(AST 字面量格式,可被 CLI `-c` 加载,或复制回根目录作默认配置);反之可从任意 `config.py` 导入设置到界面。GUI 与 CLI 共享同一套参数,双向无损往返。

压缩跑在后台线程,界面不冻,可中途"停止"。装了 `tkinterdnd2` 可直接拖拽文件进窗口(否则用按钮添加)。

---

## 自定义配置

所有默认值在根目录 `config.py`,直接改值即可;命令行参数 / 函数传参会临时覆盖配置文件。也可复制一份自己的 `my_config.py`,用 `-c my_config.py` 指定。

> 不想手写配置?在 GUI 里勾好参数,用"其他"标签页的**导出配置**生成一份 `config.py`,再放回根目录或交给 CLI `-c` 加载;反过来也能**导入**现有 `config.py` 到界面。

常调项:`output_format`、`quality`、`lossless`、`perceptual` / `perceptual_min_ssim`、`resize_mode` 系列、`target_kb`、`output_name`、`watermark` / `wm_*`、`strip_metadata`、`skip_if_larger`、`skip_existing`、`mozjpeg`、`workers`。

---

## 配置预设

`--preset` 一键切换常用场景的参数集,免去逐项设参:

| 预设 | 适用 | 关键参数 |
|------|------|----------|
| `photo` | 照片（同画质最小体积） | AVIF q60、剥离元数据 |
| `web` | Web 发布 | AUTO + 最长边 1920、剥离元数据 |
| `screenshot` | 截图/图形/logo | 无损 WEBP、保边缘锐利 |

```bash
python image_compress.py 图.jpg --preset photo
python image_compress.py ./相册 -r --preset web
# 预设可被任意显式参数覆盖:用 photo 预设但质量改 80
python image_compress.py 图.jpg --preset photo --quality 80
```

优先级:`默认值 < config.py < 预设 < 命令行参数`。预设是"切换到这套参数"的明确意图,会覆盖 config.py 的对应项;显式命令行参数又高于预设。`photo` 需装 `pillow-avif-plugin`,`screenshot` 用 Pillow 内置 WEBP 无需额外依赖。

### 自定义预设

内置三个不够用?在 GUI 里勾好参数,点"基本"标签页的 **保存为预设…** 按钮,把当前界面存为命名预设;下次直接从下拉框选用,或 CLI `--preset 名字` 加载。自定义预设持久化到用户配置目录(`%APPDATA%\imgc_presets.json`),不随项目走、升级不丢,多项目共享。

```bash
# 用 GUI 里保存的自定义预设（默认读 %APPDATA%\imgc_presets.json）
python image_compress.py 图.jpg --preset myphoto

# 指定别的预设文件（便携/分发用）
python image_compress.py 图.jpg --preset myphoto --preset-file ./my_presets.json
```

GUI 的"删除预设"按钮可删自定义预设(内置三个不可删)。预设名含路径分隔符等非法字符会自动清成下划线。

---

## 库用法(Python API)

```python
from image_compress import compress, compress_image, load_config

# 单张
r = compress_image("图.png", target_kb=200, max_side=1920, output_format="WEBP")
print(r["orig_kb"], r["final_kb"], r["ratio"], r["format"])

# 批量(自动并行),返回结果 dict 列表
results = compress(["a.jpg", "./相册"], recursive=True, perceptual=True)

# 用自定义配置文件
compress(["./相册"], config_path="my_config.py")
```

结果 dict 字段:`input, out_path, txt_path, orig_kb, final_kb, ratio, final_size, format, quality, ssim, skipped`
(`skipped`: `None`=正常写出 / `"exists"`=输出已存在 / `"larger"`=压后更大保留原图)

---

## 代码结构

```
image_compress.py   入口兼门面(CLI + import 都从这里进)
gui.py              图形界面(Tkinter,水印预览,可选拖拽,配置导入/导出)
config.py           默认配置(直接改值即生效;AST 安全解析)
pyproject.toml      打包/安装元数据(pip install -e .,入口点 imgc-cli / imgc-gui)
requirements.txt    不打包的纯依赖清单(方式一安装用)
build_exe.py        PyInstaller 打包脚本(CLI / GUI / onefile / onedir)
imgc/
├─ __init__.py      注册 AVIF/JXL/HEIC 插件、修 Windows 编码、导出 API
├─ constants.py     常量 + 默认配置(DEFAULT_CONFIG)
├─ config.py        load_config(默认值 < config.py < 预设 < 传参;AST 安全解析)
├─ encode.py        图像准备 / 改尺寸 / AUTO 选格式 / 元数据 / 编码(快慢档)
├─ perceptual.py    SSIM 后端探测 + 感知质量搜索(快档搜索 + 慢档定稿)
├─ jpeg_opt.py      mozjpeg 后端探测 + JPEG 无损再优化
├─ watermark.py     文字 / Logo 水印 + 字体查找降级
├─ core.py          compress_image / 命名模板 / 文件收集去重 / 并行 worker
├─ batch.py         compress + 进度条 + 压缩报告 + 进度回调
└─ cli.py           命令行 main()
```

---

## 安全提示

- **`config.py` 用 AST 安全解析**(仅字面量赋值,不执行任意代码),加载第三方配置无 RCE 风险。
- 工具**从不覆盖原图**,始终另存 `_compressed`,原图安全无虞。

---

## 测试

> 测试临时文件统一落到项目内 `tmp/`(pyproject.toml 配 `--basetemp`),不污染系统临时目录。

```bash
# 单元测试(不依赖可选编解码插件,任何环境都能跑)
pytest tests/test_imgc.py          # 编码 / AUTO 选格式 / 命名模板 / 文件收集去重
pytest tests/test_watermark.py     # 水印定位 / 平铺 / 颜色 / 旋转 / 字体降级
pytest tests/test_meta.py          # EXIF/ICC 元数据剥离与保留、方向重置

# GUI 测试(需 Tk;无显示环境自动 skip)
pytest tests/test_gui_config.py    # 配置导入/导出往返、AST 安全解析

# 端到端集成测试(真实 AVIF/JXL/HEIC 编解码,按已装插件自动跳过)
pytest tests/integration/

# 全部(装了 pyproject 的 [dev] extra 即有 pytest)
pytest

# 代码风格检查(装 ruff:pip install ruff)——配置在 pyproject.toml [tool.ruff.lint]
ruff check .
```

集成测试用真实编解码器跑完整流水线(打开→转正→缩放→水印→编码→写盘→重新解码),验证产出文件格式对、可解码、尺寸对、体积达标、无损像素往返。AVIF/JXL/HEIC 没装则自动 `skip`,不报错。GUI 配置测试验证导出文件能被 `_safe_parse_config` 安全解析、含 `__import__` 的恶意配置被拒(不执行)。代码风格用 ruff 检查(默认 E4/E7/E9 + F 规则集,忽略 E702 测试里的紧凑分号风格),配置见 `pyproject.toml`。

---

## 打包为 exe

```bash
python build_exe.py                       # CLI + GUI,onedir(默认,启动快)
python build_exe.py --target cli          # 只打命令行版 imgc
python build_exe.py --target gui          # 只打图形界面版 imgc-gui
python build_exe.py --mode onefile        # 单文件(分发方便,启动稍慢)
```

产物在 `dist/` 下。脚本自动检测已装的可选依赖(AVIF/JXL/HEIC/numpy/skimage/mozjpeg/tkinterdnd2)并随包收集,没装的不打包(运行时按“缺库降级”处理)。`config.py` 内嵌进 exe,打包时的配置即默认值,运行时用参数/界面覆盖。

> Anaconda 等环境常自带 PyQt5/PyQt6,会触发 PyInstaller “multiple Qt bindings” 冲突;imgc 不依赖 Qt,脚本已自动排除 PyQt5/PyQt6/PySide2/PySide6/matplotlib。
