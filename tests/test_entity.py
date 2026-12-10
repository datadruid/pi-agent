import time

import pytest

from pi_agent.ui import overlay as ov
from pi_agent.ui.display import Display
from pi_agent.ui.entity import LOOKS, STATES, Entity
from pi_agent.ui.screens import UIState


def test_every_state_renders_and_differs():
    e = Entity()
    frames = {}
    for st in STATES:
        e.set_state(st)
        for _ in range(40):
            e.update(1 / 15)
        img = e.render()
        assert img.size == (320, 240)
        frames[st] = img.tobytes()
    assert len(set(frames.values())) == len(STATES)
    assert set(LOOKS) == set(STATES)


def test_transitions_ease_instead_of_jumping():
    e = Entity()
    e.set_state("thinking")
    e.update(1 / 15)
    # one frame in, still close to idle's radius, not thinking's
    assert abs(e.look.radius - LOOKS["idle"].radius) < abs(e.look.radius - LOOKS["thinking"].radius)
    with pytest.raises(ValueError):
        e.set_state("dancing")


def test_completed_settles_back_to_idle():
    e = Entity()
    e.set_state("completed", after="idle", hold_s=0.5)
    for _ in range(10):
        e.update(0.1)
    assert e.state == "idle"


def test_ui_states_map_to_entity_states():
    assert ov.entity_state(UIState(screen="home")) == "idle"
    assert ov.entity_state(UIState(screen="home", wifi=False)) == "error"
    assert ov.entity_state(UIState(screen="thinking")) == "thinking"
    assert ov.entity_state(UIState(screen="thinking", steps=[("x", False)])) == "working"
    assert ov.entity_state(UIState(screen="answer", speaking=True)) == "speaking"
    assert ov.entity_state(UIState(screen="answer")) == "completed"
    for screen in ("listening", "approval", "error", "sleeping"):
        assert ov.entity_state(UIState(screen=screen)) == screen


def test_overlays_draw_for_every_screen():
    for screen in ("home", "listening", "thinking", "answer", "menu", "status", "approval", "error", "sleeping"):
        layer = ov.render_overlay(UIState(screen=screen, answer="hi", message="ok?"))
        assert layer.mode == "RGBA" and layer.size == (320, 240)
    assert ov.render_overlay(UIState(screen="sleeping")).getbbox() is None


class Panel:
    def __init__(self):
        self.frames = 0
        self.level = 1.0

    def show(self, img):
        self.frames += 1

    def brightness(self, level):
        self.level = level


def test_entity_display_animates_and_follows_the_turn():
    panel = Panel()
    d = Display(panel, style="entity", fps=30)
    try:
        time.sleep(0.3)
        assert panel.frames >= 3  # keeps animating while idle
        d.listening()
        assert d.mood == "listening"
        d.thinking("hi")
        d.tool("get_time", {})
        assert d.mood == "working"
        d.answer("Hello", speaking=True)
        assert d.mood == "speaking"
        d.done_speaking()
        assert d.mood == "completed"
        d.error("I can't reach the internet right now.")
        assert d.mood == "error" and d.state.message
        d.sleep()
        assert d.mood == "sleeping" and panel.level == 0.3 and not d.on
        d.wake()
        assert d.mood == "idle" and panel.level == 1.0
    finally:
        d.close()


def test_approval_waits_for_the_keys():
    import threading

    d = Display(None, style="entity", fps=30)
    try:
        result = {}
        th = threading.Thread(target=lambda: result.setdefault("ok", d.request_approval("Send it?", 5)))
        th.start()
        for _ in range(50):
            if d.screen == "approval":
                break
            time.sleep(0.01)
        assert d.mood == "approval"
        assert d.resolve_approval(True)
        th.join(2)
        assert result["ok"] is True and d.screen == "home"
        assert not d.resolve_approval(False)
    finally:
        d.close()


def test_idle_dims_then_sleeps_then_switches_off():
    panel = Panel()
    d = Display(panel, style="entity", fps=30)
    d.dim_s, d.sleep_s, d.off_s = 0.15, 0.4, 0.7
    try:
        d.activity()
        time.sleep(0.3)
        assert d.dimmed and d.on and abs(panel.level - 0.35) < 1e-6
        d.activity()  # a touch undims
        assert not d.dimmed and panel.level == 1.0
        time.sleep(0.55)
        assert not d.on and d.mood == "sleeping" and panel.level == 0.3
        time.sleep(0.5)
        assert d.off and panel.level == 0
        frames = panel.frames
        time.sleep(0.2)
        assert panel.frames == frames  # nothing drawn while off
        d.wake()
        assert d.on and not d.off and d.screen == "home" and panel.level == 1.0
    finally:
        d.close()


def test_busy_screens_never_dim():
    panel = Panel()
    d = Display(panel, style="entity", fps=30)
    d.dim_s, d.sleep_s, d.off_s = 0.1, 0.2, 0.3
    try:
        d.listening()
        time.sleep(0.4)
        assert d.on and not d.dimmed and panel.level == 1.0
    finally:
        d.close()
