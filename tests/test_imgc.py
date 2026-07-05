# -*- coding: utf-8 -*-
"""imgc 纯函数单元测试。

只覆盖无副作用 / 仅依赖 Pillow 的纯逻辑（命名模板、改尺寸、AUTO 格式判定、
目标体积二分、文件收集），不触碰可选插件（AVIF/JXL/HEIF）的编解码路径——
这些在装了对应插件的环境里由人工或集成测试覆盖。

运行：在 image_compress/ 目录下  pytest -q
"""
import datetime
import os

import pytest
from PIL import Image

from imgc.config import load_config
from imgc.constants import DEFAULT_CONFIG, WM_POSITIONS, WM_POSITIONS_9
from imgc.core import build_out_stem, collect_images, compress_image
from imgc.config import _safe_parse_config
from imgc.encode import (_encode_to_target, apply_resize, available_formats,
                         resolve_auto_format)


# ===================== build_out_stem：命名模板 =====================
class TestBuildOutStem:
    def test_name_and_seq_padded(self):
        assert build_out_stem("{name}_{seq}", "photo", 5, 3, "album") == "photo_005"

    def test_seq_no_pad_when_zero(self):
        assert build_out_stem("{name}_{seq}", "photo", 5, 0, "album") == "photo_5"

    def test_date_time_with_fixed_now(self):
        now = datetime.datetime(2026, 1, 2, 3, 4, 5)
        assert build_out_stem("{date}_{time}", "x", 1, 1, "p", now=now) == "20260102_030405"

    def test_parent_placeholder(self):
        assert build_out_stem("{parent}_{seq}", "x", 1, 1, "相册") == "相册_1"

    def test_unknown_placeholder_preserved(self):
        # 模板里写了不认识的占位符 → 原样保留，不抛 KeyError
        assert build_out_stem("{foo}_{name}", "img", 1, 1, "p") == "{foo}_img"

    def test_illegal_chars_sanitized(self):
        # 文件名非法字符被替换为下划线
        assert build_out_stem("a/b:c*d", "img", 1, 1, "p") == "a_b_c_d"

    def test_empty_template_falls_back_to_orig(self):
        assert build_out_stem("", "orig", 1, 1, "p") == "orig"

    def test_all_placeholders(self):
        now = datetime.datetime(2026, 7, 2, 9, 0, 0)
        out = build_out_stem("{parent}-{name}-{seq}-{date}-{time}", "img", 7, 2, "cam", now=now)
        assert out == "cam-img-07-20260702-090000"


    def test_reserved_name_suffixed(self):
        # Windows 保留名(CON/PRN/AUX/NUL/COM1-9/LPT1-9)加后缀避开,大小写不敏感
        assert build_out_stem('CON', 'img', 1, 1, 'p') == 'CON_'
        assert build_out_stem('con', 'img', 1, 1, 'p') == 'con_'
        assert build_out_stem('COM1', 'img', 1, 1, 'p') == 'COM1_'
        assert build_out_stem('LPT9', 'img', 1, 1, 'p') == 'LPT9_'
        # 非保留名不动(CONsole 不等于 CON)
        assert build_out_stem('CONsole', 'img', 1, 1, 'p') == 'CONsole'

    def test_trailing_dots_stripped(self):
        # 末尾点号/空白被清掉(Windows 写盘会 trim,主动清避免不一致)
        assert build_out_stem('photo.', 'img', 1, 1, 'p') == 'photo'
        assert build_out_stem('photo..', 'img', 1, 1, 'p') == 'photo'
        assert build_out_stem('photo . ', 'img', 1, 1, 'p') == 'photo'
        # 全是点/空白 → 回退到原名
        assert build_out_stem('...', 'orig', 1, 1, 'p') == 'orig'


# ===================== out_name 路径清理（防遍历） =====================
def test_out_name_sanitized_against_traversal(tmp_path):
    """库 API 直接传 out_name='../evil/x' 也会被清理：输出落在 out_dir 内、无 .. 。"""
    src = tmp_path / "p.jpg"
    Image.new("RGB", (40, 40), (10, 20, 30)).save(str(src), "JPEG")
    out = tmp_path / "out"; out.mkdir()
    r = compress_image(str(src), out_dir=str(out), out_name="../evil/x")
    # 输出路径仍在 out_dir 内，文件名无路径分隔符（无法逃出 out_dir = 无遍历）
    assert os.path.dirname(r["out_path"]) == str(out)
    base = os.path.basename(r["out_path"])
    assert "/" not in base and "\\" not in base
    assert os.path.exists(r["out_path"])


# ===================== 配置文件大小上限 =====================
def test_safe_parse_config_rejects_oversized(tmp_path):
    """超大配置文件拒绝加载（防恶意大配置耗内存）。"""
    cfg = tmp_path / "big.py"
    cfg.write_text("quality = 75\n" + "# " + "x" * 1_100_000 + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="过大"):
        _safe_parse_config(str(cfg))


# ===================== apply_resize：改尺寸 =====================
def _img(w, h, mode="RGB"):
    return Image.new(mode, (w, h), (128, 128, 128))


def _gradient_photo(size, mode="RGB"):
    """生成颜色丰富的渐变图（AUTO 判为照片）。用 frombytes 一次性灌入，
    比 putpixel 双循环快几十倍——原 _photo(2000) 用 400 万次 putpixel 极慢。"""
    w = h = size
    ch = 4 if mode == "RGBA" else 3
    buf = bytearray(w * h * ch)
    i = 0
    for y in range(h):
        for x in range(w):
            buf[i] = (x * 13) % 256
            buf[i + 1] = (y * 7) % 256
            buf[i + 2] = ((x + y) * 3) % 256
            if ch == 4:
                buf[i + 3] = 128
            i += ch
    return Image.frombytes(mode, (w, h), bytes(buf))


class TestApplyResize:
    def test_none_returns_unchanged(self):
        im = _img(400, 200)
        assert apply_resize(im, {"resize_mode": "none"}).size == (400, 200)

    def test_max_side_shrinks_longest_edge(self):
        im = _img(400, 200)
        out = apply_resize(im, {"resize_mode": "max_side", "max_side": 100})
        assert out.size == (100, 50)

    def test_max_side_no_upscale_when_already_small(self):
        im = _img(80, 40)
        out = apply_resize(im, {"resize_mode": "max_side", "max_side": 100})
        assert out.size == (80, 40)        # 不放大

    def test_max_side_implicit_via_max_side_only(self):
        # 只设 max_side、resize_mode=none → 自动走最长边
        im = _img(400, 200)
        out = apply_resize(im, {"resize_mode": "none", "max_side": 200})
        assert out.size == (200, 100)

    def test_percent(self):
        im = _img(400, 200)
        out = apply_resize(im, {"resize_mode": "percent", "resize_percent": 50})
        assert out.size == (200, 100)

    def test_exact_both_sides(self):
        im = _img(400, 200)
        out = apply_resize(im, {"resize_mode": "exact", "resize_w": 100, "resize_h": 100})
        assert out.size == (100, 100)      # 拉伸到精确宽高

    def test_exact_width_only_keeps_aspect(self):
        im = _img(400, 200)
        out = apply_resize(im, {"resize_mode": "exact", "resize_w": 100})
        assert out.size == (100, 50)

    def test_fit_into_box(self):
        im = _img(400, 200)
        # 框 100×100：宽需缩到 1/4、高需缩到 1/2，取较小 → 0.25 → 100×50（恰好装进框）
        out = apply_resize(im, {"resize_mode": "fit", "resize_w": 100, "resize_h": 100})
        assert out.size == (100, 50)

    def test_fit_no_upscale_when_box_larger(self):
        im = _img(400, 200)
        out = apply_resize(im, {"resize_mode": "fit", "resize_w": 800, "resize_h": 800})
        assert out.size == (400, 200)      # 不放大

    def test_allow_upscale(self):
        im = _img(400, 200)
        out = apply_resize(im, {"resize_mode": "percent", "resize_percent": 200,
                                "resize_allow_upscale": True})
        assert out.size == (800, 400)


# ===================== resolve_auto_format：AUTO 格式判定 =====================
class TestResolveAutoFormat:
    def test_graphic_picks_lossless_webp(self):
        # 颜色数少 → 图形类 → 无损 WEBP（WEBP 为 Pillow 内置，恒可用）
        im = Image.new("RGB", (100, 100), (255, 0, 0))
        fmt, lossless = resolve_auto_format(im, {})
        assert fmt == "WEBP"
        assert lossless is True

    def test_photo_picks_lossy_available_format(self):
        # 颜色丰富 → 照片 → 有损；具体格式取决于已装插件
        im = _gradient_photo(200)
        fmt, lossless = resolve_auto_format(im, {})
        assert lossless is False
        assert fmt in available_formats()
        assert fmt in {"AVIF", "WEBP", "JPEG"}

    def test_target_kb_forces_lossy_even_for_graphic(self):
        im = Image.new("RGB", (100, 100), (255, 0, 0))
        fmt, lossless = resolve_auto_format(im, {"target_kb": 50})
        assert lossless is False

    def test_alpha_photo_avoids_jpeg(self):
        # 带透明通道的照片：若只剩 JPEG 可用，应换成支持 alpha 的格式
        im = _gradient_photo(200, "RGBA")
        avail = available_formats()
        fmt, lossless = resolve_auto_format(im, {})
        assert lossless is False
        if "JPEG" in avail and "WEBP" not in avail and "AVIF" not in avail:
            assert fmt == "PNG"
        else:
            assert fmt in {"AVIF", "WEBP"}


# ===================== _encode_to_target：目标体积二分 =====================
class TestEncodeToTarget:
    def _photo(self, size=1000):
        return _gradient_photo(size)

    def test_hits_target_bytes(self):
        im = self._photo(800)
        cfg = dict(DEFAULT_CONFIG)
        target = 30 * 1024          # 30 KB
        data, final_size = _encode_to_target(im, "JPEG", cfg, target)
        assert len(data) <= target
        # 达标不了时会缩尺寸，故 final_size 可能小于原图；只断言它是有效尺寸
        assert final_size[0] > 0 and final_size[1] > 0
        assert max(final_size) <= 800

    def test_large_target_keeps_high_quality(self):
        im = self._photo(400)
        cfg = dict(DEFAULT_CONFIG)
        target = 5 * 1024 * 1024    # 5 MB，远大于图本身 → 用最高质量(_Q_MAX)编码
        data, _ = _encode_to_target(im, "JPEG", cfg, target)
        # 不超目标，且有数据
        assert 0 < len(data) <= target

    def test_unreachable_target_shrinks_below_min_side(self):
        # 极小目标 + 大图：连最低质量都超标时，会缩尺寸到 _MIN_SIDE 仍兜底返回
        im = self._photo(800)
        cfg = dict(DEFAULT_CONFIG)
        target = 1024               # 1 KB，几乎不可能
        data, final_size = _encode_to_target(im, "JPEG", cfg, target)
        assert len(data) > 0
        # 要么已达标，要么已缩到下限
        from imgc.constants import _MIN_SIDE
        assert len(data) <= target or max(final_size) <= _MIN_SIDE


# ===================== collect_images：文件收集 =====================
class TestCollectImages:
    def test_collects_supported_exts(self, tmp_path):
        (tmp_path / "a.jpg").write_bytes(b"x")
        (tmp_path / "b.PNG").write_bytes(b"x")
        (tmp_path / "c.txt").write_bytes(b"x")
        exts = [".jpg", ".png"]
        files = collect_images([str(tmp_path)], recursive=False, supported_exts=exts)
        names = sorted(os.path.basename(f) for f in files)
        assert names == ["a.jpg", "b.PNG"]          # 大小写不敏感

    def test_recursive(self, tmp_path):
        sub = tmp_path / "sub"
        sub.mkdir()
        (tmp_path / "top.jpg").write_bytes(b"x")
        (sub / "deep.jpg").write_bytes(b"x")
        files = collect_images([str(tmp_path)], recursive=True, supported_exts=[".jpg"])
        assert len(files) == 2
        files_nr = collect_images([str(tmp_path)], recursive=False, supported_exts=[".jpg"])
        assert len(files_nr) == 1

    def test_individual_files_passed_through(self, tmp_path):
        f = tmp_path / "x.jpg"
        f.write_bytes(b"x")
        files = collect_images([str(f)], recursive=False, supported_exts=[".jpg"])
        assert files == [str(f)]

    def test_dedups_repeated_paths(self, tmp_path):
        # 同一文件传两次（或“文件 + 其所在文件夹”重叠）→ 只收集一次
        f = tmp_path / "x.jpg"
        f.write_bytes(b"x")
        files = collect_images([str(f), str(f)], recursive=False, supported_exts=[".jpg"])
        assert files == [str(f)]


# ===================== load_config：默认值与覆盖优先级 =====================
class TestLoadConfig:
    def test_heic_in_default_supported_exts(self):
        # 回归：根 config.py 曾漏掉 .heic/.heif，导致 CLI 默认跳过 HEIC
        cfg = load_config()
        assert ".heic" in cfg["supported_exts"]
        assert ".heif" in cfg["supported_exts"]

    def test_overrides_take_precedence(self):
        cfg = load_config(quality=42, target_kb=200)
        assert cfg["quality"] == 42
        assert cfg["target_kb"] == 200

    def test_none_override_does_not_clobber(self):
        # None 表示“未指定”，不应覆盖配置文件的值
        cfg = load_config(quality=None)
        assert cfg["quality"] == load_config()["quality"]

    def test_wm_rotate_tile_density_defaults_present(self):
        cfg = load_config()
        assert cfg["wm_rotate"] == 0
        assert cfg["wm_tile_density"] == 2.0


# ===================== 常量与缓存（去重/性能回归） =====================
class TestConstantsAndCache:
    def test_wm_positions_consistency(self):
        # 九宫格 9 个 + tile；WM_POSITIONS_9 不含 tile
        assert len(WM_POSITIONS) == 10
        assert "tile" in WM_POSITIONS
        assert WM_POSITIONS_9 == frozenset(WM_POSITIONS) - {"tile"}
        assert "tile" not in WM_POSITIONS_9
        assert "se" in WM_POSITIONS_9

    def test_available_formats_cached(self):
        # 重复调用返回同一缓存对象（frozenset），避免每次 Image.init + 重建
        a = available_formats()
        b = available_formats()
        assert a is b
        assert isinstance(a, frozenset)
        assert "JPEG" in a        # JPEG 为 Pillow 内置，恒可用


# ===================== 配置值域校验 =====================
class TestValidateConfig:
    def test_quality_out_of_range(self):
        with pytest.raises(ValueError, match="quality"):
            load_config(quality=200)
        with pytest.raises(ValueError, match="quality"):
            load_config(quality=0)

    def test_ssim_out_of_range(self):
        with pytest.raises(ValueError, match="perceptual_min_ssim"):
            load_config(perceptual_min_ssim=1.5)
        with pytest.raises(ValueError, match="perceptual_min_ssim"):
            load_config(perceptual_min_ssim=-0.1)

    def test_bad_output_format(self):
        with pytest.raises(ValueError, match="output_format"):
            load_config(output_format="BMP")

    def test_bad_resize_mode(self):
        with pytest.raises(ValueError, match="resize_mode"):
            load_config(resize_mode="bogus")

    def test_bad_wm_position(self):
        with pytest.raises(ValueError, match="wm_position"):
            load_config(wm_position="middle")

    def test_ok_boundary_values(self):
        # 合法边界值不报错
        cfg = load_config(quality=1, perceptual_min_ssim=0.0,
                          wm_opacity=1.0, wm_rotate=-90, workers=0,
                          webp_method=6, rename_seq_pad=0)
        assert cfg["quality"] == 1
        assert cfg["wm_opacity"] == 1.0

    def test_validates_config_file_after_merge(self, tmp_path):
        # config.py 写非法值，load_config 合并后校验 → 报错
        cfg_file = tmp_path / "bad.py"
        cfg_file.write_text("quality = 200\n", encoding="utf-8")
        with pytest.raises(ValueError, match="quality"):
            load_config(config_path=str(cfg_file))

