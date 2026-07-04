# -*- coding: utf-8 -*-
"""元数据处理测试：EXIF/ICC 收集、剥离、方向重置、JXL 不支持、alpha 判定。

剥离元数据是隐私相关功能（防 GPS/相机信息泄露），值得回归保护。
仅依赖 Pillow，不触碰可选编解码插件。

运行：在 image_compress/ 目录下  pytest tests/test_meta.py -q
"""
import io

from PIL import Image

from imgc.encode import _apply_meta, _has_alpha, collect_meta


# ===================== _has_alpha =====================
class TestHasAlpha:
    def test_rgb_no_alpha(self):
        assert _has_alpha(Image.new("RGB", (10, 10))) is False

    def test_rgba_has_alpha(self):
        assert _has_alpha(Image.new("RGBA", (10, 10))) is True

    def test_la_has_alpha(self):
        assert _has_alpha(Image.new("LA", (10, 10))) is True

    def test_palette_with_transparency(self):
        im = Image.new("P", (10, 10))
        im.info["transparency"] = 0
        assert _has_alpha(im) is True

    def test_palette_without_transparency(self):
        assert _has_alpha(Image.new("P", (10, 10))) is False


# ===================== collect_meta =====================
def _img_with_exif(orientation=6):
    """生成带 EXIF 方向标记的 JPEG 图（返回已打开的 Image，调用方用 with 接管）。"""
    exif = Image.Exif()
    exif[274] = orientation                       # 274 = Orientation
    buf = io.BytesIO()
    Image.new("RGB", (40, 30), (200, 50, 50)).save(buf, format="JPEG", exif=exif.tobytes())
    buf.seek(0)
    return Image.open(buf)


class TestCollectMeta:
    def test_strip_metadata_returns_none(self):
        with _img_with_exif() as im:
            assert collect_meta(im, {"strip_metadata": True}, "JPEG") is None

    def test_keeps_exif_and_resets_orientation(self):
        with _img_with_exif(orientation=6) as im:
            meta = collect_meta(im, {"strip_metadata": False}, "JPEG")
        assert meta is not None
        assert "exif" in meta
        # 方向标记应被重置为 1：像素已烘进转正，避免解码端二次旋转
        kept = Image.Exif()
        kept.load(meta["exif"])
        assert kept[274] == 1

    def test_jxl_never_returns_meta(self):
        # JXL 插件对 exif 支持不稳定，即便 keep_metadata 也返回 None
        with _img_with_exif() as im:
            assert collect_meta(im, {"strip_metadata": False}, "JXL") is None

    def test_no_exif_no_icc_returns_none(self):
        im = Image.new("RGB", (20, 20), (1, 2, 3))
        assert collect_meta(im, {"strip_metadata": False}, "JPEG") is None

    def test_icc_profile_collected(self):
        fake_icc = b"\x00\x02\x00\x00ICC_PROFILE_FAKE"
        buf = io.BytesIO()
        Image.new("RGB", (20, 20), (9, 8, 7)).save(buf, format="JPEG", icc_profile=fake_icc)
        buf.seek(0)
        with Image.open(buf) as im:
            meta = collect_meta(im, {"strip_metadata": False}, "JPEG")
        assert meta is not None
        assert meta.get("icc_profile") == fake_icc


# ===================== _apply_meta =====================
class TestApplyMeta:
    def test_none_meta_unchanged(self):
        kw = _apply_meta({"quality": 75}, "JPEG", None)
        assert kw == {"quality": 75}

    def test_jpeg_gets_exif_and_icc(self):
        meta = {"exif": b"EX", "icc_profile": b"ICC"}
        kw = _apply_meta({"quality": 75}, "JPEG", meta)
        assert kw["exif"] == b"EX"
        assert kw["icc_profile"] == b"ICC"

    def test_jxl_meta_not_applied(self):
        # JXL 不在 (JPEG/WEBP/AVIF/PNG) 白名单 → 即便给了 meta 也不并入
        meta = {"exif": b"EX", "icc_profile": b"ICC"}
        kw = _apply_meta({"quality": 75}, "JXL", meta)
        assert "exif" not in kw
        assert "icc_profile" not in kw

    def test_webp_gets_meta(self):
        kw = _apply_meta({}, "WEBP", {"exif": b"EX"})
        assert kw["exif"] == b"EX"
