"""Front-panel buttons. Centre = push-to-talk (hold to speak, release to send)."""

from __future__ import annotations

from typing import Callable

# BCM pin numbers, see docs/hardware-plan.md section 6.
PINS = {"menu": 5, "back": 6, "forward": 13, "play": 16, "centre": 26}


class Buttons:
    def __init__(self, only: tuple[str, ...] | None = None) -> None:
        from gpiozero import Button

        names = only or tuple(PINS)
        self._buttons = {name: Button(PINS[name], pull_up=True, bounce_time=0.03) for name in names}

    def on_talk(self, pressed: Callable[[], None], released: Callable[[], None]) -> None:
        self._buttons["centre"].when_pressed = pressed
        self._buttons["centre"].when_released = released

    def on(self, name: str, pressed: Callable[[], None]) -> None:
        self._buttons[name].when_pressed = pressed
