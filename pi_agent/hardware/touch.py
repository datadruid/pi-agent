"""Capacitive touch: the GT911 on the Waveshare 3.5inch RPi LCD (F), plus gestures.

GT911 talks I2C (address 0x5D, or 0x14 depending on how it was reset). We poll it
from a thread, so the INT pin is only used during reset to pick the address.

Gestures turns raw touch points into what the UI needs:
- tap(x, y)              quick touch and release
- hold_start(x, y)       finger held still (hold to talk)
- hold_end()             finger lifted after a hold
- swipe(direction, x, y) "up" / "down" / "left" / "right", with where it started
"""

from __future__ import annotations

import fcntl
import logging
import os
import threading
import time
from typing import Callable

log = logging.getLogger(__name__)

I2C_SLAVE = 0x0703
STATUS_REG = 0x814E
POINTS_REG = 0x814F  # 8 bytes per point: track id, x lo, x hi, y lo, y hi, size lo, size hi, -

HOLD_S = 0.35  # still for this long = a hold
MOVE_PX = 24  # moved further than this = a swipe, not a tap or hold


class GT911:
    def __init__(self, bus: int = 1, int_pin: int | None = 23, rst_pin: int | None = 17,
                 width: int = 320, height: int = 480, flip_x: bool = False, flip_y: bool = False,
                 swap_xy: bool = False) -> None:
        self.width, self.height = width, height
        self.flip_x, self.flip_y, self.swap_xy = flip_x, flip_y, swap_xy
        self._reset(int_pin, rst_pin)
        self._fd = os.open(f"/dev/i2c-{bus}", os.O_RDWR)
        self.addr = None
        for addr in (0x5D, 0x14):
            try:
                fcntl.ioctl(self._fd, I2C_SLAVE, addr)
                self._read(STATUS_REG, 1)
                self.addr = addr
                break
            except OSError:
                continue
        if self.addr is None:
            os.close(self._fd)
            raise OSError("GT911 touch controller not found at 0x5D or 0x14")
        log.info("GT911 touch at 0x%02X", self.addr)

    @staticmethod
    def _reset(int_pin: int | None, rst_pin: int | None) -> None:
        """Reset with INT low, which selects address 0x5D, then let INT float."""
        if rst_pin is None:
            return
        from gpiozero import DigitalOutputDevice

        rst = DigitalOutputDevice(rst_pin, initial_value=False)
        intr = DigitalOutputDevice(int_pin, initial_value=False) if int_pin is not None else None
        time.sleep(0.01)
        rst.on()
        time.sleep(0.06)
        if intr is not None:
            intr.close()  # back to an input
        time.sleep(0.05)
        rst.close()  # the pin floats high on the board's pull-up

    def _read(self, reg: int, n: int) -> bytes:
        os.write(self._fd, bytes((reg >> 8, reg & 0xFF)))
        return os.read(self._fd, n)

    def _write(self, reg: int, *data: int) -> None:
        os.write(self._fd, bytes((reg >> 8, reg & 0xFF, *data)))

    def points(self) -> list[tuple[int, int]] | None:
        """Touch points in screen pixels, [] when nothing touches, None when there's no new data."""
        status = self._read(STATUS_REG, 1)[0]
        if not status & 0x80:
            return None
        n = min(status & 0x0F, 5)
        raw = self._read(POINTS_REG, 8 * n) if n else b""
        self._write(STATUS_REG, 0)
        out = []
        for i in range(n):
            p = raw[i * 8: i * 8 + 8]
            x, y = p[1] | p[2] << 8, p[3] | p[4] << 8
            out.append(self._map(x, y))
        return out

    def _map(self, x: int, y: int) -> tuple[int, int]:
        if self.swap_xy:
            x, y = y, x
        if self.flip_x:
            x = self.width - 1 - x
        if self.flip_y:
            y = self.height - 1 - y
        return max(0, min(self.width - 1, x)), max(0, min(self.height - 1, y))

    def close(self) -> None:
        os.close(self._fd)


class Gestures:
    """Feed it the first touch point (or None when lifted) with a time; it calls back."""

    def __init__(self, tap: Callable[[int, int], None] | None = None,
                 hold_start: Callable[[int, int], None] | None = None,
                 hold_end: Callable[[], None] | None = None,
                 swipe: Callable[[str, int, int], None] | None = None) -> None:
        self.tap, self.hold_start, self.hold_end, self.swipe = tap, hold_start, hold_end, swipe
        self._down: tuple[float, int, int] | None = None
        self._last = (0, 0)
        self._moved = False
        self._holding = False

    def feed(self, point: tuple[int, int] | None, now: float) -> None:
        if point is not None:
            x, y = point
            if self._down is None:
                self._down = (now, x, y)
                self._moved = self._holding = False
            t0, x0, y0 = self._down
            self._last = (x, y)
            if abs(x - x0) > MOVE_PX or abs(y - y0) > MOVE_PX:
                self._moved = True
            if not self._moved and not self._holding and now - t0 >= HOLD_S:
                self._holding = True
                if self.hold_start:
                    self.hold_start(x0, y0)
            return
        if self._down is None:
            return
        t0, x0, y0 = self._down
        self._down = None
        if self._holding:
            if self.hold_end:
                self.hold_end()
        elif self._moved:
            dx, dy = self._last[0] - x0, self._last[1] - y0
            if abs(dy) >= abs(dx):
                direction = "down" if dy > 0 else "up"
            else:
                direction = "right" if dx > 0 else "left"
            if self.swipe:
                self.swipe(direction, x0, y0)
        elif self.tap:
            self.tap(x0, y0)


class TouchInput:
    """Polls the GT911 at ~60 Hz in a thread and drives a Gestures."""

    def __init__(self, panel: GT911, gestures: Gestures, hz: float = 60,
                 point: Callable[[tuple[int, int] | None], None] | None = None,
                 slow: Callable[[], bool] | None = None, slow_hz: float = 10) -> None:
        self.panel, self.gestures, self.period = panel, gestures, 1.0 / hz
        self.point = point  # raw finger position every tick (None = lifted), for on-screen feedback
        self.slow, self.slow_period = slow, 1.0 / slow_hz  # poll less often while the screen sleeps
        self._stop = threading.Event()
        self._lifted_at: float | None = None
        self._thread = threading.Thread(target=self._loop, name="touch", daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        current: tuple[int, int] | None = None
        while not self._stop.is_set():
            try:
                pts = self.panel.points()
            except OSError:
                log.exception("touch read failed")
                time.sleep(0.5)
                continue
            now = time.monotonic()
            if pts is not None:
                current = pts[0] if pts else None
            # GT911 only reports changes; a held finger repeats its point, and a lift
            # reports zero points. Feed every tick so holds are timed.
            try:
                if self.point is not None:
                    self.point(current)
                self.gestures.feed(current, now)
            except Exception:
                log.exception("touch handler failed")
            asleep = current is None and self.slow is not None and self.slow()
            time.sleep(self.slow_period if asleep else self.period)

    def close(self) -> None:
        self._stop.set()
        self._thread.join(timeout=1)
        self.panel.close()


def build_touch(width: int, height: int, point=None, slow=None, **handlers) -> TouchInput | None:
    """GT911 from env settings (PI_AGENT_TOUCH=gt911); None if off or not found."""
    e = os.environ.get
    if e("PI_AGENT_TOUCH", "") != "gt911":
        return None
    try:
        panel = GT911(
            bus=int(e("PI_AGENT_TOUCH_BUS", "1")),
            int_pin=int(e("PI_AGENT_TOUCH_INT", "4" if e("PI_AGENT_SCREEN_PINS") == "header" else "23")),
            rst_pin=int(e("PI_AGENT_TOUCH_RST", "17")),
            width=width, height=height,
            flip_x=e("PI_AGENT_TOUCH_FLIP_X") == "1",
            flip_y=e("PI_AGENT_TOUCH_FLIP_Y") == "1",
            swap_xy=e("PI_AGENT_TOUCH_SWAP_XY") == "1",
        )
    except OSError as exc:
        log.warning("touch screen unavailable: %s", exc)
        return None
    return TouchInput(panel, Gestures(**handlers), point=point, slow=slow)
