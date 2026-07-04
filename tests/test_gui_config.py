# -*- coding: utf-8 -*-
"""GUI 配置导入/导出（config.py 互通）的往返测试。

headless：withdraw 根窗口，不弹任何对话框（filedialog/messagebox 全部 monkeypatch 拦截）。
无 Tk 环境（如无显示的 CI）自动 skip。
"""
import tkinter as tk

import pytest


@pytest.fixture(scope="module")
def _root():
    """模块级唯一 Tk root：tkinterdnd2 在同进程反复建/毁 root 会偶发失败，
    故只建一次、复用；每个测试在其下挂一个 Toplevel 跑 GUI（测试不跑 mainloop，
    after 回调不会触发，destroy Toplevel 即清理控件）。"""
    import gui
    try:
        r = gui.TkinterDnD.Tk() if gui._DND else tk.Tk()
    except Exception:
        pytest.skip("Tk 不可用，跳过 GUI 测试")
    r.withdraw()
    yield r
    try:
        r.destroy()
    except Exception:
        pass


@pytest.fixture
def app(_root, monkeypatch):
    import gui
    # 拦截所有可能弹出的对话框，避免阻塞测试
    monkeypatch.setattr(gui.messagebox, "showinfo", lambda *a, **k: None)
    monkeypatch.setattr(gui.messagebox, "showerror", lambda *a, **k: None)
    top = tk.Toplevel(_root)
    try:
        yield gui.ImgcGUI(top)
    finally:
        try:
            top.destroy()
        except Exception:
            pass


def test_export_import_roundtrip(app, tmp_path, monkeypatch):
    import gui
    from imgc.config import _safe_parse_config

    out_path = str(tmp_path / "exp.py")
    monkeypatch.setattr(gui.filedialog, "asksaveasfilename", lambda **kw: out_path)
    monkeypatch.setattr(gui.filedialog, "askopenfilename", lambda **kw: out_path)

    # 1) 设一组覆盖各类型的非默认值并导出
    app.v["output_format"].set("AVIF")
    app.v["quality"].set(88)
    app.v["lossless"].set(True)
    app.v["perceptual"].set(True)
    app.v["perceptual_min_ssim"].set(0.95)
    app.v["target_kb"].set("150")
    app.v["strip_metadata"].set(False)
    app.v["wm_text"].set("测试水印")
    app.v["wm_rotate"].set(30)
    app.v["wm_position"].set("tile")
    app.v["wm_color"].set("#FF1744")
    app._export_config()

    # 2) 导出文件能被 _safe_parse_config 解析（= 合法 config.py，CLI 可加载）
    ns = _safe_parse_config(out_path)
    assert ns["output_format"] == "AVIF"
    assert ns["quality"] == 88
    assert ns["lossless"] is True
    assert ns["perceptual"] is True
    assert abs(ns["perceptual_min_ssim"] - 0.95) < 1e-9
    assert ns["target_kb"] == 150
    assert ns["strip_metadata"] is False
    assert ns["wm_text"] == "测试水印"
    assert ns["wm_rotate"] == 30
    assert ns["wm_position"] == "tile"
    assert ns["wm_color"] == "#FF1744"
    # progress 是 GUI 专用覆盖，不应泄漏进导出的 CLI 配置
    assert "progress" not in ns
    # supported_exts 是内部常量，也不导出
    assert "supported_exts" not in ns

    # 3) 重置回默认，再导入，应恢复上面设的值
    app.v["output_format"].set("AUTO")
    app.v["quality"].set(75)
    app.v["lossless"].set(False)
    app.v["perceptual"].set(False)
    app.v["perceptual_min_ssim"].set(0.98)
    app.v["target_kb"].set("")
    app.v["strip_metadata"].set(True)
    app.v["wm_text"].set("")
    app.v["wm_rotate"].set(0)
    app.v["wm_position"].set("se")
    app.v["wm_color"].set("#FFFFFF")
    app._import_config()

    assert app.v["output_format"].get() == "AVIF"
    assert app.v["quality"].get() == 88
    assert app.v["lossless"].get() is True
    assert app.v["perceptual"].get() is True
    assert abs(app.v["perceptual_min_ssim"].get() - 0.95) < 1e-9
    assert app.v["target_kb"].get() == "150"
    assert app.v["strip_metadata"].get() is False
    assert app.v["wm_text"].get() == "测试水印"
    assert app.v["wm_rotate"].get() == 30
    assert app.v["wm_position"].get() == "tile"
    assert app.v["wm_color"].get() == "#FF1744"
    # 衍生控件状态同步：颜色按钮文本含导出的色值；九宫格平铺按钮高亮
    assert "#FF1744" in app._color_btn.cget("text")
    assert app._pos_buttons["tile"].cget("relief") == "sunken"
    # 感知阈值标签随导入值更新
    assert app._ssim_label.cget("text") == "0.950"


def test_export_produces_ast_safe_literals(app, tmp_path, monkeypatch):
    """导出文件不得包含 import/def/调用等语句——_safe_parse_config 会拒绝。"""
    import gui
    out_path = str(tmp_path / "exp.py")
    monkeypatch.setattr(gui.filedialog, "asksaveasfilename", lambda **kw: out_path)
    monkeypatch.setattr(gui.messagebox, "showinfo", lambda *a, **k: None)
    app._export_config()
    # 能被安全解析器接受即证明仅含字面量赋值（否则 _safe_parse_config 抛 ValueError）
    from imgc.config import _safe_parse_config
    ns = _safe_parse_config(out_path)  # 不抛即通过
    assert isinstance(ns, dict) and len(ns) > 10


def test_import_rejects_unsafe_config(app, tmp_path, monkeypatch):
    """含函数调用的配置文件应被拒绝（AST 安全解析兜底），导入报错而非执行。"""
    import gui
    bad = tmp_path / "bad.py"
    bad.write_text('quality = __import__("os").system("echo pwned")\n', encoding="utf-8")
    monkeypatch.setattr(gui.filedialog, "askopenfilename", lambda **kw: str(bad))
    # showerror 被拦截；不抛出未捕获异常、且 quality 保持默认即证明被拒绝
    app._import_config()
    assert app.v["quality"].get() == 75


def test_preset_photo_fills_interface(app):
    """选 photo 预设应把 output_format/quality 等填进界面。"""
    app._apply_preset("photo")
    assert app.v["output_format"].get() == "AVIF"
    assert app.v["quality"].get() == 60
    assert app.v["strip_metadata"].get() is True


def test_preset_web_sets_max_side_mode(app):
    """web 预设的 max_side 应填成"最长边"模式 + 宽字段。"""
    app._apply_preset("web")
    assert app.v["output_format"].get() == "AUTO"
    assert app.v["resize_mode"].get() == "最长边"
    assert app.v["resize_w"].get() == "1920"


def test_preset_web_maps_resize_w_to_max_side(app):
    """web 预设后 _overrides 应把宽字段映射成 max_side（修"最长边"模式 bug）。"""
    app._apply_preset("web")
    o = app._overrides()
    assert o["resize_mode"] == "max_side"
    assert o["max_side"] == 1920
    assert o.get("resize_w") is None         # max_side 模式下 resize_w 不传


def test_report_path_collected_in_overrides(app):
    app.v["report_path"].set("out.json")
    assert app._overrides()["report_path"] == "out.json"


def test_save_and_apply_user_preset(app, tmp_path, monkeypatch):
    """保存当前界面为自定义预设 → 刷新下拉 → 改界面 → 应用预设应回填。"""
    from imgc import presets
    monkeypatch.setattr(presets, "user_presets_path", lambda: str(tmp_path / "presets.json"))

    # 1) 设一组非默认参数，存为自定义预设
    app.v["output_format"].set("AVIF")
    app.v["quality"].set(70)
    presets.save_user_preset("myavif", app._overrides())
    app._refresh_presets()
    assert "myavif" in str(app._preset_cb.cget("values"))

    # 2) 改乱界面，应用预设应回填保存的值
    app.v["quality"].set(50)
    app.v["output_format"].set("JPEG")
    app._apply_preset("myavif")
    assert app.v["output_format"].get() == "AVIF"
    assert app.v["quality"].get() == 70


def test_preset_params_excludes_session_keys(app):
    """_preset_params 应剔除会话/环境相关键，避免预设污染 CLI 进度条/输出目录。"""
    app.v["out_dir"].set("/some/dir")
    app.v["report_path"].set("out.json")
    app.v["dry_run"].set(True)
    app.v["output_format"].set("AVIF")
    params = app._preset_params()
    # 会话/环境/运行模式键不随预设带走
    assert "out_dir" not in params
    assert "report_path" not in params
    assert "progress" not in params          # GUI 内部硬编码 False，绝不可入预设
    assert "dry_run" not in params
    # 压缩参数仍保留
    assert params.get("output_format") == "AVIF"

