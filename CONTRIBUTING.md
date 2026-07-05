# 贡献指南

感谢你对 imgc 的兴趣!本项目当前处于**独立开发阶段**,以收集反馈、打磨功能为主。

## 暂不接受 Pull Request

为保持授权清晰、便于后续规划,**当前不合并外部 PR**。这不是拒绝你的好意,而是出于法律层面的谨慎:

- 本项目以 **AGPL-3.0** 开源(见 `LICENSE`)。外部贡献的代码版权归贡献者本人,只授予 AGPL 权利,这会给后续的授权安排带来复杂性。
- 在搭好贡献者协议(CLA)流程之前,我们选择"只收 Issue"来规避这个坑。

如果你有长期贡献的意愿,欢迎先在 Issue 里打个招呼,我们很乐意沟通。后续若开放 PR,会更新本文件并上线 CLA。

## 欢迎提 Issue

Issue 是当前最有效的参与方式:

- 🐛 **Bug 报告**:复现步骤 + 预期 vs 实际 + 环境。
- 💡 **功能建议**:说明使用场景和期望效果,越具体越好。
- 📝 **文档 / 体验问题**:哪里没说清楚、哪里卡住了,都欢迎反馈。

提 Issue 时尽量包含:

- imgc 版本(或 git 提交哈希)
- 操作系统(桌面工具,主要在 Windows 上开发测试)
- Python 版本,以及已装的可选依赖(在终端 `pip list` 里搜 `avif` / `jxl` / `heif` / `numpy` / `skimage` / `mozjpeg` / `tkinterdnd2`)
- 复现命令(越短越好)与完整报错输出
- 若是压缩效果问题:压前 / 压后体积与格式

## 收到 PR 怎么办

如果你还是开了 PR,我们会礼貌关闭并请你改提 Issue。这不是针对你,只是统一流程——见 `.github/PULL_REQUEST_TEMPLATE.md`。

## 开发

### 项目结构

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
├─ watermark.py     文字水印 + 字体查找降级
├─ core.py          compress_image / 命名模板 / 文件收集去重 / 并行 worker
├─ batch.py         compress + 进度条 + 压缩报告 + 进度回调
└─ cli.py           命令行 main()
```

### 测试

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

集成测试用真实编解码器跑完整流水线(打开→转正→缩放→水印→编码→写盘→重新解码),验证产出文件格式对、可解码、尺寸对、体积达标、无损像素往返。AVIF/JXL/HEIC 没装则自动 `skip`。GUI 配置测试验证导出文件能被 `_safe_parse_config` 安全解析、含 `__import__` 的恶意配置被拒(不执行)。代码风格用 ruff 检查(默认 E4/E7/E9 + F 规则集,忽略 E702 测试里的紧凑分号风格)。

---

## 授权

本项目以 **AGPL-3.0** 开源(见 `LICENSE`)。提 Issue 描述问题 / 建议不涉及代码版权;一旦后续开放 PR,会同步上线 CLA 明确贡献者的授权授予。
