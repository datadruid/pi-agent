from PIL import Image

from pi_agent.ui.__main__ import colour_bars, demo_state
from pi_agent.ui.screens import H, W, font, render, wrap
from pi_agent.ui.st7789 import to_rgb565


def test_every_screen_renders_at_panel_size():
    for screen in ("home", "listening", "thinking", "answer", "menu", "status"):
        assert render(demo_state(screen)).size == (W, H)


def test_wrap_fits_width():
    f = font(16)
    for line in wrap("word " * 80, f, 200):
        assert f.getlength(line) <= 200


def test_rgb565_is_big_endian():
    img = Image.new("RGB", (2, 1), (255, 0, 0))
    img.putpixel((1, 0), (0, 0, 255))
    assert to_rgb565(img) == bytes([0xF8, 0x00, 0x00, 0x1F])


def test_colour_bars_size():
    assert colour_bars(320, 240).size == (320, 240)


def test_bundled_inter_font_is_used():
    assert "Inter" in font(16).getname()[0]


def test_both_themes_render():
    from pi_agent.ui import screens

    for theme in ("light", "dark"):
        screens.set_theme(theme)
        img = render(demo_state("menu"))
        assert img.getpixel((W // 2, H - 5)) == screens.BG
    screens.set_theme("light")
