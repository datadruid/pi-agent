"""Try the screen without the agent.

    python -m pi_agent.ui --test-pattern   # colour bars: check wiring, colours, rotation
    python -m pi_agent.ui --demo           # cycle the UI screens; the keys drive it too
    python -m pi_agent.ui --png out/       # no hardware: save each screen as a PNG

Panel options (or env vars PI_AGENT_SCREEN_ROTATION / _BGR / _INVERT):
    --rotation 90|270|0|180   --bgr   --no-invert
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
    p.add_argument("--rotation", type=int, default=int(os.environ.get("PI_AGENT_SCREEN_ROTATION", "90")))
    p.add_argument("--bgr", action="store_true", default=os.environ.get("PI_AGENT_SCREEN_BGR") == "1")
    p.add_argument("--theme", choices=["light", "dark"], help="screen colours (PI_AGENT_SCREEN_THEME)")
    p.add_argument("--no-invert", action="store_true", default=os.environ.get("PI_AGENT_SCREEN_INVERT") == "0")
    args = p.parse_args()
    if args.theme:
        from .screens import set_theme

        set_theme(args.theme)

    if args.png:
        args.png.mkdir(parents=True, exist_ok=True)
        for screen in ("home", "listening", "thinking", "answer", "menu", "status"):
            render(demo_state(screen)).save(args.png / f"{screen}.png")
        colour_bars(320, 240).save(args.png / "test-pattern.png")
        print(f"Saved screens to {args.png}/")
        return

    from .st7789 import ST7789

    lcd = ST7789(rotation=args.rotation, bgr=args.bgr, invert=not args.no_invert)
    try:
        if args.test_pattern:
            lcd.show(colour_bars(lcd.width, lcd.height))
            print("Showing colour bars. Ctrl-C to clear the screen and quit.")
            threading.Event().wait()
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
