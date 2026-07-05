# -*- coding: utf-8 -*-
"""端到端集成测试：用真实编解码器跑完整 compress_image / compress 流水线。

与 tests/test_imgc.py（纯函数单测）的区别：
  - 单测隔离测 apply_resize / resolve_auto_format 等纯函数，不碰文件、不碰编解码器；
  - 这里的测试真正打开图像 → 转正/缩放 → 水印 → 编码 → 写盘 → 重新打开解码，
    验证"最终产出的文件"格式对、可解码、尺寸对、体积达标、像素无损往返等。

依赖按已装插件自动跳过：AVIF/JXL/HEIC 没装就 skip，不报错（与项目"缺库降级"一致）。
运行：pytest tests/integration/
"""
import base64
import os
import shutil
import threading

import pytest
from PIL import Image, ImageChops, ImageDraw

import imgc                       # 导入即注册 AVIF/JXL/HEIF 插件（副作用导入，勿删）  # noqa: F401
from imgc import compress, compress_image
from imgc.encode import available_formats

# 模块级探测一次可用格式（插件已在 import imgc 时注册，运行期不变）
_HAVE = available_formats()
need_avif = pytest.mark.skipif("AVIF" not in _HAVE, reason="未安装 pillow-avif-plugin")
need_jxl = pytest.mark.skipif("JXL" not in _HAVE, reason="未安装 pillow-jxl-plugin")


# ===================== 样本图 fixtures =====================
@pytest.fixture
def photo(tmp_path):
    """"照片"样图：渐变 + 噪点，颜色数远超 4096 → AUTO 判为照片。"""
    np = pytest.importorskip("numpy")          # E2E 依赖真实环境；缺 numpy 则跳过
    w, h = 480, 360
    xs = np.tile(np.linspace(0, 255, w, dtype=np.uint8), (h, 1))
    ys = np.tile(np.linspace(0, 255, h, dtype=np.uint8).reshape(h, 1), (1, w))
    b = (255 - (xs.astype(np.int16) + ys.astype(np.int16)) // 2).astype(np.uint8)
    arr = np.stack([xs, ys, b], axis=2)
    rng = np.random.default_rng(42)
    arr = np.clip(arr.astype(np.int16) + rng.integers(-18, 19, arr.shape, dtype=np.int16),
                  0, 255).astype(np.uint8)
    p = tmp_path / "photo.jpg"
    Image.fromarray(arr).save(p, format="JPEG", quality=95)   # arr 为 (H,W,3) uint8，PIL 默认识别 RGB；不再传 mode(避免 Pillow 13 移除告警)
    return str(p)


@pytest.fixture
def graphic(tmp_path):
    """"图形"样图：少量纯色块 → 颜色数 ≤ 4096 → AUTO 判为图形走无损 WEBP。"""
    img = Image.new("RGB", (200, 150), (30, 60, 120))
    d = ImageDraw.Draw(img)
    d.rectangle([20, 20, 90, 90], fill=(220, 40, 40))
    d.rectangle([120, 30, 180, 130], fill=(40, 200, 80))
    p = tmp_path / "graphic.png"
    img.save(p, format="PNG")
    return str(p)


@pytest.fixture
def heic_sample(tmp_path):
    """HEIC 样本：用 pillow_heif 现场生成（装了才有，否则整个用例跳过）。"""
    pytest.importorskip("pillow_heif")
    img = Image.new("RGB", (120, 120), (10, 120, 60))
    ImageDraw.Draw(img).rectangle([10, 10, 110, 110], fill=(200, 30, 30))
    p = tmp_path / "sample.heic"
    img.save(p, format="HEIF")
    return str(p)


def _same_pixels(a, b):
    """两图像素是否完全一致（用于验证无损往返）。"""
    with Image.open(a) as ia, Image.open(b) as ib:
        return ImageChops.difference(ia.convert("RGB"), ib.convert("RGB")).getbbox() is None


# ===================== 基准：JPEG 真实往返 =====================
def test_jpeg_roundtrip(photo, tmp_path):
    out = tmp_path / "out"; out.mkdir()
    r = compress_image(photo, out_dir=str(out), output_format="JPEG")
    assert r["skipped"] is None
    assert r["out_path"].endswith(".jpg")
    assert r["format"] == "JPEG"
    with Image.open(r["out_path"]) as im:
        assert im.format == "JPEG"
    assert r["final_kb"] < r["orig_kb"]            # 照片压后更小


# ===================== 无损往返：像素必须一致 =====================
def test_webp_lossless_pixel_identical(graphic, tmp_path):
    out = tmp_path / "out"; out.mkdir()
    r = compress_image(graphic, out_dir=str(out), output_format="WEBP",
                       lossless=True, skip_if_larger=False)   # 关 skip 以专注验证无损本身
    assert r["skipped"] is None
    assert r["out_path"].endswith(".webp")
    assert _same_pixels(r["out_path"], graphic)


@need_jxl
def test_jxl_lossless_pixel_identical(photo, tmp_path):
    out = tmp_path / "out"; out.mkdir()
    r = compress_image(photo, out_dir=str(out), output_format="JXL",
                       lossless=True, skip_if_larger=False)
    assert r["skipped"] is None
    assert r["out_path"].endswith(".jxl")
    with Image.open(r["out_path"]) as im:
        assert im.format == "JXL"
    assert _same_pixels(r["out_path"], photo)


# ===================== AVIF 真实编解码 =====================
@need_avif
def test_avif_encode_decode(photo, tmp_path):
    out = tmp_path / "out"; out.mkdir()
    r = compress_image(photo, out_dir=str(out), output_format="AVIF", quality=50)
    assert r["skipped"] is None
    assert r["out_path"].endswith(".avif")
    with Image.open(r["out_path"]) as im:
        assert im.format == "AVIF"
    assert r["final_kb"] < r["orig_kb"]


# ===================== AUTO 格式选择落地到文件 =====================
@need_avif
def test_auto_picks_avif_for_photo(photo, tmp_path):
    out = tmp_path / "out"; out.mkdir()
    r = compress_image(photo, out_dir=str(out), output_format="AUTO")
    assert r["skipped"] is None
    assert r["out_path"].endswith(".avif")         # 照片 + AVIF 可用 → 有损 AVIF
    assert r["format"] == "AVIF"


def test_auto_picks_webp_for_graphic(graphic, tmp_path):
    out = tmp_path / "out"; out.mkdir()
    r = compress_image(graphic, out_dir=str(out), output_format="AUTO", skip_if_larger=False)
    assert r["skipped"] is None
    assert r["out_path"].endswith(".webp")         # 图形 → 无损 WEBP
    assert r["format"] == "WEBP"


# ===================== 目标体积逼近 =====================
def test_target_kb_respected(photo, tmp_path):
    out = tmp_path / "out"; out.mkdir()
    r = compress_image(photo, out_dir=str(out), output_format="JPEG", target_kb=20)
    assert r["skipped"] is None
    # _encode_to_target 保证 data ≤ 20*1024 字节；留 0.5KB 浮点余量
    assert r["final_kb"] <= 20.5
    assert os.path.isfile(r["out_path"])


# ===================== 压后更大 → 保留原图 =====================
def test_skip_if_larger_keeps_original(tmp_path):
    # 极小纯色 PNG：JPEG 文件头开销使压后更大 → 放弃写出
    tiny = tmp_path / "tiny.png"
    Image.new("RGB", (8, 8), (200, 50, 50)).save(tiny, format="PNG")
    out = tmp_path / "out"; out.mkdir()
    r = compress_image(str(tiny), out_dir=str(out), output_format="JPEG")
    assert r["skipped"] == "larger"
    assert r["out_path"] is None
    assert os.listdir(str(out)) == []              # 输出目录保持空


def test_skip_if_larger_rename_copies_original(tmp_path):
    """重命名 + skip_if_larger:跳过的文件按新名复制原图到输出目录,输出集完整。"""
    tiny = tmp_path / "tiny.png"
    Image.new("RGB", (8, 8), (200, 50, 50)).save(tiny, format="PNG")
    out = tmp_path / "out"; out.mkdir()
    r = compress_image(str(tiny), out_dir=str(out), output_format="JPEG",
                       output_name="renamed_{seq}")
    assert r["skipped"] == "larger"
    # 原图按新名复制到输出目录(用原图扩展名 .png,因为内容是原图)
    assert r["out_path"] is not None
    assert os.path.basename(r["out_path"]) == "renamed_001.png"
    assert os.path.exists(r["out_path"])
    assert open(r["out_path"], "rb").read() == tiny.read_bytes()


# ===================== dry-run 不写盘 =====================
def test_dry_run_writes_nothing(photo, tmp_path):
    out = tmp_path / "out"; out.mkdir()
    r = compress_image(photo, out_dir=str(out), output_format="JPEG", dry_run=True)
    assert r["skipped"] is None
    assert r["out_path"] is not None               # 路径仍算出，但未落盘
    assert not os.path.exists(r["out_path"])
    assert os.listdir(str(out)) == []              # 无图也无 txt


# ===================== Base64 文本导出与产出一致 =====================
def test_make_text_matches_output(photo, tmp_path):
    out = tmp_path / "out"; out.mkdir()
    r = compress_image(photo, out_dir=str(out), output_format="JPEG", make_text=True)
    assert r["txt_path"] and os.path.isfile(r["txt_path"])
    b64 = open(r["txt_path"], encoding="utf-8").read()
    with open(r["out_path"], "rb") as f:
        img_bytes = f.read()
    assert base64.b64decode(b64) == img_bytes      # txt 正是产出图的 base64


# ===================== 水印：产出仍可解码、尺寸不变 =====================
def test_watermark_output_decodable(photo, tmp_path):
    out = tmp_path / "out"; out.mkdir()
    r = compress_image(photo, out_dir=str(out), output_format="JPEG",
                       watermark=True, wm_text="© TEST")
    assert r["skipped"] is None
    assert os.path.isfile(r["out_path"])
    with Image.open(r["out_path"]) as im:
        assert im.format == "JPEG"
        assert im.size == r["final_size"]          # 叠水印不改尺寸


# ===================== 批量：串行 / 并行 / 取消 =====================
def test_batch_serial(photo, graphic, tmp_path):
    f3 = str(tmp_path / "photo_b.jpg"); shutil.copy(photo, f3)
    out = tmp_path / "out"; out.mkdir()
    results = compress([photo, graphic, f3], out_dir=str(out), workers=1, verbose=False)
    assert len(results) == 3
    assert all("error" not in r for r in results)


def test_batch_parallel(photo, graphic, tmp_path):
    f3 = str(tmp_path / "photo_b.jpg"); shutil.copy(photo, f3)
    out = tmp_path / "out"; out.mkdir()
    results = compress([photo, graphic, f3], out_dir=str(out), workers=2, verbose=False)
    assert len(results) == 3
    assert all("error" not in r for r in results)


def test_batch_cancel_returns_partial(photo, tmp_path):
    files = []
    for i in range(6):
        p = tmp_path / f"p{i}.jpg"; shutil.copy(photo, str(p)); files.append(str(p))
    out = tmp_path / "out"; out.mkdir()
    ev = threading.Event()

    def on_progress(i, total, r):
        if i >= 1:                                 # 第一张完成后请求取消
            ev.set()

    results = compress(files, out_dir=str(out), workers=1, verbose=False,
                       on_progress=on_progress, cancel_event=ev)
    assert 1 <= len(results) < 6                   # 串行下第 2 张前即中断
    assert all("error" not in r for r in results)


# ===================== 损坏文件：异常被包成 error 结果 =====================
def test_corrupt_file_reports_error(tmp_path):
    """非图片文件：_run_one 把异常包成 {'error': ...} 而非抛出，含类型名便于排查。"""
    bad = tmp_path / "bad.jpg"
    bad.write_bytes(b"not an image at all")
    out = tmp_path / "out"; out.mkdir()
    results = compress([str(bad)], out_dir=str(out), verbose=False)
    assert len(results) == 1
    assert "error" in results[0]
    assert results[0]["input"] == str(bad)
    assert ":" in results[0]["error"]               # "类型名: 消息"


# ===================== HEIC 输入（iPhone 照片）=====================
def test_heic_input_to_jpeg(heic_sample, tmp_path):
    out = tmp_path / "out"; out.mkdir()
    # skip_if_larger=False：合成小 HEIC 体积已极小(HEVC 高效)，JPEG 难压更小，
    # 本用例聚焦"HEIC 能读取并转 JPEG"的通路，不验证压缩率（与 GIF 测试一致）。
    r = compress_image(heic_sample, out_dir=str(out), output_format="JPEG", skip_if_larger=False)
    assert r["skipped"] is None
    assert r["out_path"].endswith(".jpg")
    with Image.open(r["out_path"]) as im:
        assert im.format == "JPEG"


def test_heif_opener_registered_when_available():
    """装了 pillow_heif 时，imgc 包导入应已注册 HEIF 读取器。"""
    pytest.importorskip("pillow_heif")
    from PIL import Image
    Image.init()
    assert "HEIF" in Image.OPEN


# ===================== 感知目标：SSIM 搜索落地 =====================
def test_perceptual_search_returns_valid(photo, tmp_path):
    """感知模式：返回有效质量与 SSIM，产出的 JPEG 可解码（photo fixture 已保证 numpy 可用）。"""
    out = tmp_path / "out"; out.mkdir()
    r = compress_image(photo, out_dir=str(out), output_format="JPEG",
                       perceptual=True, perceptual_min_ssim=0.95)
    assert r["skipped"] is None
    assert r["quality"] is not None                 # 感知模式必然给出搜到的质量
    from imgc.constants import _Q_MIN, _Q_MAX
    assert _Q_MIN <= r["quality"] <= _Q_MAX
    assert r["ssim"] is not None                    # numpy 后端可用 → 必有 SSIM 值
    with Image.open(r["out_path"]) as im:
        assert im.format == "JPEG"


# ===================== AVIF 目标体积：快档搜索仍达标 =====================
@need_avif
def test_target_kb_avif(photo, tmp_path):
    """AVIF + target_kb：快档(fast=True)搜索提速后，最终慢档编码仍保证 final ≤ target。"""
    out = tmp_path / "out"; out.mkdir()
    r = compress_image(photo, out_dir=str(out), output_format="AVIF", target_kb=15)
    assert r["skipped"] is None
    assert r["format"] == "AVIF"
    assert r["final_kb"] <= 15.5
    with Image.open(r["out_path"]) as im:
        assert im.format == "AVIF"
