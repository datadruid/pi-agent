from pi_agent.hardware.touch import HOLD_S, Gestures
from pi_agent.ui import portrait
from pi_agent.ui.display import Display
from pi_agent.ui.screens import UIState


def run(points):
    events = []
    g = Gestures(tap=lambda x, y: events.append(("tap", x, y)),
                 hold_start=lambda x, y: events.append(("hold", x, y)),
                 hold_end=lambda: events.append(("release",)),
                 swipe=lambda d, x, y: events.append(("swipe", d)))
    for t, p in points:
        g.feed(p, t)
    return events


def test_tap_hold_and_swipe():
    assert run([(0, (100, 200)), (0.1, (101, 201)), (0.15, None)]) == [("tap", 100, 200)]
    ev = run([(0, (50, 50)), (HOLD_S + 0.05, (52, 51)), (1.0, (52, 51)), (1.1, None)])
    assert ev == [("hold", 50, 50), ("release",)]
    assert run([(0, (160, 20)), (0.1, (160, 120)), (0.2, None)]) == [("swipe", "down")]
    assert run([(0, (160, 300)), (0.1, (150, 200)), (0.2, None)]) == [("swipe", "up")]


def test_portrait_hit_targets():
    home = UIState(screen="home")
    x0, y0, x1, y1, text = portrait._chips()[0]
    assert portrait.hit(home, (x0 + x1) / 2, (y0 + y1) / 2) == ("ask", text)
    ap = UIState(screen="approval", message="Send it?")
    assert portrait.hit(ap, 80, 430) == ("approve", False)
    assert portrait.hit(ap, 240, 430) == ("approve", True)
    menu = UIState(screen="menu")
    assert portrait.hit(menu, 50, 60) == ("reset",)
    kind, v = portrait.hit(menu, portrait.SLIDER_X1, portrait.SLIDER_TOP + 30)
    assert kind == "brightness" and v == 1.0
    assert portrait.hit(UIState(screen="thinking"), 10, 10) == ("cancel",)


def test_portrait_display_renders_every_screen():
    for screen in ("home", "listening", "thinking", "answer", "menu", "status", "approval", "error", "sleeping"):
        img = portrait.render_overlay(UIState(screen=screen, answer="hi " * 80, transcript="q", message="ok?"))
        assert img.size == (320, 480)
    d = Display(None, style="entity", layout="portrait", fps=30)
    try:
        assert d.entity.w == 320 and d.entity.h == 480
        d.answer("word " * 300)
        d.step(+1)
        assert d.state.answer_scroll > 0
        d.set_level(brightness=0.0, volume=150)
        assert d.state.brightness == 0.05 and d.state.volume == 100
    finally:
        d.close()


def test_touch_smudge_draws_and_fades():
    import time

    from PIL import Image

    from pi_agent.ui import touchmark

    marks = touchmark.TouchMarks()
    assert not marks.active()
    marks.point((100, 200))
    img = marks.draw(Image.new("RGB", (320, 480)))
    assert img.getpixel((100, 200))[0] > 100 and img.getpixel((10, 10)) == (0, 0, 0)
    marks.point(None)
    assert marks.active()
    time.sleep(touchmark.FADE_S + 0.05)
    marks.draw(Image.new("RGB", (320, 480)))
    assert not marks.active()
