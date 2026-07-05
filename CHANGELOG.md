# 更新日志 (CHANGELOG)

本项目遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/) 格式，版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## [0.2.0] - 2026-07-05

首发版本：同步完成发布前代码审核与文档对齐。

### 新增

- **水印 Logo 扩展点**：`register_logo_drawer` 抽离 Logo 渲染为扩展点（暂不支持，传入会告警忽略）。
- **文件名去重健壮性**：默认输出名 `{原名}_compressed` 也走去重，同名异扩展名输入不再互相覆盖。
- `--wm-margin` 水印边距参数（README 补齐）。
- 仓库门面：CONTRIBUTING、LICENSE、`.github` 模板。

### 修复

- **水印旋转裁角**：`_rotated` 改 `expand=True`，旋转水印不再被裁切四角；非平铺旋转定位随之修正（文字不再偏出画布）。
- **TkinterDnD 启动崩溃**：拖拽初始化失败时回退普通窗口，不再整窗崩。
- **PA 模式透明度**：`P` / `PA` 模式统一转 RGBA，PA 透明通道不再丢失。
- **GBK 预设崩溃**：`load_user_presets` 捕获 `UnicodeDecodeError`，非 UTF-8 预设文件不再崩。
- **导出配置多余字段**：`_export_config` 的 skip 集对齐 `_preset_params`，不再误带 `dry_run`。
- **资源泄漏**：`resolve_auto_format` 探测图与 `perceptual` 转换图改为 `close()`；`core.py` 的 AUTO 探测副本（exif 转正图）同样 `close()`；`_encode_to_target` 复用已编码数据，不再重复编码。
- **配置体积按字节计**：`config.py` 大小检查改按字节（原为字符数）。
- `core.py` `except KeyError` 兜底 `fmt` 变量；`collect_images` 警告改走 stderr；`cli.py` `--lossless` 与 `--target-kb` 同设时告警；重采样统一走 `_resample()`（`encode`/`gui` 两处漏用 `Image.LANCZOS`，未来 Pillow 移除别名会崩 target-kb 降尺寸与 GUI 预览）；移除 `watermark.py` 抽离 Logo 后遗留的未用 import。

### 变更

- **许可证修正 MIT → AGPL-3.0-or-later**：`pyproject.toml` 同步（原误标 MIT）并补 OSI 分类器。
- 内部文档中性化，`.gitignore` 内部文档改中性 `private/`。

## [0.1.0] - 2026-07-04

首个公开版本：图片极致压缩工具。

### 核心能力

- 多格式压缩：JPEG / AVIF / JXL / HEIC / WebP / PNG，支持 AUTO 自动选格式。
- 质量控制：质量值、目标体积、无损模式、感知质量（SSIM / MS-SSIM）。
- 批量并行：多进程 worker + 进度条。
- 文字水印：平铺 / 定位 + 字体查找降级。
- 双入口：CLI（`imgc`）+ GUI（拖拽）；PyInstaller 一键打包（`build_exe.py`）。
