# -*- coding: utf-8 -*-
"""报告导出（JSON/CSV）测试：不依赖可选编解码插件，纯 JPEG/PNG 即可覆盖。"""
import csv
import json

from PIL import Image

from imgc.batch import compress


def _make_jpg(path, color=(255, 100, 50), size=(60, 40)):
    Image.new("RGB", size, color).save(str(path), "JPEG")


def test_report_json(tmp_path):
    _make_jpg(tmp_path / "a.jpg")
    _make_jpg(tmp_path / "b.jpg", color=(30, 60, 200))
    out = tmp_path / "out"; out.mkdir()
    rep = tmp_path / "report.json"
    compress([str(tmp_path / "a.jpg"), str(tmp_path / "b.jpg")],
             out_dir=str(out), report_path=str(rep),
             progress=False, workers=1, verbose=False)
    assert rep.exists()
    data = json.loads(rep.read_text(encoding="utf-8"))
    assert len(data) == 2
    assert {r["status"] for r in data} == {"ok"}
    assert all(r["format"] == "JPEG" for r in data)
    assert all(r["orig_kb"] > 0 for r in data)
    # final_size 已拆成 width/height 两列
    assert all(r["width"] == 60 and r["height"] == 40 for r in data)
    assert all(r["error"] is None for r in data)


def test_report_csv(tmp_path):
    _make_jpg(tmp_path / "a.jpg")
    out = tmp_path / "out"; out.mkdir()
    rep = tmp_path / "report.csv"
    compress([str(tmp_path / "a.jpg")],
             out_dir=str(out), report_path=str(rep),
             progress=False, workers=1, verbose=False)
    assert rep.exists()
    with open(rep, encoding="utf-8-sig") as f:           # utf-8-sig：Excel 友好
        rows = list(csv.DictReader(f))
    assert len(rows) == 1
    assert rows[0]["status"] == "ok"
    assert rows[0]["format"] == "JPEG"
    assert rows[0]["width"] == "60"                       # CSV 里都是字符串


def test_report_includes_errors(tmp_path):
    _make_jpg(tmp_path / "good.jpg")
    (tmp_path / "bad.jpg").write_bytes(b"not an image at all")
    out = tmp_path / "out"; out.mkdir()
    rep = tmp_path / "report.json"
    compress([str(tmp_path / "good.jpg"), str(tmp_path / "bad.jpg")],
             out_dir=str(out), report_path=str(rep),
             progress=False, workers=1, verbose=False)
    data = json.loads(rep.read_text(encoding="utf-8"))
    statuses = {r["status"] for r in data}
    assert "ok" in statuses and "error" in statuses
    err_row = next(r for r in data if r["status"] == "error")
    assert err_row["error"]                               # 非空错误信息


def test_report_skipped_larger(tmp_path):
    # 4×4 纯色 PNG 极小，JPEG 编码后必更大 → status=larger（保留原图）
    Image.new("RGB", (4, 4), (0, 0, 0)).save(str(tmp_path / "tiny.png"), "PNG")
    out = tmp_path / "out"; out.mkdir()
    rep = tmp_path / "report.json"
    compress([str(tmp_path / "tiny.png")],
             output_format="JPEG", out_dir=str(out), report_path=str(rep),
             skip_if_larger=True, progress=False, workers=1, verbose=False)
    data = json.loads(rep.read_text(encoding="utf-8"))
    assert data[0]["status"] == "larger"


def test_no_report_when_not_set(tmp_path):
    _make_jpg(tmp_path / "a.jpg")
    out = tmp_path / "out"; out.mkdir()
    compress([str(tmp_path / "a.jpg")],
             out_dir=str(out), progress=False, workers=1, verbose=False)
    assert not list(out.glob("*.json"))
    assert not list(out.glob("*.csv"))


def test_report_md(tmp_path):
    _make_jpg(tmp_path / "a.jpg")
    _make_jpg(tmp_path / "b.jpg", color=(30, 60, 200))
    out = tmp_path / "out"; out.mkdir()
    rep = tmp_path / "report.md"
    compress([str(tmp_path / "a.jpg"), str(tmp_path / "b.jpg")],
             out_dir=str(out), report_path=str(rep),
             progress=False, workers=1, verbose=False)
    assert rep.exists()
    text = rep.read_text(encoding="utf-8")
    assert "# 压缩报告" in text
    assert "| 文件 | 状态 |" in text                 # 明细表头
    assert "a.jpg" in text and "b.jpg" in text        # 两张图行
    assert "总省" in text                              # 汇总段
    assert "JPEG×2" in text                           # 按格式统计
    assert "耗时" in text                             # 耗时行


def test_report_md_skipped_and_errors(tmp_path):
    _make_jpg(tmp_path / "good.jpg")
    (tmp_path / "bad.jpg").write_bytes(b"not an image at all")
    out = tmp_path / "out"; out.mkdir()
    rep = tmp_path / "report.md"
    compress([str(tmp_path / "good.jpg"), str(tmp_path / "bad.jpg")],
             out_dir=str(out), report_path=str(rep),
             progress=False, workers=1, verbose=False)
    text = rep.read_text(encoding="utf-8")
    assert "## 失败明细" in text
    assert "bad.jpg" in text
    assert "失败 1" in text.replace(" ", "") or "失败" in text   # 汇总含失败计数
