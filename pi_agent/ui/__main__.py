"""Try the screen without the agent.

    python -m pi_agent.ui --test-pattern   # colour bars: check wiring, colours, rotation
    python -m pi_agent.ui --demo           # cycle the UI screens; the keys drive it too
    python -m pi_agent.ui --png out/       # no hardware: save each screen as a PNG
    python -m pi_agent.ui --gif out/       # no hardware: animated previews of the entity

Panel options (or env vars PI_AGENT_SCREEN_ROTATION / _BGR / _INVERT):
    --rotation 90|270|0|180   --bgr   --no-invert
Style (or PI_AGENT_SCREEN_STYLE): --style entity|classic
"""

from __future__ import annotations

import argparse
import os
import threading
import time
from pathlib import Path

from PIL import Image, ImageDraw

from .screens import MENU_ITEMS, UIState, font, render

DEMO_ANSWER = (
    "Timer set for 11 minutes. I’ll buzz and chime when it’s done, around 16:03. "
    "Want me to remind you to salt the water too? I can also read the recipe step by step "
    "while you cook, just hold the centre button and ask."
)
DEMO_STATUS = [
    ("Battery", "82% · charging"),
    ("Wi-Fi", "Connected"),
    ("Bluetooth", "Off"),
    ("Model", "Haiku 5.5 · OpenRouter"),
    ("Volume", "60%"),
    ("Agent", "Screen demo"),
]


def demo_state(screen: str, t: float = 0.0) -> UIState:
    import math

    return UIState(
        screen=screen,
        battery=82,
        charging=True,
        transcript="Set a timer for the pasta, about eleven minutes",
        steps=[("Understood request", True), ("Tool: set_timer(11 min)", False)],
        answer=DEMO_ANSWER,
        speaking=True,
        levels=[0.5 + 0.5 * math.sin(t * 6 + i * 0.9) for i in range(10)],
        status_rows=DEMO_STATUS,
        now=time.time() if t else None,
    )


SCREENS = ("home", "listening", "thinking", "answer", "menu", "status", "approval", "error")

# Scripted timelines for previews: (seconds, change to the UI state).
INTERACTION = [
    (0.0, dict(screen="home")),
    (2.5, dict(screen="listening", transcript="")),
    (3.6, dict(transcript="Set a timer for the pasta")),
    (5.0, dict(transcript="Set a timer for the pasta, about eleven minutes")),
    (6.0, dict(screen="thinking", steps=[])),
    (8.5, dict(steps=[("Setting a timer", False)])),
    (10.5, dict(steps=[("Setting a timer", True)])),
    (11.0, dict(screen="answer", speaking=True)),
    (15.0, dict(speaking=False)),
    (19.0, dict(screen="home", steps=[])),
    (21.0, None),
]
ALL_STATES = [
    (0.0, dict(screen="home")),
    (3.0, dict(screen="listening", transcript="What's the weather like")),
    (6.0, dict(screen="thinking", steps=[])),
    (9.0, dict(steps=[("Checking the weather", False)])),
    (12.0, dict(screen="answer", speaking=True)),
    (15.0, dict(screen="approval", message="Send Sam a message saying you're running late?")),
    (18.0, dict(screen="answer", speaking=False, message="")),
    (21.0, dict(screen="error", message="I can't reach the internet right now.")),
    (24.0, dict(screen="sleeping")),
    (28.0, dict(screen="home")),
    (31.0, None),
]


def _layout(portrait: bool):
    if portrait:
        from . import portrait as ov
    else:
        from . import overlay as ov
    return ov, ((320, 480) if portrait else (320, 240))


def still(s: UIState, settle_s: float = 2.0, portrait: bool = False) -> Image.Image:
    """One entity-style frame of a UI state, after the entity has settled into it."""
    from .entity import Entity

    ov, size = _layout(portrait)
    e = Entity(*size)
    e.set_state(ov.entity_state(s))
    e.move(**ov.entity_place(s))
    for _ in range(int(settle_s * 15)):
        e.update(1 / 15)
    return ov.compose(e.render(), ov.render_overlay(s))


def simulate(script, fps: float = 12.5, portrait: bool = False):
    """Play a scripted timeline through the entity + overlay; yields frames."""
    from dataclasses import replace

    from .entity import Entity

    ov, size = _layout(portrait)
    e = Entity(*size)
    s = demo_state("home")
    s.now = None
    mood = ""
    events = list(script)
    end = events[-1][0]
    layer, key = None, None
    t, dt = 0.0, 1 / fps
    while t < end:
        while events and events[0][0] <= t:
            _, change = events.pop(0)
            if change:
                s = replace(s, **change)
        m = ov.entity_state(s)
        if m != mood:
            mood = m
            e.set_state(m, after="idle" if m == "completed" else None)
        e.move(**ov.entity_place(s))
        e.update(dt)
        k = repr(s)
        if k != key:
            layer, key = ov.render_overlay(s), k
        yield ov.compose(e.render(), layer)
        t += dt


def save_gif(frames, path: Path, fps: float = 12.5) -> None:
    frames = [f.quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.FLOYDSTEINBERG) for f in frames]
    frames[0].save(path, save_all=True, append_images=frames[1:], duration=round(1000 / fps), loop=0,
                   optimize=True)


def run_entity_demo(lcd, portrait: bool = False, marks=None) -> None:
    """Loop the all-states timeline on the panel and print the frame rate."""
    fps_at, frames = time.monotonic(), 0
    while True:
        for img in simulate(ALL_STATES, fps=15, portrait=portrait):
            t0 = time.monotonic()
            if marks is not None and marks.active():
                marks.draw(img)
            lcd.show(img)
            frames += 1
            if time.monotonic() - fps_at > 10:
                print(f"{frames / (time.monotonic() - fps_at):.1f} fps")
                frames, fps_at = 0, time.monotonic()
            time.sleep(max(0.0, 1 / 15 - (time.monotonic() - t0)))


def colour_bars(w: int, h: int) -> Image.Image:
    img = Image.new("RGB", (w, h), (0, 0, 0))
    d = ImageDraw.Draw(img)
    bars = [((255, 0, 0), "RED"), ((0, 255, 0), "GREEN"), ((0, 0, 255), "BLUE"), ((255, 255, 255), "WHITE")]
    bw = w // len(bars)
    for i, (col, name) in enumerate(bars):
        d.rectangle((i * bw, 40, (i + 1) * bw - 1, h - 1), fill=col)
        d.text((i * bw + 6, 46), name, font=font(13, 600), fill=(0, 0, 0))
    d.text((8, 10), "TOP LEFT → this way up", font=font(16, 600), fill=(255, 255, 255))
    return img


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--test-pattern", action="store_true")
    mode.add_argument("--demo", action="store_true")
    mode.add_argument("--png", type=Path, metavar="DIR")
    mode.add_argument("--gif", type=Path, metavar="DIR")
    p.add_argument("--style", choices=["entity", "classic"],
                   default=os.environ.get("PI_AGENT_SCREEN_STYLE", "entity") or "entity")
    p.add_argument("--panel", choices=["st7789", "st7796"],
                   default="st7796" if os.environ.get("PI_AGENT_SCREEN") == "st7796" else "st7789",
                   help="st7796 = the 3.5inch 320x480 touch panel (portrait layout)")
    p.add_argument("--rotation", type=int, default=None)
    p.add_argument("--mirror", action="store_true", default=os.environ.get("PI_AGENT_SCREEN_MIRROR") == "1")
    p.add_argument("--header-pins", action="store_true",
                   help="3.5inch (F) plugged onto the header: DC 22, RST 27, BL 18, touch INT 4")
    p.add_argument("--touch-test", action="store_true", help="with --demo: print touch gestures")
    p.add_argument("--bgr", action="store_true", default=os.environ.get("PI_AGENT_SCREEN_BGR") == "1")
    p.add_argument("--theme", choices=["light", "dark"], help="screen colours (PI_AGENT_SCREEN_THEME)")
    p.add_argument("--no-invert", action="store_true", default=os.environ.get("PI_AGENT_SCREEN_INVERT") == "0")
    args = p.parse_args()
    portrait = args.panel == "st7796"
    if args.rotation is None:
        args.rotation = int(os.environ.get("PI_AGENT_SCREEN_ROTATION", "0" if portrait else "90"))
    if args.theme:
        from .screens import set_theme

        set_theme(args.theme)

    if args.gif:
        args.gif.mkdir(parents=True, exist_ok=True)
        for name, script in (("interaction", INTERACTION), ("states", ALL_STATES)):
            suffix = "-portrait" if portrait else ""
            save_gif(simulate(script, portrait=portrait), args.gif / f"entity-{name}{suffix}.gif")
        print(f"Saved entity previews to {args.gif}/")
        return

    if args.png:
        args.png.mkdir(parents=True, exist_ok=True)
        for screen in SCREENS:
            if portrait:
                img = still(demo_state(screen), portrait=True)
            elif args.style == "entity":
                img = still(demo_state(screen))
            else:
                img = render(demo_state(screen))
            img.save(args.png / f"{screen}.png")
        colour_bars(*((320, 480) if portrait else (320, 240))).save(args.png / "test-pattern.png")
        print(f"Saved screens to {args.png}/")
        return

    from .st7789 import ST7789, ST7796

    cls = ST7796 if portrait else ST7789
    header = os.environ.get("PI_AGENT_SCREEN_PINS") == "header" or args.header_pins
    if args.header_pins:
        os.environ["PI_AGENT_SCREEN_PINS"] = "header"
    pins = dict(dc=22, rst=27, backlight=18) if header else {}
    lcd = cls(rotation=args.rotation, bgr=args.bgr, invert=not args.no_invert, mirror=args.mirror, **pins)
    print(f"{cls.__name__} on {'header' if header else 'cable'} pins:",
          "DC GPIO22, RST GPIO27, backlight GPIO18" if header else "DC GPIO25, RST GPIO24, backlight GPIO12")
    marks = None
    if args.touch_test:
        from ..hardware.touch import build_touch
        from .touchmark import TouchMarks

        marks = TouchMarks()
        os.environ.setdefault("PI_AGENT_TOUCH", "gt911")
        touch = build_touch(
            lcd.width, lcd.height, point=marks.point,
            tap=lambda x, y: print(f"tap {x},{y}"),
            hold_start=lambda x, y: print(f"hold {x},{y}"),
            hold_end=lambda: print("release"),
            swipe=lambda d, x, y: print(f"swipe {d} from {x},{y}"),
        )
        print("Touch:", "ready, try tapping and swiping" if touch else "not found (check I2C wiring)")
    try:
        if args.test_pattern:
            lcd.show(colour_bars(lcd.width, lcd.height))
            print("Showing colour bars. Ctrl-C to clear the screen and quit.")
            threading.Event().wait()
        elif args.style == "entity" or portrait:
            run_entity_demo(lcd, portrait=portrait, marks=marks)
        else:
            run_demo(lcd)
    except KeyboardInterrupt:
        pass
    finally:
        lcd.sleep()
        lcd.close()


def run_demo(lcd) -> None:
    order = ["home", "listening", "thinking", "answer", "menu", "status"]
    st = {"screen": "home", "sel": 0, "scroll": 0, "auto": True, "since": time.monotonic()}
    lock = threading.Lock()

    def press(name: str) -> None:
        with lock:
            st["auto"] = False
            s = st["screen"]
            if name == "menu":
                st["screen"] = "home" if s == "menu" else "menu"
            elif name == "back":
                if s == "menu":
                    st["sel"] = max(0, st["sel"] - 1)
                elif s == "answer":
                    st["scroll"] = max(0, st["scroll"] - 22)
            elif name == "forward":
                if s == "menu":
                    st["sel"] = min(len(MENU_ITEMS) - 1, st["sel"] + 1)
                elif s == "answer":
                    st["scroll"] += 22
            elif name == "centre":
                if s == "menu":
                    st["screen"] = {0: "listening", 2: "status"}.get(st["sel"], "menu")
                else:
                    nxt = {"home": "listening", "listening": "thinking", "thinking": "answer",
                           "answer": "home", "status": "menu"}
                    st["screen"] = nxt[s]
                    st["scroll"] = 0

    try:
        from ..hardware.buttons import Buttons

        buttons = Buttons(only=("menu", "back", "forward", "centre"))
        for name in ("menu", "back", "forward", "centre"):
            buttons.on(name, lambda n=name: press(n))
        print("Demo running. Keys: centre = talk/select, menu, back, forward. Ctrl-C to quit.")
    except Exception as exc:  # no buttons wired: just auto-cycle
        print(f"Buttons unavailable ({exc}); auto-cycling screens. Ctrl-C to quit.")

    start = time.monotonic()
    frames, fps_at = 0, start
    while True:
        t = time.monotonic() - start
        with lock:
            if st["auto"] and time.monotonic() - st["since"] > 3:
                st["screen"] = order[(order.index(st["screen"]) + 1) % len(order)]
                st["since"] = time.monotonic()
            s = demo_state(st["screen"], t)
            s.menu_sel, s.answer_scroll = st["sel"], st["scroll"]
        lcd.show(render(s))
        frames += 1
        if time.monotonic() - fps_at > 10:
            print(f"{frames / (time.monotonic() - fps_at):.1f} fps")
            frames, fps_at = 0, time.monotonic()
        time.sleep(0.05)


if __name__ == "__main__":
    main()
