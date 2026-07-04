# -*- coding: utf-8 -*-
"""配置预设测试：优先级链 DEFAULT < preset < config.py < overrides。"""
import pytest

from imgc.config import load_config


def test_preset_photo_sets_avif():
    cfg = load_config(preset="photo")
    assert cfg["output_format"] == "AVIF"
    assert cfg["quality"] == 60
    assert cfg["strip_metadata"] is True


def test_preset_web_sets_auto_and_max_side():
    cfg = load_config(preset="web")
    assert cfg["output_format"] == "AUTO"
    assert cfg["max_side"] == 1920


def test_preset_screenshot_lossless_webp():
    cfg = load_config(preset="screenshot")
    assert cfg["output_format"] == "WEBP"
    assert cfg["lossless"] is True


def test_preset_overridden_by_explicit_param():
    # 显式传参 > 预设：quality 被覆盖，未覆盖的预设项保留
    cfg = load_config(preset="photo", quality=80)
    assert cfg["quality"] == 80
    assert cfg["output_format"] == "AVIF"


def test_preset_overrides_config_file(tmp_path):
    # 预设 > config.py：config.py quality=50，photo 预设 quality=60 → 最终 60
    cfg_file = tmp_path / "my.py"
    cfg_file.write_text("quality = 50\n", encoding="utf-8")
    cfg = load_config(config_path=str(cfg_file), preset="photo")
    assert cfg["quality"] == 60
    assert cfg["output_format"] == "AVIF"          # 预设覆盖 config.py 未设的项


def test_unknown_preset_raises():
    with pytest.raises(ValueError):
        load_config(preset="nope")


def test_compress_accepts_preset(tmp_path):
    # screenshot 预设 → 无损 WEBP，Pillow 内置不依赖可选插件
    from PIL import Image
    from imgc.batch import compress
    Image.new("RGB", (40, 30), (10, 200, 10)).save(str(tmp_path / "g.png"), "PNG")
    out = tmp_path / "out"; out.mkdir()
    results = compress([str(tmp_path / "g.png")], preset="screenshot",
                       out_dir=str(out), progress=False, workers=1, verbose=False)
    r = results[0]
    assert r["format"] == "WEBP"
    assert r["skipped"] is None


# ===================== 用户自定义预设 =====================
@pytest.fixture
def isolated_presets(tmp_path, monkeypatch):
    """把用户预设文件隔离到 tmp_path，不污染真实 APPDATA。"""
    from imgc import presets
    monkeypatch.setattr(presets, "user_presets_path", lambda: str(tmp_path / "presets.json"))
    return presets


def test_user_preset_save_load_roundtrip(isolated_presets):
    isolated_presets.save_user_preset("myphoto", {"output_format": "AVIF", "quality": 70})
    loaded = isolated_presets.load_user_presets()
    assert "myphoto" in loaded
    assert loaded["myphoto"] == {"output_format": "AVIF", "quality": 70}


def test_load_config_user_preset(isolated_presets):
    isolated_presets.save_user_preset("myphoto", {"output_format": "AVIF", "quality": 70})
    cfg = load_config(preset="myphoto")
    assert cfg["output_format"] == "AVIF"
    assert cfg["quality"] == 70


def test_user_preset_below_explicit(isolated_presets):
    # 显式传参 > 自定义预设：quality 被覆盖，未覆盖项保留
    isolated_presets.save_user_preset("myphoto", {"output_format": "AVIF", "quality": 70})
    cfg = load_config(preset="myphoto", quality=85)
    assert cfg["quality"] == 85
    assert cfg["output_format"] == "AVIF"


def test_user_preset_overrides_config_file(isolated_presets, tmp_path):
    # 自定义预设 > config.py
    isolated_presets.save_user_preset("myphoto", {"quality": 70})
    cfg_file = tmp_path / "my.py"
    cfg_file.write_text("quality = 50\n", encoding="utf-8")
    cfg = load_config(config_path=str(cfg_file), preset="myphoto")
    assert cfg["quality"] == 70


def test_delete_user_preset(isolated_presets):
    isolated_presets.save_user_preset("myphoto", {"quality": 70})
    assert isolated_presets.delete_user_preset("myphoto") is True
    assert "myphoto" not in isolated_presets.load_user_presets()
    assert isolated_presets.delete_user_preset("myphoto") is False   # 已删


def test_user_preset_name_sanitized(isolated_presets):
    # 预设名含路径分隔符 → 清成下划线，不抛错
    isolated_presets.save_user_preset("a/b", {"quality": 70})
    assert "a_b" in isolated_presets.load_user_presets()
