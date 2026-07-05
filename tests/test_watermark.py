# -*- coding: utf-8 -*-
"""水印纯函数 + 集成测试。

覆盖九宫格定位、平铺网格、颜色解析、旋转、字体解析/降级，以及
apply_watermark 的启用判定、文字叠加、平铺、旋转、alpha 保留。
Logo 图片水印经扩展点提供(渲染器由扩展包注册),此处只验"未注册则忽略"。
仅依赖 Pillow，不触碰可选编解码插件。

运行：在 image_compress/ 目录下  pytest tests/test_watermark.py -q
"""
from PIL import Image, ImageChops

from imgc import watermark as wm


# ===================== _anchor_xy：九宫格定位 =====================
class TestAnchorXY:
    def test_corners(self):
        W, H, bw, bh, m = 200, 100, 20, 10, 5
        assert wm._anchor_xy("nw", W, H, bw, bh, m) == (m, m)
        assert wm._anchor_xy("ne", W, H, bw, bh, m) == (W - bw - m, m)
        assert wm._anchor_xy("sw", W, H, bw, bh, m) == (m, H - bh - m)
        assert wm._anchor_xy("se", W, H, bw, bh, m) == (W - bw - m, H - bh - m)

    def test_center(self):
        W, H, bw, bh, m = 200, 100, 20, 10, 5
        assert wm._anchor_xy("c", W, H, bw, bh, m) == ((W - bw) // 2, (H - bh) // 2)

    def test_edges(self):
        W, H, bw, bh, m = 200, 100, 20, 10, 5
        # n：水平居中、垂直顶部
        assert wm._anchor_xy("n", W, H, bw, bh, m) == ((W - bw) // 2, m)
        # w：水平左、垂直居中
        assert wm._anchor_xy("w", W, H, bw, bh, m) == (m, (H - bh) // 2)

    def test_unknown_pos_defaults_to_se(self):
        # 未知位置 → x 默认 right、y 默认 bottom（即 se）
        W, H, bw, bh, m = 200, 100, 20, 10, 5
        assert wm._anchor_xy("??", W, H, bw, bh, m) == (W - bw - m, H - bh - m)


# ===================== _tile_points：平铺网格 =====================
class TestTilePoints:
    def test_points_within_canvas(self):
        pts = wm._tile_points(200, 100, 20, 10, density=2.0)
        assert pts                              # 非空
        for x, y in pts:
            assert 0 <= x <= 200
            assert 0 <= y <= 100

    def test_smaller_density_more_points(self):
        dense = wm._tile_points(400, 400, 40, 40, density=1.5)
        sparse = wm._tile_points(400, 400, 40, 40, density=3.0)
        assert len(dense) > len(sparse)         # 密度越小、水印越密


# ===================== _parse_color：颜色 + 透明度 =====================
class TestParseColor:
    def test_hex_white_full_opacity(self):
        assert wm._parse_color("#FFFFFF", 1.0) == (255, 255, 255, 255)

    def test_opacity_applied(self):
        r, g, b, a = wm._parse_color("#FF0000", 0.5)
        assert (r, g, b) == (255, 0, 0)
        assert a == 127                          # int(255 * 0.5)

    def test_opacity_clamped(self):
        # 越界透明度被夹到 [0, 1]
        assert wm._parse_color("#000000", 2.0)[-1] == 255
        assert wm._parse_color("#000000", -1.0)[-1] == 0

    def test_invalid_color_falls_back_to_white(self):
        r, g, b, _ = wm._parse_color("not-a-color", 1.0)
        assert (r, g, b) == (255, 255, 255)


# ===================== _rotated：旋转 =====================
class TestRotated:
    def test_zero_angle_returns_same(self):
        layer = Image.new("RGBA", (50, 30), (255, 0, 0, 255))
        assert wm._rotated(layer, {"wm_rotate": 0}) is layer

    def test_nonzero_grows_canvas_to_fit(self):
        # expand=True → 旋转后画布扩大到容纳整个旋转图层,不裁切四角
        layer = Image.new("RGBA", (60, 40), (255, 0, 0, 255))
        out = wm._rotated(layer, {"wm_rotate": 30})
        assert out.size[0] >= 60 and out.size[1] >= 40   # 只扩不缩
        assert out.size != (60, 40)                       # 30° 旋转投影 > 原边长,必变大

    def test_garbage_rotate_treated_as_zero(self):
        layer = Image.new("RGBA", (60, 40), (255, 0, 0, 255))
        out = wm._rotated(layer, {"wm_rotate": "abc"})   # 非法值不抛、不转
        assert out is layer


# ===================== 字体解析 / 降级 =====================
class TestFontResolve:
    def test_user_font_exists_is_used(self, tmp_path):
        # 造一个空文件冒充 ttf：resolve_font_path 只检查存在性
        fake = tmp_path / "fake.ttf"
        fake.write_bytes(b"")
        assert wm.resolve_font_path(str(fake)) == str(fake)

    def test_user_font_missing_falls_to_auto(self, monkeypatch):
        monkeypatch.setattr(wm, "_auto_font_path", lambda: None)
        assert wm.resolve_font_path("/no/such/font.ttf") is None

    def test_status_pure_ascii_not_needs_cjk(self, monkeypatch):
        monkeypatch.setattr(wm, "resolve_font_path", lambda _=None: None)
        _fp, needs_cjk = wm.watermark_font_status({"wm_text": "hello"})
        assert needs_cjk is False

    def test_status_cjk_without_font_needs_cjk(self, monkeypatch):
        monkeypatch.setattr(wm, "resolve_font_path", lambda _=None: None)
        _fp, needs_cjk = wm.watermark_font_status({"wm_text": "水印"})
        assert needs_cjk is True

    def test_status_cjk_with_font_not_needs_cjk(self, monkeypatch):
        # 有字体时，即使文字含中文也不告警
        monkeypatch.setattr(wm, "resolve_font_path", lambda _=None: "/some/font.ttf")
        _fp, needs_cjk = wm.watermark_font_status({"wm_text": "水印"})
        assert needs_cjk is False

    def test_load_font_fallback_when_no_font(self, monkeypatch):
        # 缺字体 → 退回 ImageFont.load_default()，仍返回可用 font
        monkeypatch.setattr(wm, "resolve_font_path", lambda _=None: None)
        font, px = wm._load_font({}, 400, 300)
        assert font is not None
        assert px >= 12                           # 字号有下限保护


# ===================== apply_watermark：集成 =====================
def _solid(w, h, mode="RGB", color=(128, 128, 128)):
    return Image.new(mode, (w, h), color)


class TestApplyWatermark:
    def test_disabled_returns_original(self):
        im = _solid(200, 100)
        assert wm.apply_watermark(im, {"watermark": False}) is im

    def test_enabled_but_no_content_returns_original(self):
        im = _solid(200, 100)
        assert wm.apply_watermark(im, {"watermark": True}) is im

    def test_text_watermark_changes_pixels(self):
        im = _solid(300, 200, color=(0, 0, 0))
        out = wm.apply_watermark(im, {"watermark": True, "wm_text": "TEST",
                                      "wm_opacity": 1.0, "wm_position": "se"})
        assert out.size == im.size
        assert out.mode == "RGB"
        assert ImageChops.difference(im, out).getbbox() is not None

    def test_tile_watermark_changes_pixels(self):
        im = _solid(300, 200, color=(0, 0, 0))
        out = wm.apply_watermark(im, {"watermark": True, "wm_text": "W",
                                      "wm_opacity": 1.0, "wm_position": "tile"})
        assert ImageChops.difference(im, out).getbbox() is not None

    def test_rotate_does_not_crash_and_keeps_size(self):
        im = _solid(300, 200)
        out = wm.apply_watermark(im, {"watermark": True, "wm_text": "R",
                                      "wm_opacity": 1.0, "wm_rotate": 30,
                                      "wm_position": "tile"})
        assert out.size == (300, 200)

    def test_rotate_non_tile_still_renders(self):
        # 非平铺 + 旋转:文字应仍出现在画面上(曾因绕全画布旋转 + 按原 bbox 定位而偏出画)
        im = _solid(300, 200, color=(0, 0, 0))
        out = wm.apply_watermark(im, {"watermark": True, "wm_text": "ROTATED",
                                      "wm_opacity": 1.0, "wm_rotate": 30,
                                      "wm_position": "se"})
        assert out.size == (300, 200)
        assert ImageChops.difference(im, out).getbbox() is not None   # 旋转后仍可见

    def test_rgba_input_preserves_alpha(self):
        im = _solid(200, 100, mode="RGBA", color=(0, 0, 0, 255))
        out = wm.apply_watermark(im, {"watermark": True, "wm_text": "A",
                                      "wm_opacity": 1.0})
        assert out.mode == "RGBA"

    def test_logo_ignored_without_pro_drawer(self, tmp_path):
        # 未注册 Logo drawer → wm_image 被忽略,像素不变(不报错)。
        # 真正的 Logo 渲染测试在扩展包的测试里(注册 drawer 后才渲得出)。
        logo = Image.new("RGBA", (40, 40), (255, 0, 0, 255))
        logo_path = tmp_path / "logo.png"
        logo.save(logo_path)
        im = _solid(300, 200, color=(0, 0, 0))
        out = wm.apply_watermark(im, {"watermark": True, "wm_image": str(logo_path),
                                      "wm_opacity": 1.0, "wm_scale": 0.2,
                                      "wm_position": "se"})
        assert ImageChops.difference(im, out).getbbox() is None
