"""Minimal ST7789 driver over spidev, for 320x240 panels such as the Waveshare 2inch LCD Module and Pico-LCD-2.

No kernel overlay needed: only dtparam=spi=on. Pins are BCM numbers (see docs/screen-wiring.md).
"""

from __future__ import annotations

import time

from PIL import Image

# MADCTL values for each rotation. MV swaps rows/columns, MX/MY mirror.
_MADCTL = {0: 0x00, 90: 0x60, 180: 0xC0, 270: 0xA0}
_BGR = 0x08


def to_rgb565(img: Image.Image) -> bytes:
    """RGB image -> big-endian RGB565 bytes, as the panel expects."""
    try:
        import numpy as np
    except ImportError:  # slow path, fine for occasional frames
        out = bytearray()
        for r, g, b in img.convert("RGB").getdata():
            v = ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3)
            out += bytes((v >> 8, v & 0xFF))
        return bytes(out)
    a = np.asarray(img.convert("RGB"), dtype=np.uint16)
    v = ((a[..., 0] & 0xF8) << 8) | ((a[..., 1] & 0xFC) << 3) | (a[..., 2] >> 3)
    return v.astype(">u2").tobytes()


class ST7789:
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
    ) -> None:
        import spidev
        from gpiozero import DigitalOutputDevice, PWMOutputDevice

        if rotation not in _MADCTL:
            raise ValueError("rotation must be 0, 90, 180 or 270")
        self.width, self.height = (320, 240) if rotation in (90, 270) else (240, 320)
        self._spi = spidev.SpiDev()
        self._spi.open(bus, device)
        self._spi.max_speed_hz = speed_hz
        self._spi.mode = 0
        self._dc = DigitalOutputDevice(dc)
        self._rst = DigitalOutputDevice(rst, initial_value=True)
        self._bl = PWMOutputDevice(backlight, frequency=1000)
        self._madctl = _MADCTL[rotation] | (_BGR if bgr else 0)
        self._invert = invert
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
