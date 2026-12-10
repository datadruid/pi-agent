"""Minimal ST7789 / ST7796S driver over spidev.

ST7789: 240x320 panels such as the Waveshare 2inch LCD Module and Pico-LCD-2.
ST7796S: 320x480 panels such as the Waveshare 3.5inch RPi LCD (F) (use ST7796).

No kernel overlay needed: only dtparam=spi=on. Pins are BCM numbers (see docs/screen-wiring.md).
"""

from __future__ import annotations

import time

from PIL import Image

# MADCTL values for each rotation. MV swaps rows/columns, MX/MY mirror.
_MADCTL = {0: 0x00, 90: 0x60, 180: 0xC0, 270: 0xA0}
_BGR = 0x08


_BAYER4 = [[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]
_dither_cache: dict = {}


def _dither(shape):
    """A tiled 4x4 ordered-dither offset per channel, sized to one RGB565 step (cached)."""
    import numpy as np

    d = _dither_cache.get(shape)
    if d is None:
        h, w = shape
        tile = (np.array(_BAYER4, np.float32) + 0.5) / 16 - 0.5
        base = np.tile(tile, (h // 4 + 1, w // 4 + 1))[:h, :w]
        d = np.stack([base * 8, base * 4, base * 8], axis=-1)  # 5-6-5 bits: steps of 8, 4, 8
        _dither_cache[shape] = d = d.astype(np.float32)
    return d


def to_rgb565(img: Image.Image, dither: bool = True) -> bytes:
    """RGB image -> big-endian RGB565 bytes, as the panel expects.

    Ordered dithering hides the steps that 16-bit colour makes in smooth gradients."""
    try:
        import numpy as np
    except ImportError:  # slow path, fine for occasional frames
        out = bytearray()
        for r, g, b in img.convert("RGB").getdata():
            v = ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3)
            out += bytes((v >> 8, v & 0xFF))
        return bytes(out)
    if dither:
        f = np.asarray(img.convert("RGB"), dtype=np.float32) + _dither(img.size[::-1])
        a = np.clip(f, 0, 255).astype(np.uint16)
    else:
        a = np.asarray(img.convert("RGB"), dtype=np.uint16)
    v = ((a[..., 0] & 0xF8) << 8) | ((a[..., 1] & 0xFC) << 3) | (a[..., 2] >> 3)
    return v.astype(">u2").tobytes()


class ST7789:
    NATIVE = (240, 320)  # panel width, height at rotation 0
    MADCTL_FIX = 0x00  # bits this panel needs flipped for the right way round / colour order
    def __init__(
        self,
        *,
        bus: int = 0,
        device: int = 0,  # CE0 = GPIO8
        dc: int = 25,
        rst: int = 24,
        backlight: int = 12,
        rotation: int = 90,  # landscape
        speed_hz: int = 40_000_000,
        invert: bool = True,  # IPS panels need inversion on
        bgr: bool = False,
        tuned: bool = True,  # Waveshare's power and gamma settings (deep blacks)
        mirror: bool = False,  # flip left-right, for panels wired the other way round
    ) -> None:
        import spidev
        from gpiozero import DigitalOutputDevice, PWMOutputDevice

        if rotation not in _MADCTL:
            raise ValueError("rotation must be 0, 90, 180 or 270")
        nw, nh = self.NATIVE
        self.width, self.height = (nh, nw) if rotation in (90, 270) else (nw, nh)
        self._spi = spidev.SpiDev()
        self._spi.open(bus, device)
        self._spi.max_speed_hz = speed_hz
        self._spi.mode = 0
        self._dc = DigitalOutputDevice(dc)
        self._rst = DigitalOutputDevice(rst, initial_value=True)
        self._bl = PWMOutputDevice(backlight, frequency=1000)
        self._madctl = (_MADCTL[rotation] | (_BGR if bgr else 0)) ^ (0x40 if mirror else 0) ^ self.MADCTL_FIX
        self._invert = invert
        self._tuned = tuned
        self.reset()
        self.init()
        self.brightness(1.0)

    def _cmd(self, c: int, *data: int) -> None:
        self._dc.off()
        self._spi.writebytes([c])
        if data:
            self._dc.on()
            self._spi.writebytes(list(data))

    def reset(self) -> None:
        self._rst.on()
        time.sleep(0.01)
        self._rst.off()
        time.sleep(0.01)
        self._rst.on()
        time.sleep(0.12)

    def init(self) -> None:
        self._cmd(0x01)  # SWRESET
        time.sleep(0.15)
        self._cmd(0x11)  # SLPOUT
        time.sleep(0.12)
        self._cmd(0x36, self._madctl)  # MADCTL
        self._cmd(0x3A, 0x05)  # COLMOD: 16 bits per pixel
        if self._tuned:
            # Waveshare's ST7789V settings: without them the reset defaults leave
            # dark colours grey-blue. Porch, gate, VCOM, power, then gamma curves.
            self._cmd(0xB2, 0x0C, 0x0C, 0x00, 0x33, 0x33)
            self._cmd(0xB7, 0x35)
            self._cmd(0xBB, 0x1F)
            self._cmd(0xC0, 0x2C)
            self._cmd(0xC2, 0x01)
            self._cmd(0xC3, 0x12)
            self._cmd(0xC4, 0x20)
            self._cmd(0xC6, 0x0F)
            self._cmd(0xD0, 0xA4, 0xA1)
            self._cmd(0xE0, 0xD0, 0x08, 0x11, 0x08, 0x0C, 0x15, 0x39, 0x33, 0x50, 0x36, 0x13, 0x14, 0x29, 0x2D)
            self._cmd(0xE1, 0xD0, 0x08, 0x10, 0x08, 0x06, 0x06, 0x39, 0x44, 0x51, 0x0B, 0x16, 0x14, 0x2F, 0x31)
        self._cmd(0x21 if self._invert else 0x20)  # INVON / INVOFF
        self._cmd(0x13)  # NORON
        self._cmd(0x29)  # DISPON
        time.sleep(0.02)

    def brightness(self, level: float) -> None:
        self._bl.value = max(0.0, min(1.0, level))

    def show(self, img: Image.Image) -> None:
        if img.size != (self.width, self.height):
            img = img.resize((self.width, self.height))
        w, h = self.width - 1, self.height - 1
        self._cmd(0x2A, 0, 0, w >> 8, w & 0xFF)  # CASET
        self._cmd(0x2B, 0, 0, h >> 8, h & 0xFF)  # RASET
        self._cmd(0x2C)  # RAMWR
        self._dc.on()
        self._spi.writebytes2(to_rgb565(img))

    def sleep(self) -> None:
        self.brightness(0)
        self._cmd(0x28)  # DISPOFF
        self._cmd(0x10)  # SLPIN

    def close(self) -> None:
        self._spi.close()
        for dev in (self._dc, self._rst, self._bl):
            dev.close()


class ST7796(ST7789):
    """ST7796S, 320x480 (Waveshare 3.5inch RPi LCD (F)). Portrait at rotation 0."""

    NATIVE = (320, 480)
    # Waveshare 3.5inch (F): mirrored left-right and BGR out of the box (checked on the panel)
    MADCTL_FIX = 0x40 | _BGR

    def __init__(self, **kw) -> None:
        kw.setdefault("rotation", 0)
        kw.setdefault("speed_hz", 48_000_000)
        super().__init__(**kw)

    def init(self) -> None:
        self._cmd(0x01)  # SWRESET
        time.sleep(0.15)
        self._cmd(0x11)  # SLPOUT
        time.sleep(0.12)
        self._cmd(0x36, self._madctl)
        self._cmd(0x3A, 0x05)  # 16 bits per pixel
        if self._tuned:
            self._cmd(0xF0, 0xC3)  # unlock the extended command set
            self._cmd(0xF0, 0x96)
            self._cmd(0xB4, 0x01)  # 1-dot inversion
            self._cmd(0xB7, 0xC6)
            self._cmd(0xC0, 0x80, 0x45)  # power
            self._cmd(0xC1, 0x13)
            self._cmd(0xC2, 0xA7)
            self._cmd(0xC5, 0x0A)  # VCOM
            self._cmd(0xE8, 0x40, 0x8A, 0x00, 0x00, 0x29, 0x19, 0xA5, 0x33)
            self._cmd(0xE0, 0xD0, 0x08, 0x0F, 0x06, 0x06, 0x33, 0x30, 0x33, 0x47, 0x17, 0x13, 0x13, 0x2B, 0x31)
            self._cmd(0xE1, 0xD0, 0x0A, 0x11, 0x0B, 0x09, 0x07, 0x2F, 0x33, 0x47, 0x38, 0x15, 0x16, 0x2C, 0x32)
            self._cmd(0xF0, 0x3C)  # lock it again
            self._cmd(0xF0, 0x69)
        self._cmd(0x21 if self._invert else 0x20)
        self._cmd(0x13)  # NORON
        self._cmd(0x29)  # DISPON
        time.sleep(0.02)
