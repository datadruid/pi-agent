"""A soft glowing smudge where the finger is, fading out after it lifts."""

from __future__ import annotations

import threading
import time
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFilter

FADE_S = 0.5
RADIUS = 26


@lru_cache(maxsize=None)
def _sprite() -> Image.Image:
    size = RADIUS * 4
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    c = size // 2
    d.ellipse((c - RADIUS, c - RADIUS, c + RADIUS, c + RADIUS), fill=(170, 225, 255, 150))
    d.ellipse((c - RADIUS // 3, c - RADIUS // 3, c + RADIUS // 3, c + RADIUS // 3), fill=(255, 255, 255, 200))
    return img.filter(ImageFilter.GaussianBlur(RADIUS / 2.2))


@lru_cache(maxsize=16)
def _faded(level: int) -> Image.Image:
    s = _sprite()
    if level >= 10:
        return s
    r, g, b, a = s.split()
    return Image.merge("RGBA", (r, g, b, a.point(lambda v: v * level // 10)))


class TouchMarks:
    """Thread-safe: the touch thread calls point(), the drawing thread calls draw()."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._down: tuple[int, int] | None = None
        self._fading: list[tuple[int, int, float]] = []

    def point(self, p: tuple[int, int] | None) -> None:
        with self._lock:
            if p is None and self._down is not None:
                self._fading.append((*self._down, time.monotonic()))
            self._down = p

    def active(self) -> bool:
        return self._down is not None or bool(self._fading)

    def draw(self, img: Image.Image) -> Image.Image:
        now = time.monotonic()
        with self._lock:
            self._fading = [f for f in self._fading if now - f[2] < FADE_S]
            marks = [(x, y, max(1, round(10 * (1 - (now - t) / FADE_S)))) for x, y, t in self._fading]
            if self._down is not None:
                marks.append((*self._down, 10))
        off = RADIUS * 2
        for x, y, level in marks:
            sprite = _faded(level)
            img.paste(sprite, (int(x) - off, int(y) - off), sprite)
        return img
