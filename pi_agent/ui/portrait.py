"""Portrait touch layout (320x480) drawn over the entity: the 3.5inch touchscreen.

Same contract as overlay.py (entity_state, entity_place, render_overlay,
answer_max_scroll) plus hit(), which says what a tap at (x, y) does on a screen.
"""

from __future__ import annotations

import time

from PIL import Image, ImageDraw

from .overlay import entity_state  # noqa: F401  (same mapping as the small screen)
from .screens import UIState, font, wrap

W, H = 320, 480
FG = (244, 244, 250, 255)
MUTED = (182, 190, 215, 255)
DIM = (130, 138, 165, 255)
SHADOW = (0, 0, 12, 160)
PANEL = (8, 10, 28, 150)
CHIP = (255, 255, 255, 34)
ME = (110, 205, 255, 70)
ACCENT = (110, 205, 255, 255)
ON_ACCENT = (8, 12, 30, 255)
GOOD = (90, 225, 160, 255)
WARN = (255, 182, 80, 255)


# Controls screen (the "menu" screen in the UI state)
TILES = [("New chat", "Start over", "reset"), ("Status", "Battery, Wi-Fi", "status"),
         ("Screen off", "Sleep now", "sleep"), ("Bluetooth", "Headphones, speaker", "bluetooth")]
TILE_TOP, TILE_H, TILE_GAP = 34, 70, 8
SLIDERS = [("Brightness", "brightness"), ("Volume", "volume")]
SLIDER_TOP, SLIDER_H = TILE_TOP + 2 * (TILE_H + TILE_GAP) + 8, 54
SLIDER_X0, SLIDER_X1 = 30, W - 30
MUSIC_TOP = SLIDER_TOP + 2 * (SLIDER_H + 8)  # now playing + transport buttons
MUSIC_H = 104
MUSIC_BTNS = [("previous", W / 2 - 70), ("toggle", W / 2), ("next", W / 2 + 70)]
MUSIC_BTN_Y, MUSIC_BTN_R = MUSIC_TOP + 70, 20
NOW_Y = 140  # home screen's now-playing line
LIB_TOP, LIB_ROW, LIB_ROWS = 40, 44, 9  # playlists screen
BT_TOP, BT_ROWS = 74, 8  # Bluetooth screen (rows are LIB_ROW high)

# Approval buttons
APPROVE_Y0, APPROVE_Y1 = 410, 450

# Conversation (answer screen)
ANSWER_TOP, ANSWER_BOTTOM = 34, 392
BUBBLE_W = 220
LINE_H = 20


def entity_place(s: UIState) -> dict:
    """Always the middle of the screen; dimmer under reading panels."""
    dim = 0.75 if s.screen in ("answer", "menu", "status", "library", "bluetooth") else None
    return dict(cx=W / 2, cy=H / 2 - 10, radius_scale=1.3, dim=dim)


# -- drawing helpers ----------------------------------------------------------
def _text(d, xy, s, f, fill=FG, anchor="la"):
    x, y = xy
    d.text((x + 1, y + 1), s, font=f, fill=SHADOW, anchor=anchor)
    d.text((x, y), s, font=f, fill=fill, anchor=anchor)


def _centre_lines(d, text, y, f, fill=FG, width=280, lh=22, max_lines=4, last=False):
    lines = wrap(text, f, width)
    lines = lines[-max_lines:] if last else lines[:max_lines]
    for line in lines:
        _text(d, (W / 2, y), line, f, fill, "ma")
        y += lh
    return y


def _status_bar(d, s: UIState, title: str) -> None:
    f = font(12, 600)
    _text(d, (14, 14), title, f, MUTED, "lm")
    bx = W - 34
    d.rounded_rectangle((bx, 9, bx + 20, 19), radius=2, outline=MUTED)
    d.rectangle((bx + 21, 12, bx + 22, 16), fill=MUTED)
    fill_w = round(16 * max(0, min(100, s.battery)) / 100)
    if fill_w:
        d.rectangle((bx + 2, 11, bx + 1 + fill_w, 17), fill=GOOD if s.charging else (WARN if s.battery <= 15 else FG))
    _text(d, (bx - 6, 14), f"{s.battery}%", f, MUTED, "rm")
    if not s.wifi:
        _text(d, (bx - 44, 14), "Offline", f, WARN, "rm")


def _footer(d, text: str) -> None:
    _text(d, (W / 2, H - 22), text, font(12), MUTED, "ma")


def _tiles():
    out = []
    for i, (title, sub, action) in enumerate(TILES):
        x = 16 + (i % 2) * 148
        y = TILE_TOP + (i // 2) * (TILE_H + TILE_GAP)
        out.append((x, y, x + 140, y + TILE_H, title, sub, action))
    return out


# -- conversation layout ------------------------------------------------------
def _bubbles(s: UIState):
    """(is_me, lines, height) for the question and the answer."""
    f = font(15)
    out = []
    for me, text in ((True, s.transcript), (False, s.answer)):
        if text:
            lines = wrap(text, f, BUBBLE_W - 26 if me else W - 28 - 26)
            out.append((me, lines, len(lines) * LINE_H + 16))
    return out


def answer_max_scroll(text: str, transcript: str = "") -> int:
    total = sum(h + 10 for _, _, h in _bubbles(UIState(answer=text, transcript=transcript)))
    return max(0, total - (ANSWER_BOTTOM - ANSWER_TOP - 8))


# -- screens ------------------------------------------------------------------
def _music_label(s: UIState) -> str:
    if not s.music_title:
        return ""
    return f"{s.music_title} · {s.music_artist}" if s.music_artist else s.music_title


def _fit(text: str, f, width: float) -> str:
    if f.getlength(text) <= width:
        return text
    while text and f.getlength(text + "…") > width:
        text = text[:-1]
    return text.rstrip() + "…"


def _transport(d, kind: str, cx: float, cy: float, playing: bool, fill=FG) -> None:
    """Simple drawn icons (the bundled font has no media glyphs)."""
    if kind == "toggle":
        d.ellipse((cx - MUSIC_BTN_R, cy - MUSIC_BTN_R, cx + MUSIC_BTN_R, cy + MUSIC_BTN_R), fill=ACCENT)
        if playing:
            d.rectangle((cx - 7, cy - 8, cx - 3, cy + 8), fill=ON_ACCENT)
            d.rectangle((cx + 3, cy - 8, cx + 7, cy + 8), fill=ON_ACCENT)
        else:
            d.polygon([(cx - 5, cy - 9), (cx - 5, cy + 9), (cx + 9, cy)], fill=ON_ACCENT)
        return
    sgn = 1 if kind == "next" else -1
    for off in (-6, 3):
        x = cx + sgn * off
        d.polygon([(x - sgn * 5, cy - 7), (x - sgn * 5, cy + 7), (x + sgn * 5, cy)], fill=fill)
    d.rectangle((cx + sgn * 8 - 1, cy - 7, cx + sgn * 8 + 1, cy + 7), fill=fill)


def _home(d, s):
    now = time.localtime(s.now if s.now is not None else time.time())
    _status_bar(d, s, "")
    _text(d, (W / 2, 44), time.strftime("%H:%M", now), font(54, 600), FG, "ma")
    _text(d, (W / 2, 110), time.strftime("%A %-d %B", now), font(14), MUTED, "ma")
    label = _music_label(s) if s.music_on else ""
    if label:
        f = font(13)
        label = _fit(label, f, W - 80)
        w = f.getlength(label)
        x0 = (W - w) / 2 + 9
        if s.music_playing:  # small bars = playing, a triangle = paused
            for i, h in enumerate((6, 10, 7)):
                d.rectangle((x0 - 18 + i * 4, NOW_Y + 6 - h / 2, x0 - 16 + i * 4, NOW_Y + 6 + h / 2), fill=ACCENT)
        else:
            d.polygon([(x0 - 17, NOW_Y + 1), (x0 - 17, NOW_Y + 11), (x0 - 9, NOW_Y + 6)], fill=MUTED)
        _text(d, (x0, NOW_Y + 6), label, f, FG if s.music_playing else MUTED, "lm")
    _footer(d, "Touch and hold to talk")


def _listening(d, s):
    _status_bar(d, s, "Listening")
    text = f"“{s.transcript}…”" if s.transcript else "Go ahead…"
    _centre_lines(d, text, 330, font(19, 500), FG, 270, 26, max_lines=3, last=True)
    _footer(d, "Let go to send · Tap to cancel")


def _thinking(d, s):
    _status_bar(d, s, "Thinking")
    if s.transcript:
        _centre_lines(d, f"“{s.transcript}”", 300, font(13), MUTED, 280, 18, max_lines=2)
    steps = s.steps[-3:]
    if steps:
        top = 346
        d.rounded_rectangle((16, top, W - 16, top + 14 + 30 * len(steps)), radius=14, fill=PANEL)
        f, fb = font(14), font(14, 600)
        y = top + 10
        for label, done in steps:
            if done:
                d.line((32, y + 10, 36, y + 14, 43, y + 5), fill=GOOD, width=2)
                _text(d, (54, y + 2), label, f, MUTED)
            else:
                d.ellipse((33, y + 4, 43, y + 14), outline=ACCENT, width=2)
                _text(d, (54, y + 2), label + "…", fb, FG)
            y += 30
    _footer(d, "Tap to stop")


def _answer(d, img, s):
    _status_bar(d, s, "Claude")
    f = font(15)
    view_h = ANSWER_BOTTOM - ANSWER_TOP
    layer = Image.new("RGBA", (W, view_h), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    y = 6 - s.answer_scroll
    for me, lines, h in _bubbles(s):
        w = max(f.getlength(line) for line in lines) + 26
        x0 = W - 14 - w if me else 14
        if y + h > 0 and y < view_h:
            ld.rounded_rectangle((x0, y, x0 + w, y + h), radius=14, fill=ME if me else PANEL)
            yy = y + 8
            for line in lines:
                ld.text((x0 + 13, yy), line, font=f, fill=FG)
                yy += LINE_H
        y += h + 10
    img.alpha_composite(layer, (0, ANSWER_TOP))
    if s.speaking:
        for i, hgt in enumerate((8, 14, 20, 12, 6)):
            x = 128 + i * 10
            d.rounded_rectangle((x, 420 - hgt / 2, x + 5, 420 + hgt / 2), radius=2, fill=ACCENT)
        _text(d, (188, 420), "Speaking", font(12, 600), ACCENT, "lm")
    _footer(d, "Hold anywhere to reply · Swipe to scroll")


def _menu(d, s):
    _status_bar(d, s, "Controls")
    for x0, y0, x1, y1, title, sub, _ in _tiles():
        d.rounded_rectangle((x0, y0, x1, y1), radius=14, fill=PANEL)
        _text(d, (x0 + 14, y0 + 14), title, font(15, 600), FG)
        _text(d, (x0 + 14, y0 + 40), sub, font(13), MUTED)
    values = {"brightness": s.brightness, "volume": s.volume / 100}
    for j, (label, key) in enumerate(SLIDERS):
        y = SLIDER_TOP + j * (SLIDER_H + 8)
        d.rounded_rectangle((16, y, W - 16, y + SLIDER_H), radius=14, fill=PANEL)
        _text(d, (30, y + 10), label, font(13, 600), MUTED)
        v = max(0.0, min(1.0, values[key]))
        xk = SLIDER_X0 + (SLIDER_X1 - SLIDER_X0) * v
        d.rounded_rectangle((SLIDER_X0, y + 34, SLIDER_X1, y + 40), radius=3, fill=(255, 255, 255, 40))
        d.rounded_rectangle((SLIDER_X0, y + 34, xk, y + 40), radius=3, fill=ACCENT)
        d.ellipse((xk - 8, y + 29, xk + 8, y + 45), fill=FG)
    y = MUSIC_TOP
    if not s.music_on:
        _footer(d, "Swipe up to close")
        return
    d.rounded_rectangle((16, y, W - 16, y + MUSIC_H), radius=14, fill=PANEL)
    _text(d, (30, y + 10), "Music", font(13, 600), MUTED)
    _text(d, (W - 30, y + 10), "Playlists ›", font(13, 600), ACCENT, "ra")
    label = _fit(_music_label(s) or "Nothing playing", font(14), W - 60)
    _text(d, (30, y + 30), label, font(14), FG if s.music_title else MUTED)
    for kind, cx in MUSIC_BTNS:
        _transport(d, kind, cx, MUSIC_BTN_Y, s.music_playing)
    _footer(d, "Swipe up to close")


def _library(d, s):
    _status_bar(d, s, "Playlists")
    if s.library is None:
        _centre_lines(d, "Loading your playlists…", 220, font(15), MUTED)
    elif not s.library:
        _centre_lines(d, "No playlists found. Ask out loud instead, e.g. \u201cplay Jungle\u201d.", 210,
                      font(15), MUTED)
    else:
        rows = s.library[:LIB_ROWS]
        d.rounded_rectangle((16, LIB_TOP - 6, W - 16, LIB_TOP + LIB_ROW * len(rows) + 2), radius=14, fill=PANEL)
        f = font(15)
        for i, (name, _) in enumerate(rows):
            y = LIB_TOP + i * LIB_ROW
            if i:
                d.line((30, y - 2, W - 30, y - 2), fill=(255, 255, 255, 22))
            _text(d, (30, y + LIB_ROW / 2 - 2), _fit(name, f, W - 90), f, FG, "lm")
            d.polygon([(W - 50, y + 13), (W - 50, y + 29), (W - 37, y + 21)], fill=ACCENT)
    _footer(d, "Tap to play · Swipe up to close")


def _bluetooth(d, s):
    _status_bar(d, s, "Bluetooth")
    _text(d, (W / 2, 44), s.bt_note or "Tap a device to connect", font(14), MUTED, "ma")
    rows = s.bt_devices[:BT_ROWS]
    if not rows:
        _centre_lines(d, "Put your headphones or speaker in pairing mode. Searching keeps going "
                         "while this screen is open.", 200, font(15), MUTED)
    else:
        d.rounded_rectangle((16, BT_TOP - 6, W - 16, BT_TOP + LIB_ROW * len(rows) + 2), radius=14, fill=PANEL)
        f, fs = font(15), font(13, 600)
        for i, (name, _, state) in enumerate(rows):
            y = BT_TOP + i * LIB_ROW
            if i:
                d.line((30, y - 2, W - 30, y - 2), fill=(255, 255, 255, 22))
            label, colour = {"connected": ("Connected", GOOD), "paired": ("Connect", ACCENT)}.get(
                state, ("Pair", ACCENT))
            _text(d, (30, y + LIB_ROW / 2 - 2), _fit(name, f, W - 150), f, FG, "lm")
            _text(d, (W - 30, y + LIB_ROW / 2 - 2), label, fs, colour, "rm")
    _footer(d, "Tap Connected to disconnect · Swipe up to close")


def _status(d, s):
    _status_bar(d, s, "Status")
    rows = (s.status_rows or [("Battery", f"{s.battery}%"), ("Wi-Fi", "Connected" if s.wifi else "Offline")])[:8]
    top = 34
    d.rounded_rectangle((16, top, W - 16, top + 36 * len(rows) + 8), radius=14, fill=PANEL)
    f = font(14)
    y = top + 4
    for k, v in rows:
        d.text((30, y + 18), k, font=f, fill=MUTED, anchor="lm")
        d.text((W - 30, y + 18), v, font=f, fill=FG, anchor="rm")
        y += 36
    _footer(d, "Tap to go back")


def _approval(d, s):
    _status_bar(d, s, "Needs your OK")
    top = 300
    d.rounded_rectangle((16, top, W - 16, APPROVE_Y1 + 14), radius=16, fill=PANEL)
    _text(d, (32, top + 16), "CLAUDE WANTS TO", font(11, 600), MUTED)
    y = top + 38
    for line in wrap(s.message or "Go ahead?", font(16, 500), W - 64)[:3]:
        _text(d, (32, y), line, font(16, 500), FG)
        y += 22
    d.rounded_rectangle((28, APPROVE_Y0, 156, APPROVE_Y1), radius=12, fill=CHIP)
    _text(d, (92, (APPROVE_Y0 + APPROVE_Y1) / 2), "Cancel", font(15, 600), FG, "mm")
    d.rounded_rectangle((164, APPROVE_Y0, W - 28, APPROVE_Y1), radius=12, fill=ACCENT)
    d.text(((164 + W - 28) / 2, (APPROVE_Y0 + APPROVE_Y1) / 2), "Approve", font=font(15, 600),
           fill=ON_ACCENT, anchor="mm")


def _error(d, s):
    _status_bar(d, s, "Problem")
    _centre_lines(d, s.message or "Something went wrong.", 340, font(16), FG, 270, 22, max_lines=3)
    _footer(d, "Hold anywhere to try again")


def render_overlay(s: UIState) -> Image.Image:
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if s.screen == "sleeping":
        return img
    if s.screen == "answer":
        _answer(d, img, s)
    else:
        {"home": _home, "listening": _listening, "thinking": _thinking, "menu": _menu,
         "status": _status, "library": _library, "bluetooth": _bluetooth, "approval": _approval, "error": _error}[s.screen](d, s)
    return img


def compose(entity_frame: Image.Image, overlay: Image.Image) -> Image.Image:
    entity_frame.paste(overlay, (0, 0), overlay)
    return entity_frame


# -- touch --------------------------------------------------------------------
def hit(s: UIState, x: float, y: float) -> tuple | None:
    """What a tap at (x, y) does on this screen, as an action tuple, or None."""
    if s.screen == "home":
        if s.music_on and s.music_title and NOW_Y - 10 <= y <= NOW_Y + 22:
            return ("music", "toggle")
        return None
    if s.screen in ("listening", "thinking"):
        return ("cancel",)
    if s.screen == "approval":
        if APPROVE_Y0 - 8 <= y <= APPROVE_Y1 + 8:
            if 28 <= x <= 156:
                return ("approve", False)
            if 164 <= x <= W - 28:
                return ("approve", True)
        return None
    if s.screen == "menu":
        for x0, y0, x1, y1, _, _, action in _tiles():
            if x0 <= x <= x1 and y0 <= y <= y1:
                return (action,)
        for j, (_, key) in enumerate(SLIDERS):
            y0 = SLIDER_TOP + j * (SLIDER_H + 8)
            if y0 <= y <= y0 + SLIDER_H:
                v = (x - SLIDER_X0) / (SLIDER_X1 - SLIDER_X0)
                return (key, round(max(0.0, min(1.0, v)), 2))
        if not s.music_on:
            return None
        if MUSIC_TOP <= y < MUSIC_TOP + 40 and x >= W / 2:
            return ("library",)
        if MUSIC_TOP + 44 <= y <= MUSIC_TOP + MUSIC_H:
            for kind, cx in MUSIC_BTNS:
                if abs(x - cx) <= 32:
                    return ("music", kind)
        return None
    if s.screen == "status":
        return ("close",)
    if s.screen == "bluetooth":
        i = int((y - BT_TOP) // LIB_ROW)
        if y >= BT_TOP and 0 <= i < min(BT_ROWS, len(s.bt_devices)):
            name, mac, state = s.bt_devices[i]
            return ("bt", mac, state, name)
        return None
    if s.screen == "library" and s.library:
        i = int((y - LIB_TOP) // LIB_ROW)
        if 0 <= i < min(LIB_ROWS, len(s.library)) and y >= LIB_TOP:
            name, uri = s.library[i]
            return ("play_uri", uri, name)
        return None
    return None
