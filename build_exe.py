# -*- coding: utf-8 -*-
"""一键打包为 exe（PyInstaller）。

用法：
  python build_exe.py                       # 默认：CLI + GUI，onedir 模式
  python build_exe.py --target cli          # 只打命令行版（imgc）
  python build_exe.py --target gui          # 只打图形界面版（imgc-gui）
  python build_exe.py --mode onefile        # 单文件（启动慢，分发方便）
  python build_exe.py --target both --mode onedir

产物：
  onedir  → dist/imgc/imgc.exe、dist/imgc-gui/imgc-gui.exe（连同依赖目录）
  onefile → dist/imgc.exe、dist/imgc-gui.exe

说明：
  - 自动检测已装的可选依赖（AVIF/JXL/HEIC/numpy/skimage/mozjpeg/tkinterdnd2）并随包收集，
    没装的不打包（运行时按“缺库降级”处理，与脚本运行一致）。
  - GUI 版用 --windowed（无控制台黑窗），并 --collect-all tkinterdnd2 拉入拖拽原生库。
  - config.py 内嵌进 exe：打包时的配置成为默认值；运行时用 CLI 参数 / GUI 界面覆盖。
    想改默认配置：改 config.py 后重新打包。
  - 多进程（批量并行）在 exe 下可用：入口已有 multiprocessing.freeze_support() 守卫。
"""
import argparse
import importlib.util
import os
import subprocess
import sys

# Windows 控制台默认 GBK，重设为 UTF-8 以正常显示中文/emoji（与 imgc/__init__.py 一致）
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

ROOT = os.path.dirname(os.path.abspath(__file__))

# 可选格式插件：装了才 --collect-all（含原生编解码库，确保随包）
_CODEC_PLUGINS = ["pillow_avif", "pillow_jxl", "pillow_heif"]
# 可选纯模块：装了才 --hidden-import
_OPT_MODULES = ["numpy", "skimage", "mozjpeg_lossless_optimization"]


def _have(mod):
    return importlib.util.find_spec(mod) is not None


def _common_args(name, mode):
    """构造 CLI/GUI 共用的 PyInstaller 参数。"""
    args = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm",
        "--clean",
        "--name", name,
        "--distpath", os.path.join(ROOT, "dist"),
        "--workpath", os.path.join(ROOT, "build"),
        "--specpath", os.path.join(ROOT, "build"),
    ]
    if mode == "onefile":
        args.append("--onefile")                  # 不加则默认 onedir

    # 内嵌 config.py：打包后 DEFAULT_CONFIG_PATH → _MEIPASS/config.py 可被读到
    # 用绝对路径：--specpath 指向 build/，相对路径会以 spec 目录为基准解析而找不到
    sep = os.pathsep                              # Windows ';' / POSIX ':'
    args += ["--add-data", f"{os.path.join(ROOT, 'config.py')}{sep}."]

    # 排除 imgc 用不到的 GUI/可视化框架：Anaconda 等环境常自带 PyQt5/PyQt6，
    # 会触发 PyInstaller “multiple Qt bindings” 冲突；matplotlib 同理不需要
    for mod in ("PyQt5", "PyQt6", "PySide2", "PySide6", "matplotlib"):
        args += ["--exclude-module", mod]

    # 可选格式插件：collect-all 把 C 扩展与捆绑的原生库一并带入
    for mod in _CODEC_PLUGINS:
        if _have(mod):
            args += ["--collect-all", mod]
            print(f"  ✓ 收集插件 {mod}")
    # 可选模块：感知目标(numpy/skimage)、JPEG 再优化(mozjpeg)
    for mod in _OPT_MODULES:
        if _have(mod):
            args += ["--hidden-import", mod]
            print(f"  ✓ 隐藏导入 {mod}")
    return args


def build_cli(mode):
    print("\n📦 打包 CLI：imgc  ←  image_compress.py")
    args = _common_args("imgc", mode)
    args += ["--console", os.path.join(ROOT, "image_compress.py")]   # CLI 保留控制台（看进度条/报告）
    subprocess.check_call(args, cwd=ROOT)
    where = "dist/imgc.exe" if mode == "onefile" else "dist/imgc/imgc.exe"
    print(f"✅ CLI 完成 → {where}")


def build_gui(mode):
    print("\n📦 打包 GUI：imgc-gui  ←  gui.py")
    args = _common_args("imgc-gui", mode)
    args += ["--windowed"]                        # GUI 无控制台黑窗
    if _have("tkinterdnd2"):
        args += ["--collect-all", "tkinterdnd2"]  # 拖拽原生库（tkdnd.tcl/.dll）必须随包
        print("  ✓ 收集 tkinterdnd2（拖拽）")
    else:
        print("  ⚠ 未装 tkinterdnd2：GUI 将无拖拽（仍可用按钮添加文件）")
    args += [os.path.join(ROOT, "gui.py")]
    subprocess.check_call(args, cwd=ROOT)
    where = "dist/imgc-gui.exe" if mode == "onefile" else "dist/imgc-gui/imgc-gui.exe"
    print(f"✅ GUI 完成 → {where}")


def main():
    if not _have("PyInstaller"):
        print("❌ 未安装 PyInstaller，请先：pip install pyinstaller")
        sys.exit(1)

    ap = argparse.ArgumentParser(description="imgc 一键打包为 exe（PyInstaller）")
    ap.add_argument("--target", choices=["cli", "gui", "both"], default="both",
                    help="打包目标：cli / gui / both（默认 both）")
    ap.add_argument("--mode", choices=["onedir", "onefile"], default="onedir",
                    help="打包模式：onedir（默认，启动快）/ onefile（单文件，分发方便）")
    a = ap.parse_args()

    print(f"PyInstaller 打包：target={a.target}  mode={a.mode}")
    if a.target in ("cli", "both"):
        build_cli(a.mode)
    if a.target in ("gui", "both"):
        build_gui(a.mode)
    print("\n🎉 全部完成。产物在 dist/ 下。")


if __name__ == "__main__":
    main()
