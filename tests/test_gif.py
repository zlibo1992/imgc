# -*- coding: utf-8 -*-
"""GIF 动图测试：动图保帧为 animated WebP；不支持多帧的格式取首帧并告警；静止单帧图不告警。"""
from PIL import Image

from imgc.core import compress_image


def _make_animated_gif(path, frames=3, size=(50, 50)):
    """造一个 N 帧的 GIF 动图（每帧不同色）。"""
    imgs = [Image.new("RGB", size, ((c * 80) % 256, 100, 200)) for c in range(frames)]
    imgs[0].save(str(path), "GIF", save_all=True, append_images=imgs[1:],
                 duration=100, loop=0)


# 保帧测试聚焦帧数/告警逻辑，统一关掉 skip_if_larger，避免小图体积波动导致 flaky
def test_animated_gif_preserves_frames(tmp_path, capsys):
    """动图 → animated WebP：保帧成功，重新打开 n_frames 一致。"""
    gif = tmp_path / "anim.gif"
    _make_animated_gif(gif, frames=3)
    out = tmp_path / "out"; out.mkdir()
    r = compress_image(str(gif), out_dir=str(out), output_format="WEBP", skip_if_larger=False)
    assert r["animated"] is True
    assert r["format"] == "WEBP"
    assert r["skipped"] is None
    # 输出确实是多帧动图
    with Image.open(r["out_path"]) as im:
        assert getattr(im, "is_animated", False) is True
        assert im.n_frames == 3
    # stderr 有保帧信息行
    err = capsys.readouterr().err
    assert "保帧" in err
    assert "3 帧" in err


def test_animated_gif_jpeg_first_frame(tmp_path, capsys):
    """动图 + JPEG（不支持多帧）→ 取首帧并告警。"""
    gif = tmp_path / "anim.gif"
    _make_animated_gif(gif, frames=3)
    out = tmp_path / "out"; out.mkdir()
    r = compress_image(str(gif), out_dir=str(out), output_format="JPEG", skip_if_larger=False)
    assert r["animated"] is True
    assert r["format"] == "JPEG"
    err = capsys.readouterr().err
    assert "仅保留首帧" in err
    assert "JPEG" in err


def test_animated_gif_auto_preserves_frames(tmp_path, capsys):
    """动图 + AUTO：resolve_auto 对图形类动图返回 WEBP → 保帧。"""
    gif = tmp_path / "anim.gif"
    _make_animated_gif(gif, frames=2, size=(40, 40))
    out = tmp_path / "out"; out.mkdir()
    r = compress_image(str(gif), out_dir=str(out), output_format="AUTO", skip_if_larger=False)
    assert r["animated"] is True
    assert r["format"] == "WEBP"
    with Image.open(r["out_path"]) as im:
        assert im.n_frames == 2


def test_animated_gif_perceptual_fallback(tmp_path, capsys):
    """动图 + 感知模式 → 退回固定质量并告警，仍保帧。"""
    gif = tmp_path / "anim.gif"
    _make_animated_gif(gif, frames=2)
    out = tmp_path / "out"; out.mkdir()
    r = compress_image(str(gif), out_dir=str(out), output_format="WEBP",
                       perceptual=True, skip_if_larger=False)
    assert r["animated"] is True
    assert r["skipped"] is None
    err = capsys.readouterr().err
    assert "退回固定质量" in err


def test_animated_gif_watermark_each_frame(tmp_path):
    """动图保帧 + 水印：不报错，帧数仍保留。"""
    gif = tmp_path / "anim.gif"
    _make_animated_gif(gif, frames=3)
    out = tmp_path / "out"; out.mkdir()
    r = compress_image(str(gif), out_dir=str(out), output_format="WEBP",
                       watermark=True, wm_text="(c)", wm_opacity=0.5, skip_if_larger=False)
    assert r["skipped"] is None
    with Image.open(r["out_path"]) as im:
        assert im.n_frames == 3


def test_static_gif_no_warning(tmp_path, capsys):
    # 单帧 GIF：is_animated=False，不告警、不标记
    gif = tmp_path / "static.gif"
    Image.new("RGB", (50, 50), (255, 0, 0)).save(str(gif), "GIF")
    out = tmp_path / "out"; out.mkdir()
    r = compress_image(str(gif), out_dir=str(out), output_format="WEBP")
    assert r["animated"] is False
    assert "动图" not in capsys.readouterr().err


def test_static_image_not_animated(tmp_path, capsys):
    # 普通 JPEG 不是动图
    jpg = tmp_path / "p.jpg"
    Image.new("RGB", (50, 50), (0, 200, 0)).save(str(jpg), "JPEG")
    out = tmp_path / "out"; out.mkdir()
    r = compress_image(str(jpg), out_dir=str(out))
    assert r["animated"] is False
    assert "动图" not in capsys.readouterr().err
