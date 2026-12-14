import time
from types import SimpleNamespace as NS

from pi_agent.ui.display import Display, tool_label
from pi_agent.ui.screens import MENU_ITEMS, answer_max_scroll


class FakePanel:
    def __init__(self):
        self.frames = []
        self.level = 1.0

    def show(self, img):
        self.frames.append(img)

    def brightness(self, level):
        self.level = level


def settle(d, n=20):
    for _ in range(n):
        time.sleep(0.02)


def test_turn_flow_and_redraw_only_on_change():
    panel = FakePanel()
    d = Display(panel)
    try:
        settle(d)
        first = len(panel.frames)
        assert first == 1  # home drawn once
        settle(d, 30)
        assert len(panel.frames) == first  # still screen: no redraws
        d.thinking("what's the battery")
        d.tool("get_battery", {})
        d.tool("set_volume", {"percent": 40})
        assert d.state.steps == [("Checking the battery", True), ("Setting volume to 40%", False)]
        d.answer("You're at 76 percent.")
        settle(d)
        assert d.screen == "answer"
        assert len(panel.frames) > first
    finally:
        d.close()


def test_menu_and_scroll_are_clamped():
    d = Display(None)
    try:
        d.toggle_menu()
        for _ in range(10):
            d.step(+1)
        assert d.state.menu_sel == len(MENU_ITEMS) - 1
        d.toggle_menu()
        assert d.screen == "home"
        long = "word " * 200
        d.answer(long)
        for _ in range(500):
            d.step(+1)
        assert d.state.answer_scroll == answer_max_scroll(long) > 0
        d.step(-1000)
        assert d.state.answer_scroll == 0
    finally:
        d.close()


def test_sleep_and_wake_control_backlight():
    panel = FakePanel()
    d = Display(panel)
    try:
        d.sleep()
        assert panel.level == 0 and not d.on
        d.listening()
        assert panel.level == 1.0 and d.on
    finally:
        d.close()


def test_unknown_tool_label():
    assert tool_label("frobnicate", {}) == "Tool: frobnicate"


def test_screen_failures_and_first_frame_are_logged(caplog):
    class BrokenPanel(FakePanel):
        def show(self, img):
            raise OSError("SPI gone")

    with caplog.at_level("WARNING", logger="pi_agent.ui.display"):
        d = Display(BrokenPanel())
        try:
            settle(d)
        finally:
            d.close()
        assert d.failures >= 1 and "screen update failed" in caplog.text
        caplog.clear()
        d = Display(FakePanel())
        try:
            settle(d)
        finally:
            d.close()
        assert "first frame drawn" in caplog.text


def test_build_display_logs_off(caplog):
    from pi_agent.ui.display import build_display

    with caplog.at_level("WARNING", logger="pi_agent.ui.display"):
        assert build_display("") is None
    assert "screen: off" in caplog.text
