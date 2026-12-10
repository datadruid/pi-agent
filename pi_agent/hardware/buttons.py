"""Front-panel buttons. Centre = push-to-talk (hold to speak, release to send)."""

from __future__ import annotations

import logging
import os
from typing import Callable

log = logging.getLogger(__name__)

# BCM pin numbers, see docs/hardware-plan.md section 6. GPIO16 is taken by the
# googlevoicehat overlay (amp SD_MODE), so play lives on GPIO27.
PINS = {"menu": 5, "back": 6, "forward": 13, "play": 27, "centre": 26}


class Buttons:
    def __init__(self, only: tuple[str, ...] | None = None) -> None:
        self._buttons = {}
        if os.environ.get("PI_AGENT_BUTTONS", "on").lower() in ("off", "0", "no", "none"):
            return  # touchscreen-only build: no physical keys
        from gpiozero import Button

        for name in only or tuple(PINS):
            try:
                self._buttons[name] = Button(PINS[name], pull_up=True, bounce_time=0.03)
            except Exception as exc:  # pin claimed by an overlay or another process
                if name == "centre":
                    raise
                log.warning("button %s on GPIO%d unavailable: %s", name, PINS[name], exc)

    def on_talk(self, pressed: Callable[[], None], released: Callable[[], None]) -> None:
        if "centre" not in self._buttons:
            return
        self._buttons["centre"].when_pressed = pressed
        self._buttons["centre"].when_released = released

    def on(self, name: str, pressed: Callable[[], None]) -> None:
        if name in self._buttons:
            self._buttons[name].when_pressed = pressed
