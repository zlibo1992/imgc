# -*- coding: utf-8 -*-
"""_enforce_community 压缩层强制:默认(未启用高级档)时 Logo/平铺密度/旋转字段被复位(不论入口)。

GUI 的 IS_PRO 显隐只是"建议";_enforce_community 是"墙" —— 即便 config.py 里写了
wm_image,默认跑出来也没有 Logo 水印。
报告导出不受影响,此处不动 report_path。
"""
import imgc.constants as constants


def test_community_neutralizes_pro_fields():
    constants.IS_PRO = False
    cfg = {
        "wm_image": "logo.png", "wm_rotate": 30, "wm_tile_density": 1.5,
        # 保留字段应原样不动(含报告导出)
        "wm_text": "hi", "wm_opacity": 0.3, "wm_position": "tile",
        "report_path": "out.json",
    }
    out = constants._enforce_community(dict(cfg))
    # 高级档字段被复位
    assert out["wm_image"] is None
    assert out["wm_rotate"] == 0
    assert out["wm_tile_density"] == constants.DEFAULT_CONFIG["wm_tile_density"]
    # 保留字段不动(报告导出不受影响)
    assert out["wm_text"] == "hi"
    assert out["wm_opacity"] == 0.3
    assert out["wm_position"] == "tile"
    assert out["report_path"] == "out.json"
    # 不改调用方的 dict
    assert cfg["wm_image"] == "logo.png"
    assert cfg["report_path"] == "out.json"


def test_pro_keeps_everything():
    constants.IS_PRO = True
    try:
        cfg = {"wm_image": "logo.png", "wm_rotate": 30, "wm_tile_density": 1.5,
               "report_path": "out.json"}
        out = constants._enforce_community(dict(cfg))
        assert out == cfg                    # IS_PRO=True 时原样返回
    finally:
        constants.IS_PRO = False             # 恢复默认,不污染其他测试
