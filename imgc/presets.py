# -*- coding: utf-8 -*-
"""用户自定义预设：持久化到用户配置目录，与内置 PRESETS 并存。

存储路径：%APPDATA%\\imgc_presets.json（Windows）/ ~/.imgc_presets.json（其他），
与 GUI 设置文件 imgc_gui_settings.json 同目录同风格。格式：

    {"myphoto": {"output_format": "AVIF", "quality": 70, ...}, ...}

只存用户显式设的参数（调用方传 _overrides() 结果，已去掉 None/默认值），
加载时由 load_config 按 默认值 < config.py < 预设 < 传参 链合并。
"""
import json
import os

from .constants import PRESETS

# 预设名非法字符（含路径分隔符）：防预设名注入文件名/路径
_BAD_NAME_CHARS = '<>:"/\\|?*'


def user_presets_path():
    """自定义预设文件路径（用户配置目录下，与 imgc_gui_settings.json 同风格）。"""
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, "imgc_presets.json")


def _sanitize_name(name):
    """清理预设名：去首尾空白、非法字符替成下划线；空串报错。"""
    name = (name or "").strip()
    for ch in _BAD_NAME_CHARS:
        name = name.replace(ch, "_")
    if not name:
        raise ValueError("预设名不能为空")
    return name


def load_user_presets(path=None):
    """读取自定义预设 dict；文件不存在或损坏返回 {}（不报错，容错）。"""
    path = path or user_presets_path()
    try:
        with open(path, "r", encoding="utf-8") as fp:
            data = json.load(fp)
    except (FileNotFoundError, ValueError, OSError):   # ValueError 含 JSONDecodeError + UnicodeDecodeError(非 UTF-8 文件)
        return {}
    if not isinstance(data, dict):
        return {}
    # 只保留 {str: dict} 形态的项，剔除损坏条目
    return {k: v for k, v in data.items() if isinstance(k, str) and isinstance(v, dict)}


def save_user_preset(name, params, path=None):
    """把 params 存为名为 name 的自定义预设（已存在则覆盖）。原子写回。"""
    name = _sanitize_name(name)
    if not isinstance(params, dict):
        raise ValueError("预设参数必须是 dict")
    path = path or user_presets_path()
    data = load_user_presets(path)
    data[name] = dict(params)
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fp:
        json.dump(data, fp, ensure_ascii=False, indent=2)
    os.replace(tmp, path)   # 原子替换，避免半写
    return name


def delete_user_preset(name, path=None):
    """删除一个自定义预设；返回是否曾存在。内置预设不可删（不会被删，因不在用户文件里）。"""
    name = _sanitize_name(name)
    path = path or user_presets_path()
    data = load_user_presets(path)
    if name not in data:
        return False
    del data[name]
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fp:
        json.dump(data, fp, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
    return True


def list_user_presets(path=None):
    """列出自定义预设名（排序）。"""
    return sorted(load_user_presets(path).keys())


def resolve_preset(name, preset_file=None):
    """按名查预设参数 dict：先内置 PRESETS，再自定义预设文件；找不到返回 None。"""
    if name in PRESETS:
        return dict(PRESETS[name])
    data = load_user_presets(preset_file)
    if name in data:
        return dict(data[name])
    return None
