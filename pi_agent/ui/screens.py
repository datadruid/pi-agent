"""Draw the UI screens (see the design canvas) as 320x240 Pillow images.

Pure drawing, no hardware: render(UIState) -> Image. Easy to test on a laptop.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H = 320, 240
# Colour themes. "light" suits a white iPod, "dark" a black one.
THEMES = {
    "dark": dict(
        BG=(11, 12, 14), FG=(242, 239, 232), MUTED=(163, 160, 154), DIM=(110, 107, 102),
        LINE=(30, 32, 36), ACCENT=(255, 181, 71), ACCENT_TEXT=(255, 181, 71),
        ON_ACCENT=(23, 19, 11), GOOD=(127, 200, 169),
    ),
    "light": dict(
        BG=(246, 245, 242), FG=(28, 28, 30), MUTED=(96, 94, 90), DIM=(150, 147, 142),
        LINE=(224, 221, 215), ACCENT=(240, 158, 40), ACCENT_TEXT=(168, 98, 0),
        ON_ACCENT=(28, 22, 12), GOOD=(30, 135, 95),
    ),
}
BG = FG = MUTED = DIM = LINE = ACCENT = ACCENT_TEXT = ON_ACCENT = GOOD = (0, 0, 0)
THEME = ""


def set_theme(name: str) -> None:
    """Switch every screen's colours: "light" or "dark"."""
    global THEME
    if name not in THEMES:
        raise ValueError(f"unknown theme {name!r}: use {', '.join(THEMES)}")
    globals().update(THEMES[name])
    THEME = name


def _mix(a, b, t: float):
    return tuple(round(a[k] + (b[k] - a[k]) * t) for k in range(3))


set_theme(__import__("os").environ.get("PI_AGENT_SCREEN_THEME", "light"))
BAR_H = 22
FOOT_H = 30

MENU_ITEMS = ["Ask Claude", "New conversation", "Status", "Screen off"]

_FONT_DIRS = [
    Path(__file__).parent / "fonts",  # bundled Inter subset (OFL), so the Pi needs no font package
    Path("/usr/share/fonts/opentype/inter"),
    Path("/usr/share/fonts/truetype/inter"),
]
_WEIGHTS = {400: "Regular", 500: "Medium", 600: "SemiBold", 700: "Bold"}


@lru_cache(maxsize=None)
def font(size: int, weight: int = 400) -> ImageFont.FreeTypeFont:
    """Bundled Inter, else system Inter, else DejaVu Sans, else Pillow's default."""
    for d in _FONT_DIRS:
        for ext in ("otf", "ttf"):
            p = d / f"Inter-{_WEIGHTS[weight]}.{ext}"
            if p.is_file():
                return ImageFont.truetype(str(p), size)
    dv = "DejaVuSans-Bold.ttf" if weight >= 600 else "DejaVuSans.ttf"
    try:
        return ImageFont.truetype(f"/usr/share/fonts/truetype/dejavu/{dv}", size)
    except OSError:
        return ImageFont.load_default(size)


@dataclass
class UIState:
    screen: str = "home"  # home | listening | thinking | answer | menu | status | approval | error | sleeping
    battery: int = 100
    charging: bool = False
    wifi: bool = True
    transcript: str = ""  # what the mic heard so far / the question
    steps: list[tuple[str, bool]] = field(default_factory=list)  # (label, done)
    answer: str = ""
    answer_scroll: int = 0  # in pixels
    speaking: bool = False
    menu_sel: int = 0
    levels: list[float] = field(default_factory=lambda: [0.2] * 10)  # mic levels 0..1
    status_rows: list[tuple[str, str]] = field(default_factory=list)
    now: float | None = None  # epoch seconds, for tests
    message: str = ""  # approval question or error text
    brightness: float = 1.0  # touch layout's sliders
    volume: int = 60
    music_title: str = ""  # now playing (ncspot), empty when nothing
    music_artist: str = ""
    music_playing: bool = False
    music_on: bool = False  # music set up (PI_AGENT_MUSIC); hides the Music panel when off
    library: list[tuple[str, str]] | None = None  # (name, uri) playlists; None while loading
    bt_devices: list[tuple[str, str, str]] = field(default_factory=list)  # (name, mac, connected|paired|new)
    bt_note: str = ""  # Searching… / Connecting… / result


def wrap(text: str, f: ImageFont.FreeTypeFont, width: int) -> list[str]:
    lines: list[str] = []
    for para in text.split("\n"):
        line = ""
        for word in para.split():
            trial = f"{line} {word}".strip()
            if f.getlength(trial) <= width or not line:
                line = trial
            else:
                lines.append(line)
                line = word
        lines.append(line)
    return lines


def _centred(d: ImageDraw.ImageDraw, y: int, text: str, f, fill) -> None:
    d.text(((W - f.getlength(text)) / 2, y), text, font=f, fill=fill)


def _status_bar(d: ImageDraw.ImageDraw, s: UIState, title: str) -> None:
    f = font(11, 600)
    d.text((10, BAR_H / 2), title, font=f, fill=MUTED, anchor="lm")
    # battery icon at the right edge
    bx, by = W - 30, 6
    d.rounded_rectangle((bx, by, bx + 20, by + 10), radius=2, outline=MUTED, width=1)
    d.rectangle((bx + 21, by + 3, bx + 22, by + 7), fill=MUTED)
    fill_w = round(16 * max(0, min(100, s.battery)) / 100)
    if fill_w:
        colour = GOOD if s.charging else (ACCENT_TEXT if s.battery <= 15 else FG)
        d.rectangle((bx + 2, by + 2, bx + 1 + fill_w, by + 8), fill=colour)
    pct = f"{s.battery}%"
    px = bx - 6 - f.getlength(pct)
    d.text((px, BAR_H / 2), pct, font=f, fill=MUTED, anchor="lm")
    # wifi: two arcs and a dot, or a slashed version when offline
    wx, wy = px - 18, 6
    col = MUTED if s.wifi else DIM
    d.arc((wx, wy, wx + 12, wy + 12), 220, 320, fill=col, width=1)
    d.arc((wx + 3, wy + 4, wx + 9, wy + 10), 220, 320, fill=col, width=1)
    d.ellipse((wx + 5, wy + 8, wx + 7, wy + 10), fill=col)
    if not s.wifi:
        d.line((wx, wy + 10, wx + 12, wy), fill=ACCENT_TEXT, width=1)
    d.line((0, BAR_H - 1, W, BAR_H - 1), fill=LINE)


def _footer(d: ImageDraw.ImageDraw, text: str) -> None:
    _centred(d, H - FOOT_H + 8, text, font(12), MUTED)


def _home(d, s: UIState) -> None:
    now = time.localtime(s.now if s.now is not None else time.time())
    _status_bar(d, s, "Pi agent")
    clock = time.strftime("%H:%M", now)
    _centred(d, 62, clock, font(60, 600), FG)
    date = time.strftime("%A %-d %B", now)
    _centred(d, 132, date, font(13), MUTED)
    cx, cy = W // 2, 170
    d.ellipse((cx - 12, cy - 12, cx + 12, cy + 12), fill=_mix(BG, ACCENT, 0.25))
    d.ellipse((cx - 7, cy - 7, cx + 7, cy + 7), fill=ACCENT)
    f = font(12)
    text = "Hold centre to talk"
    tw = f.getlength(text) + 18
    x = (W - tw) / 2
    d.ellipse((x, H - 21, x + 11, H - 10), outline=MUTED, width=1)
    d.text((x + 18, H - FOOT_H + 8), text, font=f, fill=MUTED)


def _listening(d, s: UIState) -> None:
    _status_bar(d, s, "Listening")
    n = len(s.levels)
    x = (W - (n * 5 + (n - 1) * 4)) / 2
    for lvl in s.levels:
        h = 8 + 48 * max(0.0, min(1.0, lvl))
        d.rounded_rectangle((x, 82 - h / 2, x + 5, 82 + h / 2), radius=2, fill=ACCENT)
        x += 9
    f = font(15)
    text = f"“{s.transcript}…”" if s.transcript else "Go ahead…"
    lines = wrap(text, f, W - 36)[-3:]
    y = 124
    for line in lines:
        _centred(d, y, line, f, FG)
        y += 21
    _footer(d, "Release to send · Menu to cancel")


def _thinking(d, s: UIState) -> None:
    _status_bar(d, s, "Thinking")
    phase = int((s.now if s.now is not None else time.time()) * 3) % 3
    for i in range(3):
        a = (1.0, 0.6, 0.3)[(i - phase) % 3]
        col = tuple(round(BG[k] + (ACCENT[k] - BG[k]) * a) for k in range(3))
        d.ellipse((20 + i * 13, 50, 28 + i * 13, 58), fill=col)
    d.text((66, 54), "Working on it", font=font(17, 600), fill=FG, anchor="lm")
    y = 76
    f = font(13)
    if s.transcript:
        for line in wrap(f"You: “{s.transcript}”", f, W - 40)[:2]:
            d.text((20, y), line, font=f, fill=MUTED)
            y += 17
    y += 8
    for label, done in s.steps[-4:]:
        if done:
            d.line((21, y + 8, 24, y + 11), fill=GOOD, width=2)
            d.line((24, y + 11, 30, y + 4), fill=GOOD, width=2)
            d.text((38, y), label, font=f, fill=MUTED)
        else:
            d.ellipse((22, y + 4, 30, y + 12), outline=ACCENT_TEXT, width=2)
            d.text((38, y), label, font=f, fill=FG)
        y += 20
    _footer(d, "Menu to cancel")


ANSWER_LINE_H = 22
ANSWER_TOP = BAR_H + 30
ANSWER_VIEW_H = H - FOOT_H - ANSWER_TOP


def _answer_lines(text: str) -> list[str]:
    return wrap(text, font(16), W - 14 - 22)


def answer_max_scroll(text: str) -> int:
    return max(0, len(_answer_lines(text)) * ANSWER_LINE_H - ANSWER_VIEW_H)


def _answer(d, img: Image.Image, s: UIState) -> None:
    f = font(16)
    lines = _answer_lines(s.answer)
    line_h = ANSWER_LINE_H
    top = ANSWER_TOP
    view_h = ANSWER_VIEW_H
    # draw the text onto its own layer so scrolled lines are clipped cleanly
    layer = Image.new("RGB", (W, view_h), BG)
    ld = ImageDraw.Draw(layer)
    for i, line in enumerate(lines):
        y = i * line_h - s.answer_scroll
        if -line_h < y < view_h:
            ld.text((14, y), line, font=f, fill=FG)
    img.paste(layer, (0, top))
    _status_bar(d, s, "Claude")
    if s.speaking:
        x, y = 14, BAR_H + 10
        d.polygon([(x, y + 3), (x + 3, y + 3), (x + 6, y), (x + 6, y + 10), (x + 3, y + 7), (x, y + 7)],
                  fill=ACCENT_TEXT)
        d.arc((x + 4, y + 1, x + 12, y + 9), 300, 60, fill=ACCENT_TEXT, width=1)
        d.text((x + 18, y + 5), "SPEAKING", font=font(11, 600), fill=ACCENT_TEXT, anchor="lm")
    total = len(lines) * line_h
    if total > view_h:
        d.rounded_rectangle((W - 9, top, W - 6, top + view_h), radius=1, fill=LINE)
        th = max(16, view_h * view_h // total)
        ty = top + (view_h - th) * min(1, s.answer_scroll / max(1, total - view_h))
        d.rounded_rectangle((W - 9, ty, W - 6, ty + th), radius=1, fill=DIM)
    _footer(d, "Back / forward to scroll" if len(lines) * line_h > view_h else "Hold centre to reply")


def _menu(d, s: UIState) -> None:
    _status_bar(d, s, "Menu")
    f_on, f_off = font(16, 600), font(16, 500)
    y = BAR_H + 4
    for i, item in enumerate(MENU_ITEMS):
        on = i == s.menu_sel
        if on:
            d.rounded_rectangle((6, y, W - 6, y + 33), radius=6, fill=ACCENT)
        d.text((16, y + 17), item, font=f_on if on else f_off, fill=ON_ACCENT if on else FG, anchor="lm")
        col = ON_ACCENT if on else DIM
        cx = W - 20
        d.line((cx, y + 12, cx + 5, y + 17, cx, y + 22), fill=col, width=2)
        y += 34


def _status(d, s: UIState) -> None:
    _status_bar(d, s, "Status")
    rows = s.status_rows or [
        ("Battery", f"{s.battery}%" + (" · charging" if s.charging else "")),
        ("Wi-Fi", "Connected" if s.wifi else "Offline"),
    ]
    f = font(13)
    y = BAR_H + 6
    for i, (k, v) in enumerate(rows[:6]):
        d.text((14, y + 15), k, font=f, fill=MUTED, anchor="lm")
        d.text((W - 14, y + 15), v, font=f, fill=FG, anchor="rm")
        if i < len(rows) - 1:
            d.line((14, y + 29, W - 14, y + 29), fill=LINE)
        y += 30


def _message(d, s: UIState) -> None:
    approval = s.screen == "approval"
    _status_bar(d, s, "Needs your OK" if approval else "Problem")
    f = font(16)
    y = 80
    for line in wrap(s.message, f, W - 36)[:4]:
        _centred(d, y, line, f, FG)
        y += 22
    _footer(d, "Centre: approve · Menu: cancel" if approval else "Hold centre to try again")


def render(s: UIState) -> Image.Image:
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    if s.screen == "sleeping":
        return Image.new("RGB", (W, H), (0, 0, 0))
    if s.screen in ("approval", "error"):
        _message(d, s)
    elif s.screen == "answer":
        _answer(d, img, s)
    else:
        {
            "home": _home,
            "listening": _listening,
            "thinking": _thinking,
            "menu": _menu,
            "status": _status,
        }[s.screen](d, s)
    return img
