"""The agent's on-screen presence: one abstract swirl of colour that changes how it
moves with what the agent is doing.

Every state is a set of parameters for the same field (size, twist, spin, flow,
core glow, pulses, ripples, palette). Changing state eases each parameter toward
its new target, and all motion comes from phases that are integrated over time,
so the entity never jumps: it is one living thing changing its behaviour.

Rendering is a low-resolution numpy field (160x120 by default) scaled up with
bilinear filtering, which keeps it to a few milliseconds a frame on a Zero 2 W.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, fields, replace

import numpy as np
from PIL import Image

STATES = (
    "idle", "listening", "thinking", "speaking", "working", "approval",
    "completed", "error", "sleeping",
)


@dataclass
class Look:
    # where and how big (pixels on the 320x240 screen)
    cx: float = 160
    cy: float = 104
    radius: float = 92
    # motion
    swirl: float = 0.7       # twist toward the centre: higher = more vortex
    spin: float = 0.10       # rotation speed, turns/s
    flow: float = 0.25       # speed of the drifting warp
    warp: float = 0.35       # how much the ribbons wander
    arms: float = 1.0        # strength of the two colour arms
    sharp: float = 3.0       # arm thinness
    ribbons: float = 0.0     # extra thin flowing bands ("working")
    core: float = 0.25       # bright centre
    core_size: float = 0.20
    pulse: float = 0.0       # core/size pulse depth
    pulse_hz: float = 0.0
    voice: float = 0.0       # irregular, voice-like pulsing
    waves: float = 0.0       # expanding rings depth
    wave_hz: float = 0.0
    breathe: float = 0.0     # whole-body slow breathing (sleeping)
    bright: float = 0.95
    sat: float = 1.0
    # palette (RGB 0..255)
    bg: tuple = (6, 8, 28)
    col_a: tuple = (40, 190, 255)    # cyan arm
    col_b: tuple = (190, 70, 255)    # violet/magenta arm
    col_core: tuple = (255, 205, 190)  # warm white core


AURORA = dict(bg=(6, 8, 28), col_a=(40, 190, 255), col_b=(190, 70, 255), col_core=(255, 205, 190))

LOOKS: dict[str, Look] = {
    "idle": Look(**AURORA),
    "listening": Look(radius=66, swirl=1.1, spin=0.22, flow=0.5, core=0.45, voice=0.55,
                      sharp=2.5, **AURORA),
    "thinking": Look(radius=78, swirl=2.6, spin=0.9, flow=0.8, core=0.95, core_size=0.16,
                     sharp=4.0, warp=0.25, **AURORA),
    "speaking": Look(radius=100, swirl=0.5, spin=0.12, flow=0.35, core=0.35, waves=0.65,
                     wave_hz=1.6, **AURORA),
    "working": Look(radius=90, swirl=0.35, spin=0.06, flow=0.9, warp=0.5, arms=0.55,
                    ribbons=0.9, core=0.15, bright=0.8, **AURORA),
    "approval": Look(radius=72, swirl=0.4, spin=0.04, flow=0.15, arms=0.6, core=1.1,
                     core_size=0.26, pulse=0.55, pulse_hz=0.55, bg=(6, 8, 28),
                     col_a=(70, 170, 255), col_b=(150, 90, 255), col_core=(255, 236, 200)),
    "completed": Look(radius=118, swirl=0.6, spin=0.15, flow=0.4, core=0.8, bright=1.1,
                      bg=(4, 16, 20), col_a=(30, 220, 150), col_b=(255, 196, 70),
                      col_core=(255, 245, 210)),
    "error": Look(radius=84, swirl=0.4, spin=0.04, flow=0.15, core=0.2, waves=0.45,
                  wave_hz=0.45, bright=0.6, sat=0.45, bg=(14, 14, 18),
                  col_a=(110, 120, 140), col_b=(235, 150, 50), col_core=(240, 190, 120)),
    "sleeping": Look(radius=70, swirl=0.4, spin=0.02, flow=0.05, core=0.35, bright=0.3,
                     breathe=0.6, sat=0.6, bg=(1, 1, 4), **{k: v for k, v in AURORA.items() if k != "bg"}),
}

# How long a state takes to settle, seconds (bigger = slower, softer change).
EASE_S = 0.7
COMPLETED_HOLD_S = 1.6


def _lerp(a, b, k):
    if isinstance(a, tuple):
        return tuple(x + (y - x) * k for x, y in zip(a, b))
    return a + (b - a) * k


class Entity:
    def __init__(self, width: int = 320, height: int = 240, grid: int = 160) -> None:
        self.w, self.h = width, height
        self.gw, self.gh = grid, round(grid * height / width)
        ys, xs = np.mgrid[0:self.gh, 0:self.gw].astype(np.float32)
        # pixel coordinates of each grid cell's centre
        self._px = (xs + 0.5) * (width / self.gw)
        self._py = (ys + 0.5) * (height / self.gh)
        self.state = "idle"
        self.look = replace(LOOKS["idle"])
        self.target = LOOKS["idle"]
        self.place: dict[str, float] = {}
        self._t = 0.0
        self._spin = self._flow = self._pulse = self._wave = 0.0
        self._state_t = 0.0
        self._after: tuple[float, str] | None = None
        # live mic level 0..1 while listening; None = a made-up voice rhythm
        self.level: float | None = None

    # -- control --------------------------------------------------------------
    def set_state(self, state: str, after: str | None = None, hold_s: float = COMPLETED_HOLD_S) -> None:
        """Move to a state. With `after`, switch on to that state once hold_s has passed."""
        if state not in LOOKS:
            raise ValueError(f"unknown entity state {state!r}")
        if state != self.state:
            self._state_t = 0.0
        self.state = state
        self._after = (hold_s, after) if after else None
        self._retarget()

    def move(self, cx: float | None = None, cy: float | None = None, radius_scale: float | None = None,
             dim: float | None = None) -> None:
        """Where the current screen layout wants the entity (eases there too)."""
        for k, v in (("cx", cx), ("cy", cy), ("scale", radius_scale), ("dim", dim)):
            if v is None:
                self.place.pop(k, None)
            else:
                self.place[k] = v
        self._retarget()

    def _retarget(self) -> None:
        t = LOOKS[self.state]
        changes = {}
        if "cx" in self.place:
            changes["cx"] = self.place["cx"]
        if "cy" in self.place:
            changes["cy"] = self.place["cy"]
        if "scale" in self.place:
            changes["radius"] = t.radius * self.place["scale"]
        if "dim" in self.place:
            changes["bright"] = t.bright * self.place["dim"]
        self.target = replace(t, **changes)

    # -- animation ------------------------------------------------------------
    def update(self, dt: float) -> None:
        dt = max(0.0, min(dt, 0.25))
        self._t += dt
        self._state_t += dt
        if self._after and self._state_t >= self._after[0]:
            nxt = self._after[1]
            self._after = None
            self.set_state(nxt)
        k = 1.0 - math.exp(-dt / EASE_S)
        L, T = self.look, self.target
        for f in fields(Look):
            setattr(L, f.name, _lerp(getattr(L, f.name), getattr(T, f.name), k))
        # thinking accelerates the longer it runs
        accel = 1.0 + (min(self._state_t, 4.0) * 0.35 if self.state == "thinking" else 0.0)
        self._spin += L.spin * accel * dt * 2 * math.pi
        self._flow += L.flow * dt * 2 * math.pi
        self._pulse += L.pulse_hz * dt * 2 * math.pi
        self._wave += L.wave_hz * dt * 2 * math.pi

    def render(self) -> Image.Image:
        L, t = self.look, self._t
        # voice-like pulse: a few incommensurate sines, always positive
        if self.level is not None:
            voice = L.voice * min(1.5, self.level * 1.6)
        else:
            voice = L.voice * max(0.0, 0.45 * math.sin(t * 7.1) + 0.35 * math.sin(t * 11.3 + 1.0)
                                  + 0.25 * math.sin(t * 3.7 + 2.0) + 0.1)
        pulse = L.pulse * (0.5 + 0.5 * math.sin(self._pulse))
        breathe = 1.0 - L.breathe * (0.5 + 0.5 * math.sin(t * 2 * math.pi * 0.18))
        radius = max(8.0, L.radius * (1.0 + 0.10 * voice + 0.06 * pulse))

        x = (self._px - L.cx) / radius
        y = (self._py - L.cy) / radius
        r = np.sqrt(x * x + y * y)
        a = np.arctan2(y, x)
        twist = L.swirl * 2.2 * np.exp(-r * 1.3)
        aw = (a + twist + self._spin
              + L.warp * np.sin(r * 5.0 - self._flow)
              + 0.6 * L.warp * np.sin(2.0 * a + 0.7 * self._flow))
        env = np.exp(-1.6 * r * r)
        if L.waves > 0.01:
            rings = 0.5 + 0.5 * np.sin(r * 9.0 - self._wave * 1.0)
            env = env * (1.0 - L.waves + L.waves * rings)
        sharp = max(1.0, L.sharp)
        arm_a = (0.5 + 0.5 * np.cos(aw + r * 2.2)) ** sharp
        arm_b = (0.5 + 0.5 * np.cos(aw - math.pi + r * 2.2 + 0.6)) ** sharp
        # the arms meet in a point at the centre; soften it into an even glow
        mix = 1.0 - np.exp(-(r / 0.22) ** 2)
        arm_a = mix * arm_a + (1.0 - mix) * 0.3
        arm_b = mix * arm_b + (1.0 - mix) * 0.3
        inten = L.bright * breathe * env
        ca = np.array(L.col_a, np.float32)
        cb = np.array(L.col_b, np.float32)
        out = (inten * L.arms * arm_a)[..., None] * ca + (inten * L.arms * arm_b)[..., None] * cb
        if L.ribbons > 0.01:
            rib = (0.5 + 0.5 * np.sin(aw * 3.0 + r * 7.0 - self._flow * 1.5)) ** 10
            out += (inten * L.ribbons * rib)[..., None] * (0.6 * ca + 0.4 * cb)
        core_amt = L.core * breathe * (1.0 + 0.8 * pulse + 0.6 * voice) * min(1.0, L.bright + 0.2)
        core = core_amt * np.exp(-(r / max(0.05, L.core_size)) ** 2)
        out += core[..., None] * np.array(L.col_core, np.float32)
        if L.sat < 0.99:
            grey = out.mean(axis=2, keepdims=True)
            out = grey + (out - grey) * L.sat
        out += np.array(L.bg, np.float32)
        small = Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "RGB")
        return small.resize((self.w, self.h), Image.BILINEAR)
