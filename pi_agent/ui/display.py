"""The live screen: holds the UI state and draws it from a background thread.

The agent loop calls the state methods (listening, thinking, tool, answer, ...).

Two styles:
- "entity" (default from PI_AGENT_SCREEN_STYLE): the animated entity fills the
  screen at a steady frame rate and the text/menus are laid over it. Its state
  (idle, listening, thinking, ...) follows the UI state and eases between them.
- "classic": the flat light/dark screens; redraws only when something changes.
"""

from __future__ import annotations

import logging
import math
import threading
import time
from dataclasses import replace
from pathlib import Path
from typing import Any, Callable

from . import overlay as ov
from .screens import MENU_ITEMS, UIState, answer_max_scroll, render

log = logging.getLogger(__name__)

# How long a finished answer stays up before the screen returns home.
ANSWER_HOLD_S = 45
SCROLL_STEP = 44
_TICK = {"listening": 0.1, "thinking": 0.33}
DEFAULT_FPS = 15
SLEEP_FPS = 4
SLEEP_BACKLIGHT = 0.3  # entity style: the sleeping glow stays visible, dimmer
DIM_LEVEL = 0.35  # share of the chosen brightness while dimmed
# Idle stages, seconds of nothing happening (PI_AGENT_DIM_S / _SLEEP_S / _OFF_S; 0 = never)
DIM_S, SLEEP_S, OFF_S = 30.0, 90.0, 300.0
BUSY_SCREENS = ("listening", "thinking", "approval")
READ_S_PER_LINE = 1.5  # long answers keep the screen awake longer

TOOL_LABELS = {
    "get_battery": "Checking the battery",
    "get_time": "Checking the time",
    "vibrate": "Buzzing",
    "music": "Controlling the music",
    "play_music": "Finding music",
    # PicoClaw's tools (PI_AGENT_BRAIN=picoclaw)
    "web_search": "Searching the web",
    "web_fetch": "Reading a web page",
    "cron": "Setting a reminder",
    "exec": "Running a command",
    "spawn": "Starting a helper",
    "subagent": "Starting a helper",
    "read_file": "Reading notes",
    "write_file": "Saving a note",
    "edit_file": "Updating a note",
    "message": "Sending a message",
}


def tool_label(name: str, args: dict[str, Any]) -> str:
    if name == "set_volume":
        return f"Setting volume to {args.get('percent', '?')}%"
    return TOOL_LABELS.get(name, f"Tool: {name}")


class Display:
    """Thread-safe screen controller. `panel` needs .show(img); None = render only."""

    def __init__(
        self,
        panel: Any | None = None,
        status: Callable[[], list[tuple[str, str]]] | None = None,
        style: str = "classic",
        fps: float = DEFAULT_FPS,
        layout: str = "landscape",
    ) -> None:
        if style not in ("classic", "entity"):
            raise ValueError(f"unknown screen style {style!r}: use entity or classic")
        self.panel = panel
        self.style = style
        if layout not in ("landscape", "portrait"):
            raise ValueError(f"unknown layout {layout!r}: use landscape or portrait")
        if layout == "portrait" and style != "entity":
            raise ValueError("the portrait touch layout needs the entity style")
        self.layout = layout
        if layout == "portrait":
            from . import portrait as layout_mod
        else:
            layout_mod = ov
        self.ov = layout_mod
        self.fps = max(1.0, fps)
        self._status = status or (lambda: [])
        self._state = UIState()
        self._cond = threading.Condition()
        self._dirty = True
        self._stop = False
        self._last_frame: bytes | None = None
        self._answer_until = 0.0
        self._started = time.monotonic()
        self._approval: dict[str, Any] | None = None
        self.on = True  # False while sleeping or off
        self.dimmed = False
        self.off = False  # backlight off, drawing paused
        self._idle_since = time.monotonic()
        import os

        def _secs(name: str, default: float) -> float:
            try:
                return float(os.environ.get(name, default))
            except ValueError:
                return default

        self.dim_s = _secs("PI_AGENT_DIM_S", DIM_S)
        self.sleep_s = _secs("PI_AGENT_SLEEP_S", SLEEP_S)
        self.off_s = _secs("PI_AGENT_OFF_S", OFF_S)
        self.frames = 0
        self.failures = 0  # panel.show errors
        self._drawn = False
        self.level_source: Callable[[], float] | None = None  # live mic level 0..1
        from .touchmark import TouchMarks

        self.touch_marks = TouchMarks()  # finger feedback on the touchscreen
        self.entity = None
        self._mood = ""
        if style == "entity":
            from .entity import Entity

            size = (320, 480) if layout == "portrait" else (320, 240)
            self.entity = Entity(*size)
            self._sync_entity(self._state)
            self.entity.look = replace(self.entity.target)  # start settled, no ease-in
        loop = self._loop_entity if style == "entity" else self._loop

        def run() -> None:
            try:
                loop()
            except Exception:
                log.exception("screen drawing stopped: the screen will stay frozen or blank")

        self._thread = threading.Thread(target=run, name="display", daemon=True)
        self._thread.start()

    # -- state changes (called from the agent loop and key handlers) ----------
    def _set(self, **changes: Any) -> None:
        self._idle_since = time.monotonic()
        self._update(**changes)

    def _update(self, **changes: Any) -> None:
        """Change what's shown without counting as activity (battery, music)."""
        with self._cond:
            self._state = replace(self._state, **changes)
            self._dirty = True
            if self.entity is not None:
                self._sync_entity(self._state)
            self._cond.notify()

    def _sync_entity(self, s: UIState) -> None:
        """Point the entity at the state and place that fit this UI state (lock held)."""
        mood = self.ov.entity_state(s)
        if mood != self._mood:
            self._mood = mood
            self.entity.set_state(mood, after="idle" if mood == "completed" else None)
        self.entity.move(**self.ov.entity_place(s))

    @property
    def mood(self) -> str:
        """The entity's current state ("" in the classic style)."""
        return self.entity.state if self.entity is not None else ""

    @property
    def screen(self) -> str:
        return self._state.screen

    @property
    def state(self) -> UIState:
        return self._state

    def home(self) -> None:
        self._set(screen="home", transcript="", steps=[], speaking=False, message="")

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
        self._set(screen="answer", answer=text, answer_scroll=0, speaking=speaking, message="")

    def done_speaking(self) -> None:
        """Speech finished: the entity blooms (task completed) and settles to idle."""
        self._answer_until = time.monotonic() + ANSWER_HOLD_S
        self._set(speaking=False)

    def error(self, message: str) -> None:
        """Something failed (offline, bad key, ...): muted entity, message on screen."""
        self._answer_until = time.monotonic() + ANSWER_HOLD_S
        self._set(screen="error", message=message, speaking=False)

    # -- approval -------------------------------------------------------------
    def approval(self, prompt: str) -> None:
        """Show a question that waits for centre (approve) or menu (cancel)."""
        self.wake()
        with self._cond:
            self._approval = {"event": threading.Event(), "ok": False, "back": self._state.screen}
        self._set(screen="approval", message=prompt)

    def resolve_approval(self, ok: bool) -> bool:
        """Answer the open approval; returns False if there wasn't one."""
        with self._cond:
            ap, self._approval = self._approval, None
        if ap is None:
            return False
        ap["ok"] = ok
        back = ap["back"] if ap["back"] in ("thinking", "answer") else "home"
        self._set(screen=back, message="")
        ap["event"].set()
        return True

    def request_approval(self, prompt: str, timeout: float = 60.0) -> bool:
        """Blocking: show the approval and wait for the keys. Timeout = no."""
        self.approval(prompt)
        ap = self._approval
        if ap is None or not ap["event"].wait(timeout):
            self.resolve_approval(False)
            return False
        return bool(ap["ok"])

    def battery(self, percent: int, charging: bool = False) -> None:
        if (percent, charging) != (self._state.battery, self._state.charging):
            self._update(battery=percent, charging=charging)

    def wifi(self, up: bool) -> None:
        if up != self._state.wifi:
            self._update(wifi=up)

    def music(self, title: str, artist: str = "", playing: bool = False) -> None:
        """Now playing, from ncspot. Doesn't wake or keep the screen awake."""
        if (title, artist, playing) != (self._state.music_title, self._state.music_artist,
                                        self._state.music_playing):
            self._update(music_title=title, music_artist=artist, music_playing=playing, music_on=True)
        elif not self._state.music_on:
            self._update(music_on=True)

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
            if self.layout == "portrait":
                top = self.ov.answer_max_scroll(s.answer, s.transcript)
            else:
                top = (ov.answer_max_scroll if self.style == "entity" else answer_max_scroll)(s.answer)
            self._set(answer_scroll=max(0, min(top, s.answer_scroll + delta * SCROLL_STEP)))

    def set_level(self, brightness: float | None = None, volume: int | None = None) -> None:
        """Touch sliders: brightness 0..1 (backlight, never fully off), volume 0..100 (display only)."""
        changes: dict[str, Any] = {}
        if brightness is not None:
            changes["brightness"] = max(0.05, min(1.0, brightness))
            if self.panel is not None and hasattr(self.panel, "brightness") and self.on:
                self.panel.brightness(changes["brightness"])
        if volume is not None:
            changes["volume"] = max(0, min(100, int(volume)))
        if changes:
            self._set(**changes)

    def hit(self, x: float, y: float) -> tuple | None:
        """Touch layout: what a tap at (x, y) does on the current screen."""
        hit = getattr(self.ov, "hit", None)
        return hit(self._state, x, y) if hit else None

    def show_library(self, items: list[tuple[str, str]] | None = None) -> None:
        """Touch layout: the person's playlists to tap (None = still loading)."""
        self._set(screen="library", library=items)

    def show_bluetooth(self, devices: list[tuple[str, str, str]] | None = None, note: str | None = None) -> None:
        """Touch layout: Bluetooth audio devices to tap (connect, pair or disconnect)."""
        changes: dict[str, Any] = {"screen": "bluetooth"}
        if devices is not None:
            changes["bt_devices"] = devices
        if note is not None:
            changes["bt_note"] = note
        self._set(**changes)

    def show_status(self) -> None:
        self._set(screen="status", status_rows=self._status())

    def _backlight(self, level: float) -> None:
        if self.panel is not None and hasattr(self.panel, "brightness"):
            try:
                self.panel.brightness(level)
            except Exception:
                log.exception("backlight change failed")

    def sleep(self) -> None:
        """Until the next touch or key: entity style breathes a faint glow, classic turns the backlight off."""
        self.on = False
        self.dimmed = False
        if self.style == "entity":
            self._set(screen="sleeping")
            self._backlight(SLEEP_BACKLIGHT * self._state.brightness)
        else:
            self._backlight(0)

    def power_off(self) -> None:
        """Deepest idle stage: backlight off and no drawing until woken."""
        self.on = False
        self.off = True
        self.dimmed = False
        self._backlight(0)

    def wake(self) -> None:
        """Back to full brightness; from sleep or off this also goes home."""
        was_asleep = not self.on
        self.activity()
        if was_asleep:
            self.on = True
            self.off = False
            self._backlight(self._state.brightness)
            if self._state.screen == "sleeping" or self.style == "entity":
                if self._state.screen in ("sleeping", "home", "answer", "error"):
                    self.home()
            with self._cond:
                self._cond.notify()

    def activity(self) -> None:
        """A touch or key press: restart the idle timer and undo dimming."""
        self._idle_since = time.monotonic()
        if self.dimmed and self.on:
            self.dimmed = False
            self._backlight(self._state.brightness)

    def _idle_s(self, s: UIState) -> float:
        """Seconds the screen has been idle; 0 while something is going on."""
        if s.screen in BUSY_SCREENS or s.speaking:
            self._idle_since = time.monotonic()
            return 0.0
        idle = time.monotonic() - self._idle_since
        if s.screen == "answer":  # time to read a long answer
            lines = len(s.answer) / 40
            idle -= max(0.0, lines - 6) * READ_S_PER_LINE
        return max(0.0, idle)

    def _idle_step(self, s: UIState) -> None:
        """Dim, sleep, then switch off as idle time passes."""
        idle = self._idle_s(s)
        if self.off_s and idle >= self.off_s and not self.off:
            self.power_off()
        elif self.sleep_s and idle >= self.sleep_s and self.on:
            self.sleep()
            self._idle_since = time.monotonic() - idle  # keep counting towards off
        elif self.dim_s and idle >= self.dim_s and self.on and not self.dimmed:
            self.dimmed = True
            self._backlight(DIM_LEVEL * self._state.brightness)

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
            if s.screen in ("answer", "error") and not s.speaking and time.monotonic() > self._answer_until:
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

    def _loop_entity(self) -> None:
        """Steady frame rate: entity frame + cached overlay for the current UI state."""
        layer, layer_key = None, None
        last = time.monotonic()
        while True:
            t0 = time.monotonic()
            with self._cond:
                if self._stop:
                    return
                s = self._state
                self.entity.level = None
                if s.screen == "listening" and self.level_source is not None:
                    try:
                        self.entity.level = float(self.level_source())
                    except Exception:
                        self.entity.level = None
                self.entity.update(t0 - last)
            last = t0
            if s.screen in ("answer", "error") and not s.speaking and t0 > self._answer_until:
                self.home()
                continue
            self._idle_step(s)
            if self.off:  # nothing to draw until something wakes us
                with self._cond:
                    if not self._stop:
                        self._cond.wait(timeout=1.0)
                last = time.monotonic()
                continue
            key = (repr(replace(s, levels=[], now=None)), time.strftime("%H:%M"))
            if key != layer_key:
                layer, layer_key = self.ov.render_overlay(s), key
            img = self.ov.compose(self.entity.render(), layer)
            if self.touch_marks.active():
                self.touch_marks.draw(img)
            self.frames += 1
            self._show(img)
            fps = SLEEP_FPS if s.screen == "sleeping" else self.fps
            wait = 1.0 / fps - (time.monotonic() - t0)
            if wait > 0:
                with self._cond:
                    if not self._stop:
                        self._cond.wait(timeout=wait)

    def _draw(self, s: UIState) -> None:
        img = render(s)
        frame = img.tobytes()
        if frame == self._last_frame:
            return
        self._last_frame = frame
        self.frames += 1
        if self.on:
            self._show(img)

    def _show(self, img) -> None:
        if self.panel is None:
            return
        try:
            self.panel.show(img)
        except Exception:  # never let the screen take the agent down, but say so loudly
            self.failures += 1
            if self.failures == 1 or self.failures % 100 == 0:
                log.exception("screen update failed (%d so far): the screen may be blank", self.failures)
            return
        if not self._drawn:
            self._drawn = True
            log.warning("screen: first frame drawn")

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
    """kind: "off", "st7789" (the SPI panel) or "png:<file>" (save frames, for laptops).

    PI_AGENT_SCREEN_STYLE = entity (default) | classic; PI_AGENT_SCREEN_FPS (default 15).
    """
    import os

    if not kind or kind == "off":
        log.warning("screen: off (PI_AGENT_SCREEN is %r)", kind or "unset")
        return None
    style = os.environ.get("PI_AGENT_SCREEN_STYLE", "entity") or "entity"
    portrait = kind in ("st7796", "png-portrait") or kind.startswith("png-portrait:")
    fps = float(os.environ.get("PI_AGENT_SCREEN_FPS", DEFAULT_FPS) or DEFAULT_FPS)
    if kind.startswith("png:"):
        return Display(PngPanel(Path(kind[4:])), status, style=style, fps=fps)
    if kind.startswith("png-portrait:"):
        return Display(PngPanel(Path(kind.split(":", 1)[1])), status, style="entity", fps=fps, layout="portrait")
    if kind in ("st7789", "st7796"):
        from .st7789 import ST7789, ST7796

        e = os.environ.get
        cls = ST7796 if portrait else ST7789
        # PI_AGENT_SCREEN_PINS=header: the 3.5inch (F) plugged straight onto the 40-pin header
        header = e("PI_AGENT_SCREEN_PINS") == "header"
        pins = dict(
            dc=int(e("PI_AGENT_SCREEN_DC", "22" if header else "25")),
            rst=int(e("PI_AGENT_SCREEN_RST", "27" if header else "24")),
            backlight=int(e("PI_AGENT_SCREEN_BL", "18" if header else "12")),
        )
        where = (f"{kind.upper()} on {'header' if header else 'cable'} pins: "
                 f"DC GPIO{pins['dc']}, RST GPIO{pins['rst']}, backlight GPIO{pins['backlight']}, CS CE0")
        try:
            panel = cls(
                **pins,
                rotation=int(e("PI_AGENT_SCREEN_ROTATION", "0" if portrait else "90")),
                mirror=e("PI_AGENT_SCREEN_MIRROR") == "1",
                bgr=e("PI_AGENT_SCREEN_BGR") == "1",
                invert=e("PI_AGENT_SCREEN_INVERT") != "0",
                tuned=e("PI_AGENT_SCREEN_TUNED") != "0",
            )
        except Exception as exc:
            log.error("screen failed to start (%s): %s", where, exc)
            raise SystemExit(f"screen failed to start ({where}): {exc}") from exc
        log.warning("screen: %s, %d fps", where, fps)
        if portrait:
            return Display(panel, status, style="entity", fps=fps, layout="portrait")
        return Display(panel, status, style=style, fps=fps)
    raise SystemExit(f"Unknown PI_AGENT_SCREEN {kind!r}: use off, st7789, st7796 or png:<file>")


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
