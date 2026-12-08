"""Text and menus drawn over the animated entity (the "entity" screen style).

Each screen is a transparent RGBA layer: white text with a soft shadow, and
translucent dark panels where there is a lot to read. The display pastes the
layer onto every entity frame, and only redraws the layer when the UI state
changes (or the clock's minute ticks over).

Also decides, for each UI state, which entity state fits and where on the
screen the entity should sit.
"""

from __future__ import annotations

import time

from PIL import Image, ImageDraw

from .screens import MENU_ITEMS, W, H, UIState, font, wrap

FG = (244, 244, 250, 255)
MUTED = (182, 190, 215, 255)
DIM = (120, 128, 155, 255)
SHADOW = (0, 0, 12, 170)
PANEL = (6, 8, 24, 168)
HILITE = (255, 255, 255, 46)
ACCENT = (110, 205, 255, 255)
WARN = (255, 182, 80, 255)
GOOD = (90, 225, 160, 255)
BAR_H = 22

ANSWER_TOP = 66
ANSWER_BOTTOM = H - 26
ANSWER_LINE_H = 21
ANSWER_VIEW_H = ANSWER_BOTTOM - ANSWER_TOP - 8


def _answer_lines(text: str) -> list[str]:
    return wrap(text, font(16), W - 24 - 22)


def answer_max_scroll(text: str) -> int:
    return max(0, len(_answer_lines(text)) * ANSWER_LINE_H - ANSWER_VIEW_H)


# -- what the entity does on each screen ------------------------------------
def entity_state(s: UIState) -> str:
    """The entity's state for a UI state. "completed" is a one-shot that settles to idle."""
    if s.screen == "sleeping":
        return "sleeping"
    if s.screen in ("approval", "error", "listening", "thinking"):
        if s.screen == "thinking" and s.steps and not s.steps[-1][1]:
            return "working"
        return s.screen
    if s.screen == "answer":
        return "speaking" if s.speaking else "completed"
    if s.screen == "home" and not s.wifi:
        return "error"
    return "idle"


def entity_place(s: UIState) -> dict:
    """Where the entity sits: centre, size and brightness, per screen."""
    if s.screen == "answer":
        return dict(cx=W / 2, cy=34, radius_scale=0.5, dim=1.0)
    if s.screen in ("menu", "status"):
        return dict(cx=W - 40, cy=H - 30, radius_scale=0.9, dim=0.55)
    if s.screen in ("listening", "thinking", "approval", "error"):
        return dict(cx=W / 2, cy=98, radius_scale=None, dim=None)
    return dict(cx=W / 2, cy=112, radius_scale=None, dim=None)


# -- drawing helpers ----------------------------------------------------------
def _text(d: ImageDraw.ImageDraw, xy, text: str, f, fill=FG, anchor: str = "la") -> None:
    x, y = xy
    d.text((x + 1, y + 1), text, font=f, fill=SHADOW, anchor=anchor)
    d.text((x, y), text, font=f, fill=fill, anchor=anchor)


def _centred(d, y: float, text: str, f, fill=FG) -> None:
    _text(d, (W / 2, y), text, f, fill, anchor="ma")


def _status_bar(d: ImageDraw.ImageDraw, s: UIState, title: str) -> None:
    f = font(11, 600)
    _text(d, (10, BAR_H / 2), title, f, MUTED, anchor="lm")
    bx, by = W - 30, 6
    d.rounded_rectangle((bx, by, bx + 20, by + 10), radius=2, outline=MUTED, width=1)
    d.rectangle((bx + 21, by + 3, bx + 22, by + 7), fill=MUTED)
    fill_w = round(16 * max(0, min(100, s.battery)) / 100)
    if fill_w:
        colour = GOOD if s.charging else (WARN if s.battery <= 15 else FG)
        d.rectangle((bx + 2, by + 2, bx + 1 + fill_w, by + 8), fill=colour)
    pct = f"{s.battery}%"
    px = bx - 6 - f.getlength(pct)
    _text(d, (px, BAR_H / 2), pct, f, MUTED, anchor="lm")
    wx, wy = px - 18, 6
    col = MUTED if s.wifi else DIM
    d.arc((wx, wy, wx + 12, wy + 12), 220, 320, fill=col, width=1)
    d.arc((wx + 3, wy + 4, wx + 9, wy + 10), 220, 320, fill=col, width=1)
    d.ellipse((wx + 5, wy + 8, wx + 7, wy + 10), fill=col)
    if not s.wifi:
        d.line((wx, wy + 10, wx + 12, wy), fill=WARN, width=1)


def _footer(d, text: str) -> None:
    _centred(d, H - 20, text, font(12), MUTED)


def _lines_below(d, text: str, y: float, size: int = 15, max_lines: int = 2, fill=FG, last: bool = False) -> None:
    f = font(size)
    lines = wrap(text, f, W - 36)
    lines = lines[-max_lines:] if last else lines[:max_lines]
    for line in lines:
        _centred(d, y, line, f, fill)
        y += size + 6


# -- screens ------------------------------------------------------------------
def _home(d, s: UIState) -> None:
    now = time.localtime(s.now if s.now is not None else time.time())
    _status_bar(d, s, time.strftime("%H:%M", now))
    if not s.wifi:
        _centred(d, 186, "Offline", font(14, 600), WARN)
    _footer(d, "Hold centre to talk")


def _listening(d, s: UIState) -> None:
    _status_bar(d, s, "Listening")
    text = f"“{s.transcript}…”" if s.transcript else "Go ahead…"
    _lines_below(d, text, 172, max_lines=2, last=True)
    _footer(d, "Release to send · Menu to cancel")


def _thinking(d, s: UIState) -> None:
    _status_bar(d, s, "Thinking")
    if s.steps:
        label, done = s.steps[-1]
        _centred(d, 170, label + ("" if done else "…"), font(15, 600), FG)
    elif s.transcript:
        _lines_below(d, f"“{s.transcript}”", 166, size=14, fill=MUTED)
    _footer(d, "Menu to cancel")


def _answer(d, img: Image.Image, s: UIState) -> None:
    _status_bar(d, s, "Claude")
    d.rounded_rectangle((6, ANSWER_TOP, W - 6, ANSWER_BOTTOM), radius=10, fill=PANEL)
    f = font(16)
    lines = _answer_lines(s.answer)
    view_top = ANSWER_TOP + 4
    layer = Image.new("RGBA", (W, ANSWER_VIEW_H), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    for i, line in enumerate(lines):
        y = i * ANSWER_LINE_H - s.answer_scroll
        if -ANSWER_LINE_H < y < ANSWER_VIEW_H:
            ld.text((16, y), line, font=f, fill=FG)
    img.alpha_composite(layer, (0, view_top))
    total = len(lines) * ANSWER_LINE_H
    if total > ANSWER_VIEW_H:
        top, vh = view_top, ANSWER_VIEW_H
        th = max(16, vh * vh // total)
        ty = top + (vh - th) * min(1, s.answer_scroll / max(1, total - vh))
        d.rounded_rectangle((W - 15, ty, W - 12, ty + th), radius=1, fill=DIM)
    if s.speaking:
        foot = "Speaking…"
    elif total > ANSWER_VIEW_H:
        foot = "Back / forward to scroll"
    else:
        foot = "Hold centre to reply"
    _footer(d, foot)


def _menu(d, s: UIState) -> None:
    _status_bar(d, s, "Menu")
    top = BAR_H + 4
    d.rounded_rectangle((6, top, W - 6, top + 34 * len(MENU_ITEMS) + 4), radius=10, fill=PANEL)
    y = top + 2
    for i, item in enumerate(MENU_ITEMS):
        on = i == s.menu_sel
        if on:
            d.rounded_rectangle((10, y + 1, W - 10, y + 33), radius=7, fill=HILITE)
            d.rounded_rectangle((10, y + 8, 13, y + 26), radius=1, fill=ACCENT)
        d.text((22, y + 17), item, font=font(16, 600 if on else 500), fill=FG if on else MUTED, anchor="lm")
        cx = W - 26
        d.line((cx, y + 12, cx + 5, y + 17, cx, y + 22), fill=ACCENT if on else DIM, width=2)
        y += 34


def _status(d, s: UIState) -> None:
    _status_bar(d, s, "Status")
    rows = s.status_rows or [
        ("Battery", f"{s.battery}%" + (" · charging" if s.charging else "")),
        ("Wi-Fi", "Connected" if s.wifi else "Offline"),
    ]
    rows = rows[:6]
    top = BAR_H + 4
    d.rounded_rectangle((6, top, W - 6, top + 30 * len(rows) + 4), radius=10, fill=PANEL)
    f = font(13)
    y = top + 2
    for k, v in rows:
        d.text((18, y + 15), k, font=f, fill=MUTED, anchor="lm")
        d.text((W - 18, y + 15), v, font=f, fill=FG, anchor="rm")
        y += 30


def _approval(d, s: UIState) -> None:
    _status_bar(d, s, "Needs your OK")
    _lines_below(d, s.message or "Go ahead?", 168, size=15, max_lines=2)
    _footer(d, "Centre: approve · Menu: cancel")


def _error(d, s: UIState) -> None:
    _status_bar(d, s, "Problem")
    _lines_below(d, s.message or "Something went wrong.", 168, size=15, max_lines=2)
    _footer(d, "Hold centre to try again")


def render_overlay(s: UIState) -> Image.Image:
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if s.screen == "sleeping":
        return img
    if s.screen == "answer":
        _answer(d, img, s)
    else:
        {
            "home": _home,
            "listening": _listening,
            "thinking": _thinking,
            "menu": _menu,
            "status": _status,
            "approval": _approval,
            "error": _error,
        }[s.screen](d, s)
    return img


def compose(entity_frame: Image.Image, overlay: Image.Image) -> Image.Image:
    """Entity frame (RGB) with the overlay on top, as RGB for the panel."""
    entity_frame.paste(overlay, (0, 0), overlay)
    return entity_frame
