# -*- coding: utf-8 -*-
"""单张压缩、文件收集、并行 worker。"""
import base64
import datetime
import os
import shutil
import sys

from PIL import Image, ImageOps

from .config import load_config
from .constants import _FORMAT_EXT, _LOSSLESS_FORMATS, _enforce_community
from .encode import (_encode, _encode_animated, _encode_to_target, _prepare,
                     available_formats, collect_meta, resolve_auto_format)
from .perceptual import encode_perceptual
from .watermark import apply_watermark


class _SafeDict(dict):
    """format_map 用：模板里写了不认识的占位符时原样保留，不抛异常。"""
    def __missing__(self, key):
        return "{%s}" % key


# 文件名非法字符（含路径分隔符 / \）：清成下划线，防 out_name / 模板注入 ../ 路径遍历
_ILLEGAL_NAME_CHARS = '<>:"/\\|?*'


_WIN_RESERVED = frozenset({'CON', 'PRN', 'AUX', 'NUL'}
                          | {f'COM{i}' for i in range(1, 10)}
                          | {f'LPT{i}' for i in range(1, 10)})


def _sanitize_stem(stem, fallback):
    """清理文件名非法字符（含路径分隔符，防路径遍历）。空串或清理后为空则用 fallback。"""
    for ch in _ILLEGAL_NAME_CHARS:
        stem = stem.replace(ch, "_")
    stem = stem.rstrip('. ').strip()            # Windows 写盘会 trim 末尾点号/空白，主动清掉避免不一致
    if stem.upper() in _WIN_RESERVED:
        stem += '_'                            # CON → CON_，避开保留名
    return stem or fallback


def build_out_stem(template, orig_name, seq, pad, parent, now=None):
    """按命名模板生成输出文件名（不含扩展名）。
    占位符：{name} 原名 / {seq} 序号 / {date} 日期 / {time} 时间 / {parent} 父目录名。
    """
    now = now or datetime.datetime.now()
    seq_str = str(seq).zfill(int(pad)) if pad else str(seq)
    fields = _SafeDict(name=orig_name, seq=seq_str,
                       date=now.strftime("%Y%m%d"), time=now.strftime("%H%M%S"),
                       parent=parent)
    stem = template.format_map(fields)
    return _sanitize_stem(stem, orig_name)


def _result_skipped(img_path, out_path, orig_bytes, reason):
    """构造"跳过"结果：未写出新文件（larger）或复用已存在文件（exists）。"""
    orig_kb = orig_bytes / 1024
    return {
        "input": img_path,
        "out_path": out_path,
        "txt_path": None,
        "orig_kb": orig_kb,
        "final_kb": orig_kb,
        "ratio": 0.0,
        "final_size": None,
        "format": None,
        "quality": None,
        "ssim": None,
        "skipped": reason,
        "animated": False,
    }


# ===================== 单张处理（函数 API） =====================
def compress_image(img_path, out_dir=None, config=None, config_path=None, out_name=None,
                   preset=None, **overrides):
    """
    压缩单张图片，返回结果 dict：
      {input, out_path, txt_path, orig_kb, final_kb, ratio, final_size, format, skipped}
    skipped 为 None 表示正常写出；"exists"=输出已存在被跳过；"larger"=压后更大保留原图。
    out_name：已解析好的输出文件名（不含扩展名），批量并行时由主进程预分配；
              为 None 时按 cfg['output_name'] 模板生成，无模板则用 {原名}_compressed。
    preset：photo/web/screenshot 预设（仅 config 未传入时生效）；优先级低于 overrides。
    参数覆盖优先级：默认值 < 配置文件 < 预设 < overrides 关键字（config 传入时预设不生效）。
      compress_image("图.png", target_kb=200, max_side=1920, output_format="WEBP")
    """
    cfg = dict(config) if config is not None else load_config(config_path, preset=preset)
    cfg.update({k: v for k, v in overrides.items() if v is not None})
    if out_dir is not None:
        cfg["out_dir"] = out_dir

    cfg = _enforce_community(cfg)   # 单图 API 也走压缩层强制,与 compress() 一致(2.2)

    fmt_cfg = str(cfg["output_format"]).upper()
    if fmt_cfg != "AUTO" and fmt_cfg not in _FORMAT_EXT:
        raise ValueError(f"output_format 只能是 AUTO/{'/'.join(_FORMAT_EXT)}，收到：{cfg['output_format']}")

    out = cfg["out_dir"] or os.path.dirname(os.path.abspath(img_path))
    os.makedirs(out, exist_ok=True)
    stem = os.path.splitext(os.path.basename(img_path))[0]
    orig_bytes = os.path.getsize(img_path)

    # 解析输出文件名（不含扩展名）：优先用预分配的 out_name，其次按模板，最后 {原名}_compressed
    # out_name 同样过 _sanitize_stem：库 API 直接传 out_name='../x' 也会被清成 ___x，防路径遍历
    if out_name:
        out_stem = _sanitize_stem(out_name, stem)
    elif cfg.get("output_name"):
        parent = os.path.basename(os.path.dirname(os.path.abspath(img_path)))
        out_stem = build_out_stem(cfg["output_name"], stem,
                                  cfg.get("rename_seq_start", 1) or 1,
                                  cfg.get("rename_seq_pad", 0) or 0, parent)
    else:
        out_stem = f"{stem}_compressed"

    # 非 AUTO：打开前即可确定输出名，可提前跳过已存在的输出（省去打开/编码）
    if fmt_cfg != "AUTO":
        fmt = fmt_cfg
        lossless = bool(cfg.get("lossless"))
        if lossless and fmt not in _LOSSLESS_FORMATS:
            raise ValueError(f"lossless=True 仅支持 {'/'.join(_LOSSLESS_FORMATS)}，当前格式为 {fmt}")
        out_path = os.path.join(out, f"{out_stem}{_FORMAT_EXT[fmt]}")
        if cfg.get("skip_existing") and os.path.exists(out_path):
            return _result_skipped(img_path, out_path, orig_bytes, "exists")

    # 打开 → （AUTO 时先按内容定格式）→ 准备（转正/缩放）→ 编码
    animated = False
    fmt = fmt_cfg  # 兜底:except KeyError 处理器引用 fmt,AUTO 模式下解析前抛错需有值
    try:
        with Image.open(img_path) as im:
            animated = bool(getattr(im, "is_animated", False))
            n_frames = getattr(im, "n_frames", 1) if animated else 1
            if fmt_cfg == "AUTO":
                probe = ImageOps.exif_transpose(im) if cfg["auto_orient"] else im
                try:
                    fmt, lossless = resolve_auto_format(probe, cfg)
                finally:
                    if probe is not im:             # exif_transpose 副本用完即关;im 仍由 with 管理
                        probe.close()
                cfg["lossless"] = lossless           # 让下游 _encode 走对应有损/无损分支
                out_path = os.path.join(out, f"{out_stem}{_FORMAT_EXT[fmt]}")
                if cfg.get("skip_existing") and os.path.exists(out_path):
                    return _result_skipped(img_path, out_path, orig_bytes, "exists")

            meta = None
            used_q = cfg["quality"]
            used_ssim = None
            if animated and fmt == "WEBP":
                # 动图保帧：逐帧处理 → animated WEBP。感知/目标体积不适用，退回固定质量。
                if cfg.get("perceptual") or cfg.get("target_kb"):
                    print("⚠️  动图保帧不适用感知目标/目标体积模式，已退回固定质量",
                          file=sys.stderr)
                data, final_size = _encode_animated(im, fmt, cfg)
                used_q = None
                print(f"🎞  动图 {os.path.basename(img_path)} 共 {n_frames} 帧 "
                      f"→ 保帧为 animated {fmt}", file=sys.stderr)
            else:
                if animated:
                    # 输出格式不支持动图保帧（JPEG/AVIF/JXL/PNG）→ 仅保留首帧并告警
                    print(f"⚠️  动图 {os.path.basename(img_path)} 共 {n_frames} 帧，"
                          f"输出格式 {fmt} 不支持动图保帧，仅保留首帧（动效将丢失）",
                          file=sys.stderr)
                img = _prepare(im, cfg, fmt)
                img = apply_watermark(img, cfg)      # 改尺寸后、编码前叠加水印（若启用）
                meta = collect_meta(img, cfg, fmt)
                if lossless:
                    data = _encode(img, fmt, cfg["quality"], cfg, meta)   # 无损：忽略 quality/target_kb
                    final_size = img.size
                    used_q = None
                elif cfg["target_kb"]:
                    data, final_size = _encode_to_target(img, fmt, cfg, int(cfg["target_kb"] * 1024), meta)
                    used_q = None
                elif cfg.get("perceptual") and fmt != "PNG":
                    # 感知目标：搜出"看不出差别"的最低质量。无 SSIM 后端时回退固定质量。
                    res = encode_perceptual(img, fmt, cfg, meta, _encode)
                    if res is None:
                        data = _encode(img, fmt, cfg["quality"], cfg, meta)
                    else:
                        data, used_q, used_ssim = res
                    final_size = img.size
                else:
                    data = _encode(img, fmt, cfg["quality"], cfg, meta)
                    final_size = img.size
    except KeyError:
        # 仅当该格式编码器确未安装时提示装插件；其余 KeyError（如 cfg 缺键、AUTO 未解析到格式）原样抛出，
        # 避免把真实 bug 误报成"编码器不可用"。
        if fmt not in available_formats() and fmt != "AUTO":
            raise RuntimeError(f"{fmt} 编码器不可用，请先安装对应插件"
                               f"（AVIF: pillow-avif-plugin；JXL: pillow-jxl-plugin）") from None
        raise

    # 压后更大 → 保留原图。启用了重命名模板时,把原图按新名复制到输出路径(用原图扩展名,
    # 因为内容是原图),保证输出集完整——否则跳过的文件会从重命名结果里消失。未重命名时
    # 不复制(原图就在原地,无需 _compressed 重复)。
    if cfg.get("skip_if_larger") and len(data) >= orig_bytes:
        if cfg.get("output_name"):
            orig_ext = os.path.splitext(img_path)[1]
            skip_path = os.path.join(out, f"{out_stem}{orig_ext}")
            if not cfg.get("dry_run"):
                shutil.copyfile(img_path, skip_path)
            return _result_skipped(img_path, skip_path, orig_bytes, "larger")
        return _result_skipped(img_path, None, orig_bytes, "larger")

    # 写文件（最终压缩结果）。dry_run 预演模式只计算不写盘。
    dry = cfg.get("dry_run")
    if not dry:
        with open(out_path, "wb") as f:
            f.write(data)

    # 可选：把"最终压缩结果"转 Base64 文本（体积已最小，text 里也最小）
    txt_path = None
    if cfg["make_text"] and not dry:
        txt_path = os.path.join(out, f"{out_stem}.txt")
        with open(txt_path, "w", encoding="utf-8") as f:
            f.write(base64.b64encode(data).decode("utf-8"))

    orig_kb = orig_bytes / 1024
    final_kb = len(data) / 1024
    return {
        "input": img_path,
        "out_path": out_path,
        "txt_path": txt_path,
        "orig_kb": orig_kb,
        "final_kb": final_kb,
        "ratio": (1 - final_kb / orig_kb) * 100 if orig_kb else 0.0,
        "final_size": final_size,
        "format": fmt,
        "quality": used_q,
        "ssim": used_ssim,
        "skipped": None,
        "animated": animated,
    }


# ===================== 收集待处理文件 =====================
def collect_images(inputs, recursive, supported_exts):
    """把传入的文件/文件夹展开成图片文件列表。同一文件多次出现只保留一次
   （按绝对路径去重）：CLI 重复传参、或"文件夹 + 其子文件夹"重叠时避免重复压缩。"""
    exts = {e.lower() for e in supported_exts}
    files = []
    seen = set()

    def _add(p):
        ap = os.path.abspath(p)
        if ap not in seen:
            seen.add(ap)
            files.append(p)

    for item in inputs:
        if os.path.isdir(item):
            if recursive:
                for root, _, names in os.walk(item):
                    for n in names:
                        if os.path.splitext(n)[1].lower() in exts:
                            _add(os.path.join(root, n))
            else:
                for n in os.listdir(item):
                    p = os.path.join(item, n)
                    if os.path.isfile(p) and os.path.splitext(n)[1].lower() in exts:
                        _add(p)
        elif os.path.isfile(item):
            _add(item)
        else:
            print(f"⚠️  跳过：找不到 {item}", file=sys.stderr)
    return files


# ===================== 并行 worker（模块级，供进程池 pickle） =====================
def _run_one(task):
    """在子进程中压缩一张图，异常包成结果 dict 而不中断整体。"""
    img_path, cfg, out_name = task
    try:
        return compress_image(img_path, config=cfg, out_name=out_name)
    except Exception as e:
        # 带上异常类型名，便于在批量报告里区分 UnidentifiedImageError / ValueError 等
        return {"input": img_path, "error": f"{type(e).__name__}: {e}"}
