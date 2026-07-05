# -*- coding: utf-8 -*-
"""图片压缩工具 GUI（Tkinter）。

- 选文件/文件夹 → 勾选参数 → 预演/开始 → 实时进度 + 报告
- 水印实时预览画布
- 压缩跑在后台线程，经队列 + root.after 回主线程刷新，不冻界面
- 拖拽为可选增强：装了 tkinterdnd2 才有，否则用按钮添加（自动降级）

运行：python gui.py
"""
import io
import json
import os
import queue
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageOps, ImageTk

from imgc import compress, load_config
from imgc.core import collect_images
from imgc.encode import _encode, _prepare, _resample, collect_meta, resolve_auto_format
from imgc.constants import _LOSSLESS_FORMATS, IS_PRO, _enforce_community
from imgc.watermark import apply_watermark

# 可选拖拽支持
try:
    from tkinterdnd2 import DND_FILES, TkinterDnD
    _DND = True
except Exception:
    _DND = False

_FORMATS = ["AUTO", "JPEG", "WEBP", "AVIF", "JXL", "PNG"]
_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff", ".tif", ".gif", ".heic", ".heif")
# 尺寸模式下拉项：显示名 -> apply_resize 识别的内部英文值
# （Combobox 显示中文，_overrides 传参时映射回英文）
_RESIZE_MODES = [("不改", "none"), ("最长边", "max_side"), ("百分比", "percent"),
                 ("精确宽高", "exact"), ("适配框内", "fit")]
_RESIZE_MODE_MAP = {disp: val for disp, val in _RESIZE_MODES}
# 预览编码前等比缩到此最长边：预览画布本身只几百像素，缩放后 AVIF/JXL 等慢编码器快数倍，
# 水印比例（按最短边）保持一致；仅绝对像素的描边宽会略有差异，可接受。
_PREVIEW_MAX_SIDE = 1000
# 水印预设色板（点选即用，替代系统取色器，规避其首点不生效的怪癖）
_PRESET_COLORS = [
    # 灰阶
    "#FFFFFF", "#F5F5F5", "#E0E0E0", "#BDBDBD", "#9E9E9E", "#757575", "#424242", "#212121",
    "#000000", "#795548", "#5D4037", "#3E2723",
    # 红→橙→黄
    "#FF1744", "#FF5252", "#E53935", "#D32F2F", "#B71C1C", "#FF6D00", "#FF9100", "#FFAB00",
    "#FFC107", "#FFEA00", "#FDD835", "#FBC02D",
    # 绿
    "#76FF03", "#64DD17", "#00E676", "#00C853", "#43A047", "#2E7D32", "#8BC34A", "#558B2F",
    # 青→蓝
    "#1DE9B6", "#00BFA5", "#00ACC1", "#0097A7", "#00B0FF", "#40C4FF", "#2962FF", "#1565C0",
    # 紫→粉
    "#3D5AFE", "#304FFE", "#6200EA", "#4527A0", "#D500F9", "#AA00FF", "#F50057", "#C51162",
    # 浅色系（水印常用）
    "#F06292", "#FF8A65", "#FFD54F", "#AED581", "#4DD0E1", "#7986CB", "#BA68C8", "#E0E0E0",
]


class ImgcGUI:
    def __init__(self, root):
        self.root = root
        root.title("图片极致压缩工具")
        root.geometry("1200x720")
        self._set_window_icon()          # 任务栏/标题栏图标（避免默认白框）
        self.files = []                 # 已添加的文件/文件夹
        self.q = queue.Queue()          # 进度队列（后台线程 → 主线程）
        self.running = False
        self._cancel_event = None       # 停止压缩用（threading.Event）；非 None 表示有任务在跑
        self._orig_img = None           # 保持 ImageTk 引用，防止被 GC
        self._proc_img = None           # 同上（处理后预览）
        self._sel_path = None           # 当前预览的图片路径

        # 预览异步化：避免在水印/参数调整时阻塞主线程造成点击卡顿
        self._pq = queue.Queue()        # 预览结果队列（预览线程 → 主线程）
        self._preview_after = None      # 防抖用的 after 句柄
        self._preview_busy = False      # 是否有预览线程在跑
        self._preview_pending = False   # 忙期间又有新请求 → 完成后重跑

        self._build_vars()
        # 恢复上次的输出目录（首次打开为空，需手动选择）
        s = self._load_settings()
        if s.get("out_dir") and os.path.isdir(s["out_dir"]):
            self.v["out_dir"].set(s["out_dir"])
        self._build_ui()
        self._poll_preview()            # 启动预览队列轮询（常驻）

    # ---------- 窗口图标 ----------
    def _set_window_icon(self):
        """用 Pillow 现画一个图标设给窗口，避免任务栏显示默认白框。
        同时设 taskbar group id 让 Windows 任务栏识别为独立程序图标。"""
        try:
            from PIL import Image, ImageDraw
            icon = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
            d = ImageDraw.Draw(icon)
            # 蓝底圆角方块
            d.rounded_rectangle([4, 4, 60, 60], radius=14, fill=(58, 134, 255, 255))
            # 白色向下箭头（=压缩）
            d.polygon([(32, 46), (18, 26), (27, 26), (27, 14), (37, 14),
                       (37, 26), (46, 26)], fill=(255, 255, 255, 255))
            self._icon_img = ImageTk.PhotoImage(icon)   # 持引用防 GC
            self.root.iconphoto(True, self._icon_img)
        except Exception:
            pass
        # Windows 任务栏分组：用 appid 让任务栏图标独立、不被归到 python.exe 白框
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                "imgc.imagecompress.gui")
        except Exception:
            pass

    # ---------- 配置变量 ----------
    def _build_vars(self):
        self.v = {
            "output_format": tk.StringVar(value="AUTO"),
            "quality": tk.IntVar(value=75),
            "perceptual": tk.BooleanVar(value=False),
            "perceptual_min_ssim": tk.DoubleVar(value=0.98),
            "lossless": tk.BooleanVar(value=False),
            "target_kb": tk.StringVar(value=""),
            "resize_mode": tk.StringVar(value="不改"),
            "resize_w": tk.StringVar(value=""),
            "resize_h": tk.StringVar(value=""),
            "resize_percent": tk.StringVar(value=""),
            "resize_allow_upscale": tk.BooleanVar(value=False),
            "output_name": tk.StringVar(value=""),
            "rename_seq_pad": tk.IntVar(value=3),
            "watermark": tk.BooleanVar(value=False),
            "wm_text": tk.StringVar(value=""),
            "wm_image": tk.StringVar(value=""),
            "wm_position": tk.StringVar(value="se"),
            "wm_opacity": tk.DoubleVar(value=0.5),
            "wm_color": tk.StringVar(value="#FFFFFF"),
            "wm_font_size": tk.DoubleVar(value=0.05),
            "wm_scale": tk.DoubleVar(value=0.15),
            "wm_tile_density": tk.DoubleVar(value=2.0),
            "wm_rotate": tk.IntVar(value=0),
            "strip_metadata": tk.BooleanVar(value=True),
            "skip_if_larger": tk.BooleanVar(value=True),
            "skip_existing": tk.BooleanVar(value=False),
            "make_text": tk.BooleanVar(value=False),
            "out_dir": tk.StringVar(value=""),
            "remember_out": tk.BooleanVar(value=True),
            "dry_run": tk.BooleanVar(value=False),
            "preset": tk.StringVar(value=""),            # 配置预设：photo/web/screenshot（空=不应用）
            "report_path": tk.StringVar(value=""),        # 批量结果报告导出路径(.json/.csv)
        }

    # ---------- 界面 ----------
    def _build_ui(self):
        root = self.root
        root.columnconfigure(0, weight=1)
        root.columnconfigure(1, weight=1)
        root.rowconfigure(1, weight=1)

        # 顶部：左=文件列表 |分隔条1| 中=原图预览 |分隔条2| 右=压缩/水印后预览
        # 列 0/2/4 放内容，列 1/3 是可拖拽分隔条
        top = ttk.Frame(root, padding=6)
        top.grid(row=0, column=0, columnspan=2, sticky="nsew")
        top.columnconfigure(0, weight=0, minsize=210, pad=0)   # 文件列表
        top.columnconfigure(1, weight=0, minsize=6, pad=0)     # 分隔条1
        top.columnconfigure(2, weight=1, minsize=120, pad=0)   # 原图
        top.columnconfigure(3, weight=0, minsize=6, pad=0)     # 分隔条2
        top.columnconfigure(4, weight=1, minsize=120, pad=0)   # 处理后

        # 输入区（左列）
        inp = ttk.LabelFrame(top, text="待处理（文件 / 文件夹）", padding=6)
        inp.grid(row=0, column=0, sticky="nsew", padx=(0, 0))
        inp.rowconfigure(0, weight=1)
        inp.columnconfigure(0, weight=1)
        self.lst = tk.Listbox(inp, height=10, exportselection=False)
        self.lst.grid(row=0, column=0, sticky="nsew")
        self.lst.bind("<<ListboxSelect>>", self._on_select)
        sb = ttk.Scrollbar(inp, orient="vertical", command=self.lst.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self.lst.config(yscrollcommand=sb.set)
        btns = ttk.Frame(inp)
        btns.grid(row=1, column=0, columnspan=2, sticky="w", pady=(4, 0))
        ttk.Button(btns, text="添加文件", command=self._add_files).pack(side="left")
        ttk.Button(btns, text="添加文件夹", command=self._add_dir).pack(side="left", padx=4)
        ttk.Button(btns, text="移除选中", command=self._remove_sel).pack(side="left")
        ttk.Button(btns, text="清空", command=self._clear).pack(side="left", padx=4)
        tip = "（可拖拽文件到此）" if _DND else "（未装 tkinterdnd2，用按钮添加）"
        ttk.Label(inp, text=tip, foreground="#888").grid(row=2, column=0, sticky="w")
        if _DND:
            self.lst.drop_target_register(DND_FILES)
            self.lst.dnd_bind("<<Drop>>", self._on_drop)

        # 原图预览（中列）—— 与右列结构完全对称，保证两块画布同尺寸
        po = ttk.LabelFrame(top, text="原图", padding=6)
        po.grid(row=0, column=2, sticky="nsew", padx=2)
        po.rowconfigure(0, weight=1)
        po.columnconfigure(0, weight=1)
        self.canvas_orig = tk.Canvas(po, bg="#2b2b2b", height=200, highlightthickness=0)
        self.canvas_orig.grid(row=0, column=0, sticky="nsew")
        # 用与右列同类的 ttk.Button 作占位（禁用），保证两框第 1 行高度严格一致
        ttk.Button(po, text="原图参考（未压缩）", state="disabled").grid(row=1, column=0, sticky="w", pady=(4, 0))

        # 分隔条2（中↔右）
        div2 = self._make_sash(top, side="right", content_col=2)
        div2.grid(row=0, column=3, sticky="ns", padx=1)

        # 压缩/水印后预览（右列）
        pp = ttk.LabelFrame(top, text="压缩 + 水印后", padding=6)
        pp.grid(row=0, column=4, sticky="nsew", padx=(2, 0))
        pp.rowconfigure(0, weight=1)
        pp.columnconfigure(0, weight=1)
        self.canvas_proc = tk.Canvas(pp, bg="#2b2b2b", height=200, highlightthickness=0)
        self.canvas_proc.grid(row=0, column=0, sticky="nsew")
        self._btn_refresh = ttk.Button(pp, text="刷新预览", command=self._refresh_preview)
        self._btn_refresh.grid(row=1, column=0, sticky="w", pady=(4, 0))

        # 分隔条1（左↔中）：放在最后，确保右列已建好
        div1 = self._make_sash(top, side="left", content_col=0)
        div1.grid(row=0, column=1, sticky="ns", padx=1)

        # 中部：参数选项卡
        nb = ttk.Notebook(root)
        nb.grid(row=1, column=0, columnspan=2, sticky="nsew", padx=6)
        self._tab_basic(nb)
        self._tab_resize(nb)
        self._tab_rename(nb)
        self._tab_watermark(nb)
        self._tab_other(nb)

        # 底部：输出目录 + 运行控制
        bot = ttk.Frame(root, padding=6)
        bot.grid(row=2, column=0, columnspan=2, sticky="ew")
        bot.columnconfigure(1, weight=1)
        ttk.Label(bot, text="输出目录").grid(row=0, column=0, sticky="w")
        ttk.Entry(bot, textvariable=self.v["out_dir"]).grid(row=0, column=1, sticky="ew", padx=4)
        ttk.Button(bot, text="浏览", command=self._pick_out).grid(row=0, column=2)
        ttk.Checkbutton(bot, text="记住目录", variable=self.v["remember_out"],
                        command=self._save_settings).grid(row=0, column=3, padx=6)
        ttk.Checkbutton(bot, text="预演不写盘", variable=self.v["dry_run"]).grid(row=0, column=4, padx=6)
        self.btn_run = ttk.Button(bot, text="开始压缩", command=self._run)
        self.btn_run.grid(row=0, column=5, padx=(6, 0))
        self.btn_stop = ttk.Button(bot, text="停止", command=self._cancel, state="disabled")
        self.btn_stop.grid(row=0, column=6, padx=(4, 0))

        self.pbar = ttk.Progressbar(root, mode="determinate")
        self.pbar.grid(row=3, column=0, columnspan=2, sticky="ew", padx=6, pady=(2, 0))
        self.log = tk.Text(root, height=9, state="disabled", font=("Consolas", 9))
        self.log.grid(row=4, column=0, columnspan=2, sticky="nsew", padx=6, pady=6)
        root.rowconfigure(4, weight=1)

    # ---------- 可拖拽分隔条 ----------
    def _make_sash(self, top, side, content_col):
        """创建竖向可拖拽分隔条。side='left' 表示左侧是文件列表(content_col),
        'right' 表示分隔的是中右两块预览。拖动改变相邻列的 minsize。"""
        sash = tk.Frame(top, bg="#9e9e9e", width=6, relief="flat",
                        cursor="sb_h_double_arrow")
        sash._top = top
        sash._side = side
        sash._content_col = content_col
        sash.bind("<ButtonPress-1>", self._sash_press)
        sash.bind("<B1-Motion>", self._sash_drag)
        sash.bind("<ButtonRelease-1>", self._sash_release)
        sash.bind("<Enter>", lambda e: sash.config(bg="#4a90d9"))
        sash.bind("<Leave>", lambda e: sash.config(bg="#9e9e9e"))
        return sash

    def _sash_press(self, e):
        self._sash_start = e.x_root
        top = e.widget._top
        # 记录拖动起始时左/中/右三列的当前像素宽
        self._sash_cols = {}
        for c in (0, 2, 4):
            self._sash_cols[c] = top.grid_bbox(column=c, row=0)[2] or 0

    def _sash_drag(self, e):
        top = e.widget._top
        side = e.widget._side
        dx = e.x_root - self._sash_start
        if side == "left":
            # 文件列表宽 = 起始宽 + dx，限最小 150
            new_left = max(150, self._sash_cols[0] + dx)
            top.columnconfigure(0, minsize=new_left, weight=0)
        else:
            # 中列固定到目标宽（weight=0），右列 weight=1 吸收剩余 → 改变中/右比例
            total = self._sash_cols[2] + self._sash_cols[4]
            new_mid = max(120, self._sash_cols[2] + dx)
            new_mid = min(new_mid, total - 120)         # 给右列留至少 120
            top.columnconfigure(2, minsize=new_mid, weight=0)
            top.columnconfigure(4, minsize=0, weight=1)

    def _sash_release(self, e):
        # 拖完重画预览，使画布按新尺寸缩放图像
        self._refresh_preview()

    def _tab_basic(self, nb):
        f = ttk.Frame(nb, padding=8)
        nb.add(f, text="基本")
        f.columnconfigure(1, weight=1)
        ttk.Label(f, text="输出格式").grid(row=0, column=0, sticky="w")
        ttk.Combobox(f, textvariable=self.v["output_format"], values=_FORMATS,
                     width=8, state="readonly").grid(row=0, column=1, sticky="w", padx=4)
        ttk.Label(f, text="质量").grid(row=0, column=2, sticky="w", padx=(12, 0))
        ttk.Spinbox(f, from_=1, to=100, textvariable=self.v["quality"], width=6).grid(row=0, column=3, sticky="w", padx=4)
        ttk.Checkbutton(f, text="感知目标", variable=self.v["perceptual"],
                        command=self._refresh_preview).grid(row=1, column=0, columnspan=2, sticky="w", pady=4)
        ttk.Checkbutton(f, text="无损编码(仅WEBP/JXL/PNG)", variable=self.v["lossless"],
                        command=self._refresh_preview).grid(row=1, column=2, columnspan=2, sticky="w", pady=4)
        ttk.Label(f, text="目标体积 KB").grid(row=2, column=0, sticky="w")
        ttk.Entry(f, textvariable=self.v["target_kb"], width=10).grid(row=2, column=1, sticky="w", padx=4)
        ttk.Label(f, text="（留空=不启用）", foreground="#888").grid(row=2, column=2, columnspan=2, sticky="w")
        # 感知阈值滑块：拖动实时显示数值；仅“感知目标”开启时影响编码
        ttk.Label(f, text="感知阈值").grid(row=3, column=0, sticky="w")
        ttk.Scale(f, from_=0.90, to=0.999, orient="horizontal",
                  variable=self.v["perceptual_min_ssim"],
                  command=self._on_ssim_change).grid(row=3, column=1, sticky="ew", padx=4)
        self._ssim_label = ttk.Label(f, text="0.980", width=5)
        self._ssim_label.grid(row=3, column=2, sticky="w")
        ttk.Label(f, text="0.99≈视觉无损 / 0.98 高质 / 0.95 均衡 / 0.92 激进（越低越小）",
                  foreground="#888").grid(row=4, column=0, columnspan=4, sticky="w", pady=(2, 0))
        # 配置预设：内置 photo/web/screenshot + 用户自定义预设；选定后把参数填进界面
        ttk.Label(f, text="预设").grid(row=5, column=0, sticky="w", pady=(8, 0))
        cb = ttk.Combobox(f, textvariable=self.v["preset"], width=12, state="readonly")
        cb.grid(row=5, column=1, sticky="w", padx=4, pady=(8, 0))
        cb.bind("<<ComboboxSelected>>", lambda e: self._apply_preset(self.v["preset"].get()))
        self._preset_cb = cb
        self._refresh_presets()
        ttk.Button(f, text="保存为预设…", command=self._save_preset).grid(
            row=5, column=2, sticky="w", padx=4, pady=(8, 0))
        ttk.Button(f, text="删除预设", command=self._delete_preset).grid(
            row=5, column=3, sticky="w", padx=4, pady=(8, 0))

    def _tab_resize(self, nb):
        f = ttk.Frame(nb, padding=8)
        nb.add(f, text="尺寸")
        ttk.Label(f, text="模式").grid(row=0, column=0, sticky="w")
        ttk.Combobox(f, textvariable=self.v["resize_mode"],
                     values=[disp for disp, _ in _RESIZE_MODES],
                     width=10, state="readonly").grid(row=0, column=1, sticky="w", padx=4)
        ttk.Label(f, text="宽").grid(row=1, column=0, sticky="w")
        ttk.Entry(f, textvariable=self.v["resize_w"], width=8).grid(row=1, column=1, sticky="w", padx=4)
        ttk.Label(f, text="高").grid(row=1, column=2, sticky="w")
        ttk.Entry(f, textvariable=self.v["resize_h"], width=8).grid(row=1, column=3, sticky="w", padx=4)
        ttk.Label(f, text="百分比").grid(row=2, column=0, sticky="w")
        ttk.Entry(f, textvariable=self.v["resize_percent"], width=8).grid(row=2, column=1, sticky="w", padx=4)
        ttk.Checkbutton(f, text="允许放大", variable=self.v["resize_allow_upscale"]).grid(row=2, column=2, columnspan=2, sticky="w")
        ttk.Label(f, text="最长边模式：填“宽”限最长边；精确/适配：填宽高；百分比：填百分比",
                  foreground="#888").grid(row=3, column=0, columnspan=4, sticky="w", pady=(6, 0))

    def _tab_rename(self, nb):
        f = ttk.Frame(nb, padding=8)
        nb.add(f, text="重命名")
        ttk.Label(f, text="命名模板").grid(row=0, column=0, sticky="w")
        ttk.Entry(f, textvariable=self.v["output_name"], width=28).grid(row=0, column=1, columnspan=3, sticky="w", padx=4)
        ttk.Label(f, text="占位符：{name}原名 {seq}序号 {date}日期 {time}时间 {parent}父目录；留空=原名_compressed",
                  foreground="#888").grid(row=1, column=0, columnspan=4, sticky="w", pady=(4, 0))
        ttk.Label(f, text="序号补零位数").grid(row=2, column=0, sticky="w")
        ttk.Spinbox(f, from_=0, to=8, textvariable=self.v["rename_seq_pad"], width=6).grid(row=2, column=1, sticky="w", padx=4)

    def _tab_watermark(self, nb):
        f = ttk.Frame(nb, padding=8)
        nb.add(f, text="水印")
        # 6 列布局：左半 0-1 放“位置”九宫格；右半 2-5 放参数 [标签][输入][标签][输入]。
        # 九宫格与参数并排（共享 row 3-5），避免纵向堆叠把“字号比例/旋转角度”挤出可视区。
        f.columnconfigure(0, weight=0, minsize=78)   # 左侧标签（文字/Logo/位置）
        f.columnconfigure(1, weight=1)                # 左侧输入 / 九宫格
        f.columnconfigure(2, weight=0, minsize=64)   # 右侧标签1
        f.columnconfigure(3, weight=0)                # 右侧输入1
        f.columnconfigure(4, weight=0, minsize=78)   # 右侧标签2
        f.columnconfigure(5, weight=0)                # 右侧输入2
        ttk.Checkbutton(f, text="启用水印", variable=self.v["watermark"],
                        command=self._refresh_preview).grid(row=0, column=0, columnspan=6, sticky="w")
        # 文字
        ttk.Label(f, text="文字").grid(row=1, column=0, sticky="w")
        ttk.Entry(f, textvariable=self.v["wm_text"], width=30).grid(row=1, column=1, columnspan=5, sticky="we", padx=4)
        # Logo 控件。默认藏起留干净界面;IS_PRO=1 时显示。
        if IS_PRO:
            ttk.Label(f, text="Logo(PNG)").grid(row=2, column=0, sticky="w")
            ttk.Entry(f, textvariable=self.v["wm_image"], width=24).grid(row=2, column=1, columnspan=4, sticky="we", padx=4)
            ttk.Button(f, text="选图", command=self._pick_logo).grid(row=2, column=5, sticky="w")
        # 左：位置九宫格（row 3-5, col 0-1）；右：三排参数（row 3-5, col 2-5）并排
        ttk.Label(f, text="位置", foreground="#666").grid(row=3, column=0, sticky="nw", pady=(2, 0))
        self._build_pos_picker(f).grid(row=3, column=1, rowspan=3, sticky="w", padx=4, pady=(2, 0))
        # 右侧第一排：透明度 / 颜色
        ttk.Label(f, text="透明度").grid(row=3, column=2, sticky="w", pady=(2, 0))
        ttk.Spinbox(f, from_=0, to=1, increment=0.1, textvariable=self.v["wm_opacity"],
                    width=6, command=self._refresh_preview).grid(row=3, column=3, sticky="w", padx=4, pady=(2, 0))
        ttk.Label(f, text="颜色", foreground="#666").grid(row=3, column=4, sticky="w", padx=(10, 0), pady=(2, 0))
        self._color_btn = tk.Button(f, text="██ #FFFFFF", bg="#FFFFFF", relief="flat", command=self._pick_color)
        self._color_btn.grid(row=3, column=5, sticky="w", pady=(2, 0))
        # 右侧第二排：字号比例(基础) / Logo宽比例(IS_PRO=1 时显示,2.2)
        ttk.Label(f, text="字号比例").grid(row=4, column=2, sticky="w")
        ttk.Spinbox(f, from_=0.01, to=0.5, increment=0.01, textvariable=self.v["wm_font_size"],
                    width=6, command=self._refresh_preview).grid(row=4, column=3, sticky="w", padx=4)
        if IS_PRO:
            ttk.Label(f, text="Logo宽比例", foreground="#666").grid(row=4, column=4, sticky="w", padx=(10, 0))
            ttk.Spinbox(f, from_=0.02, to=1.0, increment=0.01, textvariable=self.v["wm_scale"],
                        width=6, command=self._refresh_preview).grid(row=4, column=5, sticky="w")
        # 右侧第三排：平铺密度 / 旋转角度(平铺时生效,防盗图斜铺)——IS_PRO=1 时显示(2.2)
        # 默认藏起;提示语也只在 IS_PRO=1 时显示(避免描述不存在的控件)。
        if IS_PRO:
            ttk.Label(f, text="平铺密度").grid(row=5, column=2, sticky="w")
            ttk.Spinbox(f, from_=1.2, to=5.0, increment=0.1, textvariable=self.v["wm_tile_density"],
                        width=6, command=self._refresh_preview).grid(row=5, column=3, sticky="w", padx=4)
            ttk.Label(f, text="旋转角度", foreground="#666").grid(row=5, column=4, sticky="w", padx=(10, 0))
            ttk.Spinbox(f, from_=-90, to=90, increment=5, textvariable=self.v["wm_rotate"],
                        width=6, command=self._refresh_preview).grid(row=5, column=5, sticky="w")
            ttk.Label(f, text="平铺密度：值越小水印越密；旋转：平铺时常配 30° 做斜铺防盗图",
                      foreground="#888", font=("Segoe UI", 8)) \
                .grid(row=6, column=0, columnspan=6, sticky="w", pady=(2, 0))

    def _build_pos_picker(self, parent):
        """3×3 九宫格 + 平铺按钮，直观选水印位置（替代字母下拉）。"""
        frame = ttk.Frame(parent)
        self._pos_buttons = {}
        grid = [["nw", "n", "ne"], ["w", "c", "e"], ["sw", "s", "se"]]
        for r, row in enumerate(grid):
            for c, pos in enumerate(row):
                b = tk.Button(frame, text="·", width=3, relief="flat",
                              command=lambda p=pos: self._set_pos(p))
                b.grid(row=r, column=c, padx=1, pady=1, ipadx=2, ipady=1)
                self._pos_buttons[pos] = b
        tb = tk.Button(frame, text="平铺", width=5, relief="flat",
                       command=lambda: self._set_pos("tile"))
        tb.grid(row=0, column=3, rowspan=3, padx=(8, 0), sticky="ns")
        self._pos_buttons["tile"] = tb
        self._sync_pos_buttons()
        return frame

    def _set_pos(self, pos):
        self.v["wm_position"].set(pos)
        self._sync_pos_buttons()
        self._refresh_preview()

    def _sync_pos_buttons(self):
        cur = self.v["wm_position"].get()
        for p, b in self._pos_buttons.items():
            if p == cur:
                b.config(relief="sunken", bg="#4a90d9", fg="white")
            else:
                b.config(relief="flat", bg="#d9d9d9", fg="black")

    def _tab_other(self, nb):
        f = ttk.Frame(nb, padding=8)
        nb.add(f, text="其他")
        # 4 个开关排成 2×2，省垂直空间，避免最后一行提示被 notebook 底部裁剪
        ttk.Checkbutton(f, text="剥离元数据(EXIF/GPS)", variable=self.v["strip_metadata"]).grid(row=0, column=0, sticky="w")
        ttk.Checkbutton(f, text="压后更大则保留原图", variable=self.v["skip_if_larger"]).grid(row=0, column=1, sticky="w", padx=(16, 0))
        ttk.Checkbutton(f, text="输出已存在则跳过", variable=self.v["skip_existing"]).grid(row=1, column=0, sticky="w")
        ttk.Checkbutton(f, text="额外导出 Base64 文本(.txt)", variable=self.v["make_text"]).grid(row=1, column=1, sticky="w", padx=(16, 0))
        ttk.Separator(f, orient="horizontal").grid(row=2, column=0, columnspan=2, sticky="ew", pady=(8, 6))
        bf = ttk.Frame(f)
        bf.grid(row=3, column=0, columnspan=2, sticky="w")
        ttk.Button(bf, text="导入配置…", command=self._import_config).pack(side="left")
        ttk.Button(bf, text="导出配置…", command=self._export_config).pack(side="left", padx=4)
        ttk.Separator(f, orient="horizontal").grid(row=5, column=0, columnspan=2, sticky="ew", pady=(8, 6))
        ttk.Label(f, text="报告导出").grid(row=6, column=0, sticky="w")
        ttk.Entry(f, textvariable=self.v["report_path"], width=28).grid(row=6, column=1, sticky="ew", padx=4)
        ttk.Label(f, text="批量结果导出 JSON/CSV/Markdown（留空=不导出）", foreground="#888") \
            .grid(row=7, column=0, columnspan=2, sticky="w")
        f.columnconfigure(1, weight=1)

    # ---------- 输入操作 ----------
    def _add_paths(self, paths):
        # 把文件夹展开成其中的图片文件，这样列表显示的是图片名、预览也能直接用
        files = collect_images(list(paths), recursive=True, supported_exts=list(_EXTS))
        added = False
        for p in files:
            if p not in self.files:
                self.files.append(p)
                self.lst.insert("end", os.path.basename(p))   # 只显示文件名
                added = True
        if added and not self._sel_path:
            self.lst.selection_clear(0, "end")
            self.lst.selection_set(0)
            self._sel_path = self.files[0]
            self._refresh_preview()
        elif added:
            self._refresh_preview()

    def _add_files(self):
        ps = filedialog.askopenfilenames(title="选择图片",
                                         filetypes=[("图片", "*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff *.gif *.heic *.heif"), ("全部", "*.*")])
        self._add_paths(ps)

    def _add_dir(self):
        d = filedialog.askdirectory(title="选择文件夹")
        if d:
            self._add_paths([d])

    def _remove_sel(self):
        for i in reversed(self.lst.curselection()):
            del self.files[i]
            self.lst.delete(i)
        self._sel_path = None
        if self.files:
            self.lst.selection_set(0)
            self._sel_path = self.files[0] if os.path.isfile(self.files[0]) else None
        self._refresh_preview()

    def _clear(self):
        self.files.clear()
        self.lst.delete(0, "end")
        self._sel_path = None
        self._refresh_preview()

    def _on_drop(self, event):
        # tkinterdnd2 传来的是 {路径} 空格分隔，用 splitlist 解析
        self._add_paths(self.root.tk.splitlist(event.data))

    def _pick_out(self):
        d = filedialog.askdirectory(title="选择输出目录")
        if d:
            self.v["out_dir"].set(d)
            self._save_settings()

    # ---------- 输出目录记忆 ----------
    def _settings_path(self):
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
        return os.path.join(base, "imgc_gui_settings.json")

    def _load_settings(self):
        try:
            with open(self._settings_path(), "r", encoding="utf-8") as fp:
                return json.load(fp)
        except Exception:
            return {}

    def _save_settings(self):
        """勾选“记住目录”时把当前输出目录持久化，下次打开自动回填。"""
        try:
            data = {}
            if self.v["remember_out"].get() and self.v["out_dir"].get().strip():
                data["out_dir"] = self.v["out_dir"].get().strip()
            with open(self._settings_path(), "w", encoding="utf-8") as fp:
                json.dump(data, fp, ensure_ascii=False, indent=2)
        except Exception:
            pass

    # ---------- 配置导入 / 导出（与 CLI 的 config.py 互通）----------
    def _export_config(self):
        """把当前界面设置导出为 config.py（AST 字面量格式，可被 CLI -c 加载）。"""
        path = filedialog.asksaveasfilename(
            title="导出配置到", defaultextension=".py",
            filetypes=[("Python 配置", "*.py"), ("全部", "*.*")],
            initialfile="imgc_config.py")
        if not path:
            return
        try:
            from imgc.constants import DEFAULT_CONFIG
            cfg = dict(DEFAULT_CONFIG)
            cfg.update(self._overrides())
            # 这些是内部常量 / GUI 专用 / 机器相关字段,不该写进可移植的 CLI 配置
            # (与 _preset_params 的 skip 集一致:out_dir/report_path/dry_run 写进导出配置,
            #  别机加载会 dry_run=True 不写盘、或指向不存在的目录)
            skip = {"supported_exts", "progress", "out_dir", "report_path", "dry_run"}
            lines = [
                "# -*- coding: utf-8 -*-",
                '"""图片压缩配置（由 GUI 导出）。可直接 `imgc-cli -c 本文件 …` 加载，或复制回根目录 config.py。"""',
                "",
            ]
            for k in DEFAULT_CONFIG:
                if k in skip:
                    continue
                lines.append(f"{k} = {cfg[k]!r}")
            with open(path, "w", encoding="utf-8") as fp:
                fp.write("\n".join(lines) + "\n")
            messagebox.showinfo("导出成功", f"配置已写入：\n{path}")
        except Exception as e:
            messagebox.showerror("导出失败", f"{type(e).__name__}: {e}")

    def _import_config(self):
        """从 config.py 载入设置到界面（用 AST 安全解析，仅字面量，无代码执行风险）。"""
        path = filedialog.askopenfilename(
            title="导入配置文件",
            filetypes=[("Python 配置", "*.py"), ("全部", "*.*")])
        if not path:
            return
        try:
            from imgc.config import _safe_parse_config
            self._apply_config(_safe_parse_config(path))
            messagebox.showinfo("导入成功", f"已从配置载入设置：\n{path}")
            self._refresh_preview()
        except Exception as e:
            messagebox.showerror("导入失败", f"{type(e).__name__}: {e}")

    # 配置键 -> (界面变量名, 转换函数)；值非 None 时直接套用
    _CFG_DIRECT = [
        ("output_format", "output_format", str),
        ("quality", "quality", int),
        ("lossless", "lossless", bool),
        ("perceptual", "perceptual", bool),
        ("perceptual_min_ssim", "perceptual_min_ssim", float),
        ("resize_allow_upscale", "resize_allow_upscale", bool),
        ("rename_seq_pad", "rename_seq_pad", int),
        ("watermark", "watermark", bool),
        ("wm_position", "wm_position", str),
        ("wm_opacity", "wm_opacity", float),
        ("wm_color", "wm_color", str),
        ("wm_font_size", "wm_font_size", float),
        ("wm_scale", "wm_scale", float),
        ("wm_tile_density", "wm_tile_density", float),
        ("wm_rotate", "wm_rotate", int),
        ("strip_metadata", "strip_metadata", bool),
        ("skip_if_larger", "skip_if_larger", bool),
        ("skip_existing", "skip_existing", bool),
        ("make_text", "make_text", bool),
        ("dry_run", "dry_run", bool),
    ]
    # 字符串/数值字段：None → 空串（清空输入框）
    _CFG_STR_OR_EMPTY = ("target_kb", "resize_w", "resize_h", "resize_percent",
                         "output_name", "wm_text", "wm_image", "out_dir", "report_path")

    def _apply_config(self, cfg):
        """把解析出的配置字典填进界面变量（仅填 GUI 暴露的项）。"""
        v = self.v
        for ck, vk, cast in self._CFG_DIRECT:
            if ck in cfg and cfg[ck] is not None:
                v[vk].set(cast(cfg[ck]))
        for ck in self._CFG_STR_OR_EMPTY:
            if ck in cfg:
                val = cfg[ck]
                v[ck].set("" if val is None else str(val))
        # resize_mode：内部英文值 → 下拉显示名
        if "resize_mode" in cfg:
            disp = next((d for d, val in _RESIZE_MODES if val == cfg["resize_mode"]), "不改")
            v["resize_mode"].set(disp)
        # 衍生控件状态同步
        sval = cfg.get("perceptual_min_ssim")
        if sval is not None:
            self._ssim_label.config(text=f"{float(sval):.3f}")
        if "wm_position" in cfg:
            self._sync_pos_buttons()
        if cfg.get("wm_color"):
            self._update_color_btn(cfg["wm_color"])

    def _apply_preset(self, p):
        """把预设参数填进界面（仅预设内定义的项，其余保持；填后可继续手动调整）。
        支持内置预设与用户自定义预设。web 预设的 max_side 在 GUI 里用"最长边"模式 + 宽字段表达。
        """
        if not p:
            return
        from imgc.presets import resolve_preset
        cfg = resolve_preset(p)
        if cfg is None:
            return
        cfg = dict(cfg)
        if cfg.get("max_side"):                    # max_side → 最长边模式 + 宽字段
            cfg["resize_mode"] = "max_side"
            cfg["resize_w"] = str(cfg["max_side"])
        self._apply_config(cfg)
        self._refresh_preview()

    def _refresh_presets(self):
        """刷新预设下拉：空 + 内置 + 用户自定义预设。"""
        from imgc.constants import PRESETS
        from imgc.presets import list_user_presets
        names = [""] + list(PRESETS.keys()) + list_user_presets()
        try:
            self._preset_cb.configure(values=names)
        except (AttributeError, tk.TclError):
            pass

    def _preset_params(self):
        """收集"作为预设保存"的参数：在 _overrides 基础上去掉会话/环境相关项。

        out_dir / report_path 是本机路径，dry_run / progress 是运行模式与 GUI 内部覆盖，
        随预设带走会在别处套用时串位（如 CLI 套用预设被强制关进度条、输出到陌生目录）。
        压缩参数（格式/质量/尺寸/水印/重命名等）照常保留。
        """
        skip = {"out_dir", "report_path", "progress", "dry_run"}
        return {k: v for k, v in self._overrides().items() if k not in skip}

    def _save_preset(self):
        """把当前界面参数存为自定义预设（弹窗输名，存到用户配置目录）。"""
        from imgc.presets import save_user_preset
        name = tk.StringVar()

        win = tk.Toplevel(self.root)
        win.title("保存为预设")
        win.transient(self.root)
        win.grab_set()
        win.resizable(False, False)
        ttk.Label(win, text="预设名：").grid(row=0, column=0, padx=8, pady=8, sticky="w")
        e = ttk.Entry(win, textvariable=name, width=22)
        e.grid(row=0, column=1, padx=8, pady=8)
        e.focus_set()

        def ok():
            n = name.get().strip()
            if not n:
                messagebox.showwarning("保存预设", "预设名不能为空", parent=win)
                return
            try:
                save_user_preset(n, self._preset_params())
            except ValueError as ex:
                messagebox.showwarning("保存预设", str(ex), parent=win)
                return
            win.destroy()
            self._refresh_presets()
            self.v["preset"].set(n)
            messagebox.showinfo("保存预设", f"已保存预设「{n}」")

        ttk.Button(win, text="保存", command=ok).grid(row=1, column=0, columnspan=2, pady=8)
        win.bind("<Return>", lambda _e: ok())

    def _delete_preset(self):
        """删除当前选中的自定义预设（内置不可删）。"""
        from imgc.constants import PRESETS
        from imgc.presets import delete_user_preset
        p = self.v["preset"].get().strip()
        if not p:
            messagebox.showinfo("删除预设", "请先在下拉框选择一个预设")
            return
        if p in PRESETS:
            messagebox.showinfo("删除预设", f"「{p}」是内置预设，不可删除")
            return
        if not messagebox.askyesno("删除预设", f"确认删除自定义预设「{p}」？"):
            return
        if delete_user_preset(p):
            self.v["preset"].set("")
            self._refresh_presets()
            messagebox.showinfo("删除预设", f"已删除「{p}」")
        else:
            messagebox.showinfo("删除预设", f"「{p}」不在自定义预设中")

    def _pick_logo(self):
        p = filedialog.askopenfilename(title="选择 Logo(PNG)", filetypes=[("PNG", "*.png"), ("全部", "*.*")])
        if p:
            self.v["wm_image"].set(p)
            self._refresh_preview()

    def _pick_color(self):
        """弹出自定义调色盘选色（避开系统取色器“首次点色盘不生效”的怪癖）。"""
        cur = self.v["wm_color"].get().strip().upper() or "#FFFFFF"

        win = tk.Toplevel(self.root)
        win.title("选择水印颜色")
        win.transient(self.root)
        win.grab_set()
        win.resizable(False, False)

        lf = ttk.LabelFrame(win, text="预设颜色（点选即用）", padding=8)
        lf.pack(fill="x", padx=8, pady=8)
        for i, c in enumerate(_PRESET_COLORS):
            tk.Button(lf, bg=c, width=4, height=2, relief="flat", bd=0,
                      activebackground=c,
                      command=lambda c=c: self._commit_color(win, c)) \
                .grid(row=i // 8, column=i % 8, padx=2, pady=2)

        cf = ttk.Frame(win)
        cf.pack(fill="x", padx=8, pady=(0, 8))
        ttk.Label(cf, text="自定义 #RRGGBB").pack(side="left")
        ent = ttk.Entry(cf, width=9)
        ent.insert(0, cur)
        ent.pack(side="left", padx=6)
        self._color_prev = tk.Label(cf, bg=cur, width=4, relief="sunken")
        self._color_prev.pack(side="left", padx=6)

        def sync(_e=None):
            v = ent.get().strip()
            if len(v) == 7 and v[0] == "#":
                try:
                    int(v[1:], 16)
                    self._color_prev.config(bg=v)
                except ValueError:
                    pass

        def commit_entry(_e=None):
            v = ent.get().strip()
            if len(v) == 7 and v[0] == "#":
                try:
                    int(v[1:], 16)
                    self._commit_color(win, v.upper())
                    return
                except ValueError:
                    pass
            win.destroy()                       # 非法输入视为取消

        ent.bind("<KeyRelease>", sync)
        ent.bind("<Return>", commit_entry)
        ent.focus_set()

        bf = ttk.Frame(win)
        bf.pack(fill="x", padx=8, pady=(0, 8))
        ttk.Button(bf, text="取消", command=win.destroy).pack(side="right")
        ttk.Button(bf, text="确定", command=commit_entry).pack(side="right", padx=4)

        win.update_idletasks()
        x = self.root.winfo_rootx() + 80
        y = self.root.winfo_rooty() + 80
        win.geometry(f"+{x}+{y}")
        win.protocol("WM_DELETE_WINDOW", win.destroy)

    def _commit_color(self, win, hexv):
        win.destroy()
        self.v["wm_color"].set(hexv)
        self._update_color_btn(hexv)
        self._refresh_preview()

    def _update_color_btn(self, hexv):
        """同步颜色按钮的文本/底色/字色（导入配置时复用）。"""
        try:
            rgb = tuple(int(hexv[i:i + 2], 16) for i in (1, 3, 5))
        except (ValueError, IndexError):
            rgb = (255, 255, 255)
        self._color_btn.config(text=f"██ {hexv}", bg=hexv,
                               fg="#000000" if self._luma(rgb) > 128 else "#FFFFFF")

    @staticmethod
    def _luma(rgb):
        if not rgb:
            return 0
        r, g, b = (int(x) for x in rgb[:3])
        return 0.299 * r + 0.587 * g + 0.114 * b

    # ---------- 配置组装 ----------
    def _num(self, s, cast):
        s = str(s).strip()
        if not s:
            return None
        try:
            return cast(s)
        except ValueError:
            return None

    def _overrides(self):
        """从界面变量收集覆盖项（空值不覆盖，交给默认配置）。"""
        resize_mode = _RESIZE_MODE_MAP.get(self.v["resize_mode"].get(), "none")
        rw = self._num(self.v["resize_w"].get(), int)        # "最长边"模式下宽字段即 max_side
        o = {
            "output_format": self.v["output_format"].get(),
            "quality": self.v["quality"].get(),
            "perceptual": self.v["perceptual"].get(),
            "perceptual_min_ssim": self.v["perceptual_min_ssim"].get(),
            "lossless": self.v["lossless"].get(),
            "target_kb": self._num(self.v["target_kb"].get(), int),
            "resize_mode": resize_mode,
            "resize_w": rw if resize_mode != "max_side" else None,
            "max_side": rw if resize_mode == "max_side" else None,
            "resize_h": self._num(self.v["resize_h"].get(), int),
            "resize_percent": self._num(self.v["resize_percent"].get(), float),
            "resize_allow_upscale": self.v["resize_allow_upscale"].get(),
            "output_name": self.v["output_name"].get().strip() or None,
            "rename_seq_pad": self.v["rename_seq_pad"].get(),
            "watermark": self.v["watermark"].get(),
            "wm_text": self.v["wm_text"].get().strip() or None,
            "wm_image": self.v["wm_image"].get().strip() or None,
            "wm_position": self.v["wm_position"].get(),
            "wm_opacity": self.v["wm_opacity"].get(),
            "wm_color": self.v["wm_color"].get().strip() or "#FFFFFF",
            "wm_font_size": self.v["wm_font_size"].get(),
            "wm_scale": self.v["wm_scale"].get(),
            "wm_tile_density": self.v["wm_tile_density"].get(),
            "wm_rotate": self.v["wm_rotate"].get(),
            "strip_metadata": self.v["strip_metadata"].get(),
            "skip_if_larger": self.v["skip_if_larger"].get(),
            "skip_existing": self.v["skip_existing"].get(),
            "make_text": self.v["make_text"].get(),
            "out_dir": self.v["out_dir"].get().strip() or None,
            "dry_run": self.v["dry_run"].get(),
            "report_path": self.v["report_path"].get().strip() or None,
            "progress": False,                    # GUI 自己显示进度
        }
        return {k: v for k, v in o.items() if v is not None}

    # ---------- 预览 ----------
    def _selected_image(self):
        """当前选中的图片路径；无选中则取第一张可处理的。"""
        sel = self.lst.curselection()
        if sel:
            p = self.files[sel[0]] if sel[0] < len(self.files) else None
            if p and os.path.isfile(p):
                return p
        for p in self.files:
            if os.path.isfile(p) and p.lower().endswith(_EXTS):
                return p
            if os.path.isdir(p):
                for n in sorted(os.listdir(p)):
                    if n.lower().endswith(_EXTS):
                        return os.path.join(p, n)
        return None

    def _on_select(self, _event=None):
        """点选列表项 → 切换预览图。"""
        sel = self.lst.curselection()
        if sel and sel[0] < len(self.files):
            self._sel_path = self.files[sel[0]]
        self._refresh_preview()

    def _fit_to_canvas(self, img, canvas):
        cw = max(canvas.winfo_width(), 240)
        ch = max(canvas.winfo_height(), 180)
        img.thumbnail((cw - 8, ch - 8), _resample())
        return img, cw, ch

    def _show_on(self, canvas, img, hold_attr, caption=None):
        img, cw, ch = self._fit_to_canvas(img, canvas)
        setattr(self, hold_attr, ImageTk.PhotoImage(img))
        canvas.delete("all")
        canvas.create_image(cw // 2, ch // 2, image=getattr(self, hold_attr))
        if caption:
            canvas.create_text(8, 8, anchor="nw", text=caption, fill="#ffd060")

    def _blank(self, canvas, msg):
        canvas.delete("all")
        canvas.create_text(max(canvas.winfo_width(), 240) // 2,
                           max(canvas.winfo_height(), 180) // 2,
                           text=msg, fill="#aaa")

    def preview_image(self, path, cfg):
        """跑流水线（转正→改尺寸→水印→编码→解码）返回预览图，反映真实压缩画质。
        加速：编码前等比缩到 _PREVIEW_MAX_SIDE 内（AVIF/JXL 等慢编码器快数倍，
        水印比例保持一致）；无损格式(PNG/lossless)像素无损失，直接返回水印后图、跳过编码往返。"""
        cfg = _enforce_community(cfg)   # 默认:预览也不显示 Logo/旋转/平铺密度效果
        with Image.open(path) as im:
            fmt_cfg = str(cfg["output_format"]).upper()
            if fmt_cfg == "AUTO":
                probe = ImageOps.exif_transpose(im) if cfg.get("auto_orient", True) else im
                fmt, lossless = resolve_auto_format(probe, cfg)
                cfg = dict(cfg); cfg["lossless"] = lossless
            else:
                fmt = fmt_cfg
                lossless = bool(cfg.get("lossless")) and fmt in _LOSSLESS_FORMATS
            img = _prepare(im, cfg, fmt)
            # 预览降采样：等比缩到最长边上限内，水印随后按同比例叠加
            w, h = img.size
            m = max(w, h)
            if m > _PREVIEW_MAX_SIDE:
                s = _PREVIEW_MAX_SIDE / m
                img = img.resize((max(1, int(w * s)), max(1, int(h * s))), _resample())
            img = apply_watermark(img, cfg)
            if lossless or fmt == "PNG":
                return img.convert("RGB")        # 无损：编码往返无像素差，跳过省时
            meta = collect_meta(img, cfg, fmt)
            data = _encode(img, fmt, cfg.get("quality", 75), cfg, meta)
            return Image.open(io.BytesIO(data)).convert("RGB")

    def _on_ssim_change(self, val):
        """感知阈值滑块拖动：更新数值标签 + 防抖刷新预览。"""
        self._ssim_label.config(text=f"{float(val):.3f}")
        self._refresh_preview()

    def _refresh_preview(self):
        """防抖触发预览：合并 150ms 内的连续改动，避免调参时频繁重算卡顿。"""
        if self._preview_after:
            self.root.after_cancel(self._preview_after)
        self._preview_after = self.root.after(150, self._dispatch_preview)

    def _dispatch_preview(self):
        self._preview_after = None
        if self._preview_busy:
            # 上一次预览还在跑：标记待重跑，等它完成后再用最新参数算一次
            self._preview_pending = True
            return
        self._run_preview()

    def _run_preview(self):
        sample = self._sel_path or self._selected_image()
        if not sample:
            self._blank(self.canvas_orig, "添加图片后可预览")
            self._blank(self.canvas_proc, "添加图片后可预览")
            return
        self._preview_busy = True
        self._preview_pending = False
        cfg = load_config()
        cfg.update(self._overrides())
        path, fmt_label = sample, cfg["output_format"]

        def worker():
            try:
                with Image.open(path) as im:
                    orig = (ImageOps.exif_transpose(im) if cfg.get("auto_orient", True) else im).convert("RGB")
                proc = self.preview_image(path, dict(cfg))
                self._pq.put((orig, proc, fmt_label, None))
            except Exception as e:
                self._pq.put((None, None, None, str(e)))

        threading.Thread(target=worker, daemon=True).start()

    def _poll_preview(self):
        """常驻轮询：把预览线程算好的图取回主线程显示（Tk 控件只能在主线程操作）。"""
        try:
            orig, proc, fmt_label, err = self._pq.get_nowait()
            self._preview_busy = False
            if err:
                self._blank(self.canvas_proc, f"预览失败：{err}")
            else:
                self._show_on(self.canvas_orig, orig, "_orig_img",
                              f"{orig.size[0]}×{orig.size[1]}")
                self._show_on(self.canvas_proc, proc, "_proc_img",
                              f"{proc.size[0]}×{proc.size[1]}  {fmt_label}")
            if self._preview_pending:
                self._run_preview()
        except queue.Empty:
            pass
        self.root.after(60, self._poll_preview)

    # ---------- 运行 ----------
    def _log(self, msg):
        self.log.config(state="normal")
        self.log.insert("end", msg + "\n")
        self.log.see("end")
        self.log.config(state="disabled")

    def _run(self):
        if self.running:
            return
        if not self.files:
            messagebox.showwarning("提示", "请先添加图片或文件夹")
            return
        self.running = True
        self.btn_run.config(state="disabled")
        self.btn_stop.config(state="normal")
        self.pbar.config(value=0, maximum=100)
        self.log.config(state="normal")
        self.log.delete("1.0", "end")
        self.log.config(state="disabled")
        overrides = self._overrides()
        self._save_settings()
        inputs = list(self.files)
        self._cancel_event = threading.Event()
        self._log("开始处理…" + ("（预演，不写盘）" if overrides.get("dry_run") else ""))

        def worker():
            def on_prog(i, total, r):
                self.q.put(("prog", i, total, r))
            try:
                results = compress(inputs, verbose=False, on_progress=on_prog,
                                   recursive=False, cancel_event=self._cancel_event,
                                   **overrides)
                if self._cancel_event.is_set():
                    self.q.put(("cancelled", results))
                else:
                    self.q.put(("done", results))
            except Exception as e:
                self.q.put(("error", str(e)))

        threading.Thread(target=worker, daemon=True).start()
        self.root.after(80, self._poll)

    def _cancel(self):
        """用户点“停止”：置取消标志，让后台 compress 尽快结束并返回部分结果。"""
        if self._cancel_event is not None and not self._cancel_event.is_set():
            self._cancel_event.set()
            self.btn_stop.config(state="disabled")
            self._log("⏹ 正在停止…（等当前图片处理完）")

    def _poll(self):
        try:
            while True:
                item = self.q.get_nowait()
                kind = item[0]
                if kind == "prog":
                    _, i, total, r = item
                    self.pbar.config(maximum=total, value=i)
                    self._log(self._fmt(i, total, r))
                elif kind == "done":
                    self._finish(item[1])
                    return
                elif kind == "cancelled":
                    n = len(item[1])
                    self._log(f"⏹ 已停止，本次共处理 {n} 张")
                    self._done_state()
                    return
                elif kind == "error":
                    self._log(f"❌ 出错：{item[1]}")
                    self._done_state()
                    return
        except queue.Empty:
            pass
        if self.running:
            self.root.after(80, self._poll)

    def _fmt(self, i, total, r):
        name = os.path.basename(r.get("input", "?"))
        if "error" in r:
            return f"[{i}/{total}] ❌ {name} {r['error']}"
        if r.get("skipped") == "exists":
            return f"[{i}/{total}] ⏭ {name} 已存在，跳过"
        if r.get("skipped") == "larger":
            return f"[{i}/{total}] ⏭ {name} 压后更大，保留原图"
        return (f"[{i}/{total}] ✅ {name} → {os.path.basename(r['out_path'])} "
                f"（{r['orig_kb']:.0f}→{r['final_kb']:.0f}KB, 省{r['ratio']:.0f}%）")

    def _finish(self, results):
        written = [r for r in results if "error" not in r and not r.get("skipped")]
        skipped = [r for r in results if "error" not in r and r.get("skipped")]
        failed = [r for r in results if "error" in r]
        if written:
            to = sum(r["orig_kb"] for r in written)
            tf = sum(r["final_kb"] for r in written)
            ratio = (1 - tf / to) * 100 if to else 0
            self._log(f"— 完成：写出 {len(written)}，跳过 {len(skipped)}，失败 {len(failed)}")
            self._log(f"— 总体积 {to/1024:.2f}→{tf/1024:.2f} MB（总省 {ratio:.1f}%）")
        else:
            self._log(f"— 完成：写出 0，跳过 {len(skipped)}，失败 {len(failed)}")
        self._done_state()

    def _done_state(self):
        self.running = False
        self._cancel_event = None
        self.btn_run.config(state="normal")
        self.btn_stop.config(state="disabled")


def main():
    global _DND
    if _DND:
        try:
            root = TkinterDnD.Tk()
        except Exception as e:
            # 原生 tkdnd 库缺失/损坏时 TkinterDnD.Tk() 会抛 TclError;降级为普通窗口
            # (拖拽不可用,但仍能用按钮添加文件),避免启动即崩且无恢复路径
            print(f"⚠️ 拖拽支持初始化失败（{e}），改用普通窗口；仍可用按钮添加文件。",
                  file=sys.stderr)
            _DND = False
            root = tk.Tk()
    else:
        root = tk.Tk()
    ImgcGUI(root)
    root.mainloop()


if __name__ == "__main__":
    # exe 打包（PyInstaller）下多进程必需：spawn 子进程会重新执行入口，需此守卫路由到 worker
    import multiprocessing
    multiprocessing.freeze_support()
    main()
