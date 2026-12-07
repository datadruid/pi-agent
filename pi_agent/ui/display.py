"""The live screen: holds the UI state, redraws only when something changes.

The agent loop calls the state methods (listening, thinking, tool, answer, ...);
a background thread renders and pushes a frame when the picture differs from the
last one. Animated screens (listening, thinking) tick a few times a second; the
home clock redraws once a minute; everything else is still.
"""

from __future__ import annotations

import logging
import math
import threading
import time
from dataclasses import replace
from pathlib import Path
from typing import Any, Callable

from .screens import MENU_ITEMS, UIState, answer_max_scroll, render

log = logging.getLogger(__name__)

# How long a finished answer stays up before the screen returns home.
ANSWER_HOLD_S = 45
SCROLL_STEP = 44
_TICK = {"listening": 0.1, "thinking": 0.33}

TOOL_LABELS = {
    "get_battery": "Checking the battery",
    "get_time": "Checking the time",
    "vibrate": "Buzzing",
}


def tool_label(name: str, args: dict[str, Any]) -> str:
    if name == "set_volume":
        return f"Setting volume to {args.get('percent', '?')}%"
    return TOOL_LABELS.get(name, f"Tool: {name}")


class Display:
    """Thread-safe screen controller. `panel` needs .show(img); None = render only."""

    def __init__(self, panel: Any | None = None, status: Callable[[], list[tuple[str, str]]] | None = None) -> None:
        self.panel = panel
        self._status = status or (lambda: [])
        self._state = UIState()
        self._cond = threading.Condition()
        self._dirty = True
        self._stop = False
        self._last_frame: bytes | None = None
        self._answer_until = 0.0
        self._started = time.monotonic()
        self.on = True
        self.frames = 0
        self._thread = threading.Thread(target=self._loop, name="display", daemon=True)
        self._thread.start()

    # -- state changes (called from the agent loop and key handlers) ----------
    def _set(self, **changes: Any) -> None:
        with self._cond:
            self._state = replace(self._state, **changes)
            self._dirty = True
            self._cond.notify()

    @property
    def screen(self) -> str:
        return self._state.screen

    @property
    def state(self) -> UIState:
        return self._state

    def home(self) -> None:
        self._set(screen="home", transcript="", steps=[], speaking=False)

    def listening(self) -> None:
        self.wake()
        self._set(screen="listening", transcript="", steps=[], answer="", answer_scroll=0)

    def thinking(self, transcript: str) -> None:
        self._set(screen="thinking", transcript=transcript, steps=[])

    def tool(self, name: str, args: dict[str, Any]) -> None:
        steps = [(label, True) for label, _ in self._state.steps]
        self._set(steps=steps + [(tool_label(name, args), False)])

    def answer(self, text: str, speaking: bool = False) -> None:
        self._answer_until = time.monotonic() + ANSWER_HOLD_S
        self._set(screen="answer", answer=text, answer_scroll=0, speaking=speaking)

    def done_speaking(self) -> None:
        self._answer_until = time.monotonic() + ANSWER_HOLD_S
        self._set(speaking=False)

    def battery(self, percent: int, charging: bool = False) -> None:
        if (percent, charging) != (self._state.battery, self._state.charging):
            self._set(battery=percent, charging=charging)

    def wifi(self, up: bool) -> None:
        if up != self._state.wifi:
            self._set(wifi=up)

    # -- keys -----------------------------------------------------------------
    def toggle_menu(self) -> None:
        self.wake()
        if self.screen == "menu":
            self.home()
        else:
            self._set(screen="menu")

    def step(self, delta: int) -> None:
        """Back (-1) / forward (+1): move the menu cursor or scroll an answer."""
        self.wake()
        s = self._state
        if s.screen == "menu":
            self._set(menu_sel=max(0, min(len(MENU_ITEMS) - 1, s.menu_sel + delta)))
        elif s.screen == "answer":
            self._answer_until = time.monotonic() + ANSWER_HOLD_S
            top = answer_max_scroll(s.answer)
            self._set(answer_scroll=max(0, min(top, s.answer_scroll + delta * SCROLL_STEP)))

    def show_status(self) -> None:
        self._set(screen="status", status_rows=self._status())

    def sleep(self) -> None:
        """Backlight off until the next key press."""
        self.on = False
        if self.panel is not None and hasattr(self.panel, "brightness"):
            self.panel.brightness(0)

    def wake(self) -> None:
        if not self.on:
            self.on = True
            if self.panel is not None and hasattr(self.panel, "brightness"):
                self.panel.brightness(1.0)

    # -- drawing --------------------------------------------------------------
    def _loop(self) -> None:
        minute = ""
        while True:
            with self._cond:
                tick = _TICK.get(self._state.screen, 1.0)
                if not self._dirty:
                    self._cond.wait(timeout=tick)
                if self._stop:
                    return
                s = self._state
                dirty, self._dirty = self._dirty, False
            if s.screen == "answer" and not s.speaking and time.monotonic() > self._answer_until:
                self.home()
                continue
            now_minute = time.strftime("%H:%M")
            if not dirty and s.screen not in _TICK and now_minute == minute:
                continue
            minute = now_minute
            if s.screen == "listening":
                t = time.monotonic() - self._started
                s = replace(s, levels=[0.5 + 0.45 * math.sin(t * 7 + i * 0.9) for i in range(10)])
            self._draw(s)

    def _draw(self, s: UIState) -> None:
        img = render(s)
        frame = img.tobytes()
        if frame == self._last_frame:
            return
        self._last_frame = frame
        self.frames += 1
        if self.panel is not None and self.on:
            try:
                self.panel.show(img)
            except Exception:  # never let the screen take the agent down
                log.exception("screen update failed")

    def close(self) -> None:
        with self._cond:
            self._stop = True
            self._cond.notify()
        self._thread.join(timeout=2)


class PngPanel:
    """Stand-in panel that saves each frame, for laptops and tests."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def show(self, img) -> None:
        img.save(self.path)


def build_display(kind: str, status: Callable[[], list[tuple[str, str]]] | None = None) -> Display | None:
    """kind: "off", "st7789" (the SPI panel) or "png:<file>" (save frames, for laptops)."""
    import os

    if not kind or kind == "off":
        return None
    if kind.startswith("png:"):
        return Display(PngPanel(Path(kind[4:])), status)
    if kind == "st7789":
        from .st7789 import ST7789

        e = os.environ.get
        panel = ST7789(
            rotation=int(e("PI_AGENT_SCREEN_ROTATION", "90")),
            bgr=e("PI_AGENT_SCREEN_BGR") == "1",
            invert=e("PI_AGENT_SCREEN_INVERT") != "0",
        )
        return Display(panel, status)
    raise SystemExit(f"Unknown PI_AGENT_SCREEN {kind!r}: use off, st7789 or png:<file>")


def wifi_up(iface: str = "wlan0") -> bool:
    try:
        return Path(f"/sys/class/net/{iface}/operstate").read_text().strip() == "up"
    except OSError:
        return False


def wifi_name() -> str:
    import subprocess

    try:
        out = subprocess.run(["iwgetid", "-r"], capture_output=True, text=True, timeout=2).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        out = ""
    return out
