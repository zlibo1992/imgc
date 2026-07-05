# -*- coding: utf-8 -*-
"""配置加载：默认值 < 配置文件(config.py) < 传参覆盖。"""
import ast
import os

from .constants import DEFAULT_CONFIG, DEFAULT_CONFIG_PATH, PRESETS, WM_POSITIONS
from .presets import resolve_preset

# 配置文件体积上限：防恶意超大配置耗内存（正常 config.py 不足 10KB）
_MAX_CONFIG_BYTES = 1_000_000

# 校验用的枚举集合
_FORMATS = {"AUTO", "JPEG", "WEBP", "AVIF", "JXL", "PNG"}
_RESIZE_MODES = {"none", "max_side", "percent", "exact", "fit"}
_SUBSAMPLING = {"4:2:0", "4:2:2", "4:4:4"}


def _safe_parse_config(path):
    """安全解析配置文件：仅允许顶层 `NAME = 字面量` 赋值。

    用 ast 解析后逐条审视，值经 ast.literal_eval 求值（仅接受数字/字符串/
    布尔/None/列表/元组/字典等字面量），拒绝 import / def / 函数调用 /
    循环 / 推导式等任意代码——杜绝配置文件的代码执行风险。

    模块文档字符串（顶层字符串表达式）会被忽略；其余非赋值语句一律报错，
    便于使用者发现配置写法不被支持。
    """
    with open(path, "r", encoding="utf-8") as f:
        src = f.read()
    src_bytes = len(src.encode("utf-8"))
    if src_bytes > _MAX_CONFIG_BYTES:
        raise ValueError(f"{path}: 配置文件过大（{src_bytes} 字节，上限 {_MAX_CONFIG_BYTES}），拒绝加载")
    tree = ast.parse(src, filename=path)
    ns = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            if len(node.targets) != 1 or not isinstance(node.targets[0], ast.Name):
                raise ValueError(f"{path}: 仅支持简单赋值 `name = 值`，"
                                 f"不支持元组解包等多目标赋值")
            ns[node.targets[0].id] = ast.literal_eval(node.value)
        elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            continue                       # 模块/分段文档字符串，忽略
        else:
            raise ValueError(f"{path}: 配置文件不允许 `{type(node).__name__}` 语句"
                             f"（仅支持顶层字面量赋值，不能 import/def/调用）")
    return ns


def _validate_config(cfg):
    """校验配置值域：非法值 raise ValueError（带字段名/当前值/期望）。

    None 跳过（可选字段未设）。argparse 的 type=int/float 已挡类型错误，
    本层兜底 config.py 手写越界与 CLI 范围越界，尽早暴露问题而非运行时出怪现象。
    """
    def err(key, val, msg):
        raise ValueError(f"配置项 {key} 非法：{val!r}，{msg}")

    # 整数范围：字段 -> (下限, 上限, 提示)；None 表示该侧不限
    int_ranges = {
        "quality": (1, 100, "应为 1-100"),
        "wm_rotate": (-90, 90, "应为 -90~90"),
        "workers": (0, None, "应 >= 0"),
        "rename_seq_pad": (0, None, "应 >= 0"),
        "rename_seq_start": (None, None, "应为整数"),
        "webp_method": (0, 6, "应为 0-6"),
    }
    for k, (lo, hi, msg) in int_ranges.items():
        v = cfg.get(k)
        if v is None:
            continue
        if isinstance(v, bool) or not isinstance(v, int):
            err(k, v, "应为整数")
        if lo is not None and v < lo:
            err(k, v, msg)
        if hi is not None and v > hi:
            err(k, v, msg)

    # 浮点范围（int 也接受，合法的数值即可）
    float_ranges = {
        "perceptual_min_ssim": (0.0, 1.0, "应为 0-1"),
        "wm_opacity": (0.0, 1.0, "应为 0-1"),
        "wm_margin": (0.0, 1.0, "应为 0-1"),
    }
    for k, (lo, hi, msg) in float_ranges.items():
        v = cfg.get(k)
        if v is None:
            continue
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            err(k, v, "应为数值")
        if v < lo or v > hi:
            err(k, v, msg)

    # 正数值（>0）
    for k in ("wm_font_size", "wm_scale", "wm_tile_density", "resize_percent",
              "resize_w", "resize_h", "max_side", "target_kb"):
        v = cfg.get(k)
        if v is None:
            continue
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            err(k, v, "应为正数")
        if v <= 0:
            err(k, v, "应 > 0")

    # 枚举
    enums = {
        "output_format": (_FORMATS, "应为 AUTO/JPEG/WEBP/AVIF/JXL/PNG"),
        "resize_mode": (_RESIZE_MODES, "应为 none/max_side/percent/exact/fit"),
        "wm_position": (set(WM_POSITIONS), "应为九宫格(nw/n/.../se)或 tile"),
        "jpg_subsampling": (_SUBSAMPLING, "应为 4:2:0/4:2:2/4:4:4"),
    }
    for k, (valid, msg) in enums.items():
        v = cfg.get(k)
        if v is None:
            continue
        if v not in valid:
            err(k, v, msg)

    # 布尔
    for k in ("lossless", "perceptual", "mozjpeg", "dry_run", "watermark",
              "auto_orient", "strip_metadata", "skip_if_larger", "skip_existing",
              "progress", "jpg_optimize", "jpg_progressive", "recursive",
              "resize_allow_upscale", "make_text"):
        v = cfg.get(k)
        if v is None:
            continue
        if not isinstance(v, bool):
            err(k, v, "应为布尔")

    # 字符串
    for k in ("wm_text", "wm_image", "wm_font", "wm_color", "out_dir",
              "output_name", "report_path"):
        v = cfg.get(k)
        if v is None:
            continue
        if not isinstance(v, str):
            err(k, v, "应为字符串")


def load_config(config_path=None, preset=None, preset_file=None, **overrides):
    """
    读取配置：默认值 < 配置文件(config.py) < 预设(preset) < 函数传参(overrides)。
    config_path 为 None 时用根目录 config.py；文件不存在则只用默认值。
    preset 为内置 photo/web/screenshot 之一，或用户自定义预设名（见 presets.py）：
    其值覆盖 config.py（--preset 是"切换到这套参数"的明确意图），但仍低于显式传参。
    preset_file 指定自定义预设文件路径（默认用户配置目录 imgc_presets.json）。

    配置文件用 AST 安全解析（仅字面量赋值，不执行任意代码），
    因此加载第三方配置文件无 RCE 风险。合并完成后做值域校验，非法值报错。
    """
    cfg = dict(DEFAULT_CONFIG)
    path = config_path or DEFAULT_CONFIG_PATH
    if os.path.isfile(path):
        ns = _safe_parse_config(path)
        # 只取已知配置项，忽略文档字符串等
        cfg.update({k: ns[k] for k in DEFAULT_CONFIG if k in ns})
    # 预设覆盖 config.py（--preset 是切换参数集的明确意图），但低于显式传参
    if preset:
        found = resolve_preset(preset, preset_file)
        if found is None:
            raise ValueError(f"未知预设：{preset}（内置 {'/'.join(PRESETS)} 或自定义预设）")
        cfg.update(found)
    # 只覆盖非 None 的传参
    cfg.update({k: v for k, v in overrides.items() if v is not None})
    _validate_config(cfg)
    return cfg
