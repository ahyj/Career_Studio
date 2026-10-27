"""V1.1 PDF 版式参数收敛：字体白名单、字号/行高/页边距边界。"""
from app.services.render import _render_options


def test_render_options_clamps_and_whitelists():
    css, margin = _render_options({"font_family": "SimSun", "font_size": 99, "line_height": 9, "margin_mm": 999})
    assert "SimSun" in css and "13.0pt" in css and "1.9" in css
    assert margin == 24


def test_render_options_rejects_css_injection_and_bad_values():
    css, margin = _render_options({"font_family": "x;color:red", "font_size": "bad", "line_height": "bad", "margin_mm": "bad"})
    assert "Microsoft YaHei" in css and "color:red" not in css
    assert "10.5pt" in css and margin == 16
