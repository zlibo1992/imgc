# -*- coding: utf-8 -*-
"""批量压缩：自动并行 + 进度条 + 汇总。"""
import concurrent.futures as _cf
import datetime
import os
import sys
import time

from .constants import _enforce_community
from .config import load_config
from .core import _run_one, build_out_stem, collect_images
from .jpeg_opt import mozjpeg_backend
from .perceptual import ssim_backend


# ===================== 轻量进度条（无第三方依赖） =====================
class _ProgressBar:
    def __init__(self, total, width=30):
        self.total = total
        self.width = width
        self.n = 0

    def update(self, n=1):
        self.n += n
        frac = self.n / self.total if self.total else 1.0
        filled = int(self.width * frac)
        bar = "█" * filled + "░" * (self.width - filled)
        print(f"\r  [{bar}] {self.n}/{self.total} ({frac*100:3.0f}%)",
              end="", file=sys.stderr, flush=True)

    def note(self, msg):
        """在进度条上方打印一行（失败/跳过提示），随后进度条会重绘。"""
        print(f"\r{' ' * (self.width + 24)}\r{msg}", file=sys.stderr)

    def close(self):
        print("", file=sys.stderr)


def _print_result(i, total, r, verbose):
    if not verbose:
        return
    name = os.path.basename(r["input"])
    if "error" in r:
        print(f"[{i}/{total}] ❌ {name} 处理失败：{r['error']}")
    elif r.get("skipped") == "exists":
        print(f"[{i}/{total}] ⏭  {name} 输出已存在，跳过")
    elif r.get("skipped") == "larger":
        msg = f"[{i}/{total}] ⏭  {name} 压后更大，保留原图"
        if r.get("out_path"):
            msg += "（已按新名复制到输出目录）"
        print(msg)
    else:
        w, h = r["final_size"]
        print(f"[{i}/{total}] ✅ {name}  →  {os.path.basename(r['out_path'])}")
        extra = ""
        if r.get("ssim") is not None:
            extra = f", q{r['quality']}, SSIM {r['ssim']:.3f}"
        print(f"        {r['orig_kb']:.1f} KB → {r['final_kb']:.1f} KB"
              f"（省 {r['ratio']:.1f}%, {r['format']}, {w}×{h}{extra}）")


def _brief_note(r):
    """进度条模式下，失败/跳过时打印的一行简短说明。"""
    name = os.path.basename(r["input"])
    if "error" in r:
        return f"  ❌ {name} 处理失败：{r['error']}"
    if r.get("skipped") == "exists":
        return f"  ⏭  {name} 输出已存在，跳过"
    if r.get("skipped") == "larger":
        note = f"  ⏭  {name} 压后更大，保留原图"
        if r.get("out_path"):
            note += "（已按新名复制到输出目录）"
        return note
    return None


def _fmt_size(kb):
    """KB 数值 → 人类可读（KB/MB 自适应）。"""
    return f"{kb/1024:.2f} MB" if kb >= 1024 else f"{kb:.1f} KB"


def _summarize(results, elapsed, dry_run=False):
    """把批量结果统计成结构化 dict，供终端报告与 Markdown 报告共用。

    written=正常写出 / skipped=跳过(larger|exists) / failed=出错；
    仅 written 非空时才算总量/比例/最佳最差/按格式。
    """
    written = [r for r in results if "error" not in r and not r.get("skipped")]
    skipped = [r for r in results if "error" not in r and r.get("skipped")]
    failed = [r for r in results if "error" in r]
    s = {
        "dry_run": dry_run,
        "total": len(results),
        "written": len(written),
        "skipped": len(skipped),
        "failed": len(failed),
        "elapsed": elapsed,
        "skipped_larger": sum(1 for r in skipped if r.get("skipped") == "larger"),
        "skipped_exists": sum(1 for r in skipped if r.get("skipped") == "exists"),
    }
    if written:
        total_orig = sum(r["orig_kb"] for r in written)
        total_final = sum(r["final_kb"] for r in written)
        s["total_orig"] = total_orig
        s["total_final"] = total_final
        s["ratio"] = (1 - total_final / total_orig) * 100 if total_orig else 0
        s["avg"] = sum(r["ratio"] for r in written) / len(written)
        s["best"] = max(written, key=lambda r: r["ratio"])
        s["worst"] = min(written, key=lambda r: r["ratio"])
        by_fmt = {}
        for r in written:
            g = by_fmt.setdefault(r["format"], [0, 0.0])
            g[0] += 1
            g[1] += r["ratio"]
        s["by_fmt"] = {f: (c, tot / c) for f, (c, tot) in by_fmt.items()}
    return s


def _print_report(results, elapsed, dry_run=False):
    """打印批处理压缩报告：总量 / 均省 / 最佳最差 / 按格式 / 耗时。
    dry_run=True 时改为"预演报告"，用词换成"将写出/将省"，并标注未写盘。"""
    s = _summarize(results, elapsed, dry_run)
    verb = "将写出" if dry_run else "写出"
    print("\n" + "═" * 42)
    print("  预演报告（dry-run，未写任何文件）" if dry_run else "  压缩报告")
    print("─" * 42)
    line = f"  处理 {s['total']} 张：{verb} {s['written']}"
    if s["skipped"]:
        line += f"，跳过 {s['skipped']}"
    if s["failed"]:
        line += f"，失败 {s['failed']}"
    print(line)

    if "total_orig" in s:
        head = "预计总体积" if dry_run else "总体积"
        print(f"  {head}：{_fmt_size(s['total_orig'])} → {_fmt_size(s['total_final'])}"
              f"（总省 {s['ratio']:.1f}%，省下 {_fmt_size(s['total_orig'] - s['total_final'])}）")
        print(f"  {'预计' if dry_run else ''}平均单张省：{s['avg']:.1f}%")

        best = s["best"]
        worst = s["worst"]
        print(f"  最佳：{os.path.basename(best['input'])} 省 {best['ratio']:.1f}%")
        if worst is not best:
            print(f"  最差：{os.path.basename(worst['input'])} 省 {worst['ratio']:.1f}%")

        # 按输出格式分组统计
        parts = [f"{f}×{c}（均省 {avg:.0f}%）" for f, (c, avg) in sorted(s["by_fmt"].items())]
        print(f"  按格式：{'，'.join(parts)}")

    # 跳过原因细分
    if s["skipped"]:
        bits = []
        if s["skipped_larger"]:
            bits.append(f"压后更大保留原图 {s['skipped_larger']}")
        if s["skipped_exists"]:
            bits.append(f"输出已存在 {s['skipped_exists']}")
        print(f"  跳过明细：{'，'.join(bits)}")

    if elapsed is not None:
        print(f"  耗时：{elapsed:.1f}s")
    print("═" * 42)


def _result_row(r):
    """把单个结果 dict 扁平化为报告行（JSON/CSV 通用）。

    final_size 拆成 width/height 两列；skipped 映射成 status（ok/exists/larger/error）；
    animated 标记动图（仅处理了首帧）。
    """
    if "error" in r:
        return {
            "input": r["input"], "status": "error", "out_path": None,
            "orig_kb": None, "final_kb": None, "ratio": None,
            "format": None, "quality": None, "ssim": None,
            "width": None, "height": None, "animated": False, "error": r["error"],
        }
    w, h = r.get("final_size") or (None, None)
    return {
        "input": r["input"],
        "status": r.get("skipped") or "ok",          # ok / exists / larger
        "out_path": r.get("out_path"),
        "orig_kb": r.get("orig_kb"),
        "final_kb": r.get("final_kb"),
        "ratio": r.get("ratio"),
        "format": r.get("format"),
        "quality": r.get("quality"),
        "ssim": r.get("ssim"),
        "width": w,
        "height": h,
        "animated": bool(r.get("animated")),
        "error": None,
    }


_MD_STATUS_CN = {"ok": "成功", "exists": "跳过·已存在", "larger": "跳过·更大", "error": "失败"}


def _md_cell(v):
    """Markdown 表格单元格：转义 |、压平换行，避免破坏表格结构。"""
    return str(v).replace("|", "\\|").replace("\n", " ").replace("\r", " ")


def _render_markdown(results, rows, elapsed, dry_run):
    """把批量结果渲染成 Markdown 报告字符串（汇总段 + 明细表 + 失败明细）。

    汇总段复用 _summarize 的统计，措辞与终端报告一致；明细表每张图一行。
    """
    s = _summarize(results, elapsed, dry_run)
    verb = "将写出" if dry_run else "写出"
    title = "预演报告（dry-run，未写任何文件）" if dry_run else "压缩报告"
    out = [f"# {title}", ""]

    head_line = f"处理 {s['total']} 张：{verb} {s['written']}"
    if s["skipped"]:
        head_line += f"，跳过 {s['skipped']}"
    if s["failed"]:
        head_line += f"，失败 {s['failed']}"
    out.append(f"**{head_line}**")
    out.append("")

    if "total_orig" in s:
        head = "预计总体积" if dry_run else "总体积"
        out.append(f"- {head}：{_fmt_size(s['total_orig'])} → {_fmt_size(s['total_final'])}"
                   f"（总省 {s['ratio']:.1f}%，省下 {_fmt_size(s['total_orig'] - s['total_final'])}）")
        out.append(f"- {'预计' if dry_run else ''}平均单张省：{s['avg']:.1f}%")
        best = s["best"]
        worst = s["worst"]
        out.append(f"- 最佳：{_md_cell(os.path.basename(best['input']))} 省 {best['ratio']:.1f}%")
        if worst is not best:
            out.append(f"- 最差：{_md_cell(os.path.basename(worst['input']))} 省 {worst['ratio']:.1f}%")
        parts = [f"{f}×{c}（均省 {avg:.0f}%）" for f, (c, avg) in sorted(s["by_fmt"].items())]
        out.append(f"- 按格式：{'，'.join(parts)}")

    if s["skipped"]:
        bits = []
        if s["skipped_larger"]:
            bits.append(f"压后更大保留原图 {s['skipped_larger']}")
        if s["skipped_exists"]:
            bits.append(f"输出已存在 {s['skipped_exists']}")
        out.append(f"- 跳过明细：{'，'.join(bits)}")
    if elapsed is not None:
        out.append(f"- 耗时：{elapsed:.1f}s")
    out.append("")

    # 明细表
    out.append("## 明细")
    out.append("")
    out.append("| 文件 | 状态 | 原体积 | 压后 | 省比 | 格式 | 质量 | SSIM |")
    out.append("|------|------|--------|------|------|------|------|------|")
    for r in rows:
        name = _md_cell(os.path.basename(r["input"]))
        status = _MD_STATUS_CN.get(r["status"], r["status"])
        orig = _fmt_size(r["orig_kb"]) if r["orig_kb"] is not None else "—"
        final = _fmt_size(r["final_kb"]) if r["final_kb"] is not None else "—"
        ratio = f"{r['ratio']:.1f}%" if r["ratio"] is not None else "—"
        fmt = r["format"] or "—"
        q = str(r["quality"]) if r["quality"] is not None else "—"
        ssim = f"{r['ssim']:.3f}" if r["ssim"] is not None else "—"
        out.append(f"| {name} | {status} | {orig} | {final} | {ratio} | {fmt} | {q} | {ssim} |")

    errs = [r for r in rows if r["status"] == "error"]
    if errs:
        out.append("")
        out.append("## 失败明细")
        out.append("")
        out.append("| 文件 | 错误 |")
        out.append("|------|------|")
        for r in errs:
            out.append(f"| {_md_cell(os.path.basename(r['input']))} | {_md_cell(r['error'])} |")
    out.append("")
    return "\n".join(out)


def _write_report(results, path, elapsed=None, dry_run=False):
    """把批量结果导出为 JSON / CSV / Markdown（按文件扩展名决定格式）。

    报告是用户显式指定的产出，落到 path（含目录自动创建）；
    失败由调用方捕获，不中断主流程。elapsed/dry_run 仅 Markdown 报告用到。
    """
    rows = [_result_row(r) for r in results]
    path = os.path.abspath(path)
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    ext = os.path.splitext(path)[1].lower()
    if ext == ".csv":
        import csv
        fields = ["input", "status", "out_path", "orig_kb", "final_kb",
                  "ratio", "format", "quality", "ssim", "width", "height",
                  "animated", "error"]
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(rows)
    elif ext == ".md":
        with open(path, "w", encoding="utf-8") as f:
            f.write(_render_markdown(results, rows, elapsed, dry_run))
    else:
        import json
        with open(path, "w", encoding="utf-8") as f:
            json.dump(rows, f, ensure_ascii=False, indent=2)


def _maybe_write_report(results, cfg, verbose, elapsed=None, dry_run=False):
    """若 cfg['report_path'] 指定，把结果导出为 JSON/CSV/Markdown；失败仅告警不中断。"""
    path = cfg.get("report_path")
    if not path:
        return
    try:
        _write_report(results, path, elapsed, dry_run)
        if verbose:
            print(f"📄 报告已导出：{path}")
    except Exception as e:
        if verbose:
            print(f"⚠️  报告导出失败：{e}")


def _resolve_out_names(files, cfg):
    """为每个文件预分配输出名(不含扩展名),并在同一输出目录内解决重名。
    启用模板时按模板生成;未启用时用 {原名}_compressed。两种情况都做同目录去重
    (重名 → -1/-2…),以免同名异扩展名输入(如 photo.jpg+photo.png 都转同一格式)
    输出冲突、并行下写竞争丢数据。序号在主进程按输入顺序分配,保证并行下稳定;
    日期/时间全批统一。"""
    now = datetime.datetime.now()
    start = cfg.get("rename_seq_start", 1) or 1
    pad = cfg.get("rename_seq_pad", 0) or 0
    template = cfg.get("output_name")
    seen = {}                                   # (目录, 小写stem) -> 已用次数
    names = []
    for idx, f in enumerate(files):
        orig = os.path.splitext(os.path.basename(f))[0]
        parent = os.path.basename(os.path.dirname(os.path.abspath(f)))
        if template:
            stem = build_out_stem(template, orig, start + idx, pad, parent, now)
        else:
            stem = f"{orig}_compressed"
        out_dir = cfg.get("out_dir") or os.path.dirname(os.path.abspath(f))
        key = (out_dir, stem.lower())
        n = seen.get(key, 0)
        seen[key] = n + 1
        if n:                                   # 同目录重名 → 追加 -1/-2 …
            stem = f"{stem}-{n}"
        names.append(stem)
    return names


# ===================== 批量处理（函数 API，自动并行） =====================
def compress(inputs, config=None, config_path=None, preset=None, verbose=True, on_progress=None,
             cancel_event=None, **overrides):
    """
    批量压缩。inputs 为文件/文件夹路径列表。返回结果 dict 列表（失败项含 'error'）。
    多张图片时自动用进程池并行（受 config 的 workers 控制）。
    preset：photo/web/screenshot 预设（仅 config 未传入时生效），优先级低于 overrides。
    on_progress(i, total, result)：每压完一张回调一次（i 从 1 计），供 GUI 等刷新进度。
    cancel_event：threading.Event，被 set 时尽快停止后续任务、返回已处理的部分结果
     （已提交到进程池的 in-flight 任务无法硬中断，会自然完成后丢弃其结果）。
      compress(["a.png", "./photos"], recursive=True, target_kb=200)
    """
    if isinstance(inputs, str):
        inputs = [inputs]
    cfg = dict(config) if config is not None else load_config(config_path, preset=preset)
    cfg.update({k: v for k, v in overrides.items() if v is not None})
    cfg = _enforce_community(cfg)   # 默认:Logo/平铺密度/旋转字段从 CLI/config/API 进来也拒(2.2)

    files = collect_images(inputs, cfg["recursive"], cfg["supported_exts"])
    if not files:
        if verbose:
            print("❌ 没有找到可处理的图片")
        return []

    # 感知目标模式：在主进程里探测 SSIM 后端。缺库则告警一次并降级为固定质量，
    # 这样子进程拿到的 cfg 已是 perceptual=False，不会各自重复告警或报错。
    if cfg.get("perceptual"):
        backend = ssim_backend()
        if backend is None:
            cfg["perceptual"] = False
            if verbose:
                print("⚠️  感知目标需要 numpy（可选装 scikit-image 更准），"
                      "未检测到 → 本次退回固定质量 quality={}。\n"
                      "    安装：pip install numpy scikit-image".format(cfg["quality"]))
        elif verbose:
            print(f"🎯 感知目标模式：SSIM≥{cfg.get('perceptual_min_ssim', 0.98)} "
                  f"（后端 {backend}）")

    # mozjpeg 无损再优化：仅在启用且后端可用时提示一行；缺库则静默跳过（可选增强，不打扰）。
    if verbose and cfg.get("mozjpeg", True) and mozjpeg_backend():
        print("🗜  mozjpeg 无损再优化已启用：JPEG 输出会再压一遍（像素不变）")

    # 水印：主进程一次性检查字体，中文缺字体时告警一次（子进程不再重复告警）。
    if verbose and cfg.get("watermark") and (cfg.get("wm_text") or cfg.get("wm_image")):
        from .watermark import watermark_font_status
        _fp, missing_cjk = watermark_font_status(cfg)
        if missing_cjk:
            print("⚠️  水印文字含中文但未找到中文字体，将退回默认字体（可能显示为方块）。\n"
                  "    可指定：--wm-font C:/Windows/Fonts/msyh.ttc")
        else:
            print("🖊  水印已启用")

    if verbose and cfg.get("dry_run"):
        print("🔍 预演模式（dry-run）：只计算不写盘，不会产生任何文件")

    # 解析并行进程数：0/None=自动，1=串行，N=指定
    try:
        workers = int(cfg.get("workers") or 0)
    except (TypeError, ValueError):
        workers = 0
    parallel = workers != 1 and len(files) > 1
    total = len(files)
    # 进度条：批量(>1)且开启 progress 时启用；单张仍走逐条明细
    use_bar = bool(cfg.get("progress", True)) and total > 1 and verbose

    if verbose:
        mode = f"并行 {workers or '自动'} 进程" if parallel else "串行"
        print(f"共 {total} 张图片，开始压缩...（{mode}）\n")

    bar = _ProgressBar(total) if use_bar else None
    results = [None] * total
    out_names = _resolve_out_names(files, cfg)
    t0 = time.time()
    cancelled = False

    def _handle(i, r):
        results[i - 1] = r
        if bar:
            note = _brief_note(r)
            if note:
                bar.note(note)
            bar.update()
        else:
            _print_result(i, total, r, verbose)
        if on_progress:
            try:
                on_progress(i, total, r)
            except Exception:
                pass                              # 回调异常不影响批处理

    if parallel:
        max_workers = workers if workers > 1 else None  # None → 按 CPU 核数
        tasks = [(f, cfg, out_names[i]) for i, f in enumerate(files)]
        if cancel_event is None:
            # 无取消需求：map 保持输入顺序，行为与历史一致
            with _cf.ProcessPoolExecutor(max_workers=max_workers) as ex:
                for i, r in enumerate(ex.map(_run_one, tasks), 1):
                    _handle(i, r)
        else:
            # 可取消：submit + as_completed，每完成一张检查取消标志
            with _cf.ProcessPoolExecutor(max_workers=max_workers) as ex:
                futures = {ex.submit(_run_one, t): idx for idx, t in enumerate(tasks)}
                done = 0
                for fut in _cf.as_completed(futures):
                    idx = futures[fut]
                    r = fut.result()
                    results[idx] = r
                    done += 1                       # 完成计数（单调），用于进度/日志
                    if bar:
                        note = _brief_note(r)
                        if note:
                            bar.note(note)
                        bar.update()
                    else:
                        _print_result(done, total, r, verbose)
                    if on_progress:
                        try:
                            on_progress(done, total, r)
                        except Exception:
                            pass
                    if cancel_event.is_set():
                        cancelled = True
                        for f in futures:
                            f.cancel()             # 取消尚未启动的；in-flight 会自然完成
                        break
    else:
        for i, f in enumerate(files, 1):
            if cancel_event is not None and cancel_event.is_set():
                cancelled = True
                break
            _handle(i, _run_one((f, cfg, out_names[i - 1])))

    if bar:
        bar.close()

    if cancelled:
        # 丢弃未处理项（None），只返回已完成的；in-flight 任务的结果在 break 后无法回收
        results = [r for r in results if r is not None]
        if verbose:
            print(f"\n⏹  已取消，本次共处理 {len(results)}/{total} 张")
        _maybe_write_report(results, cfg, verbose, time.time() - t0, bool(cfg.get("dry_run")))
        return results

    elapsed = time.time() - t0
    # 汇总：批量给出完整压缩报告；单张已有逐条明细，只补一行耗时
    if verbose:
        if total > 1:
            _print_report(results, elapsed, dry_run=bool(cfg.get("dry_run")))
        else:
            tag = "（预演，未写盘）" if cfg.get("dry_run") else ""
            print(f"\n耗时：{elapsed:.1f}s{tag}")
    _maybe_write_report(results, cfg, verbose, elapsed, bool(cfg.get("dry_run")))
    return results
