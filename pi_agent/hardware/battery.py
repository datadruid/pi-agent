"""MAX17048 LiPo fuel gauge on I2C (address 0x36), plus PowerBoost LBO pin."""

from __future__ import annotations

from dataclasses import dataclass

ADDR = 0x36
REG_VCELL = 0x02
REG_SOC = 0x04
LBO_GPIO = 4  # PowerBoost 1000C low-battery output, active low


@dataclass
class BatteryStatus:
    percent: float
    volts: float
    low: bool

    def describe(self) -> str:
        warn = " (low battery)" if self.low else ""
        return f"{self.percent:.0f}% at {self.volts:.2f} V{warn}"


def _swap16(word: int) -> int:
    # SMBus reads words little-endian; the MAX17048 sends big-endian.
    return ((word & 0xFF) << 8) | (word >> 8)


class Battery:
    def __init__(self, bus: int = 1) -> None:
        from smbus2 import SMBus

        self._bus = SMBus(bus)
        try:
            from gpiozero import DigitalInputDevice

            self._lbo = DigitalInputDevice(LBO_GPIO, pull_up=True)
        except Exception:  # LBO not wired yet on the bench
            self._lbo = None

    def status(self) -> BatteryStatus:
        vcell = _swap16(self._bus.read_word_data(ADDR, REG_VCELL))
        soc = _swap16(self._bus.read_word_data(ADDR, REG_SOC))
        volts = vcell * 78.125e-6
        percent = min(100.0, soc / 256.0)
        lbo_low = self._lbo is not None and not self._lbo.value
        return BatteryStatus(percent=percent, volts=volts, low=lbo_low or percent < 10)


class MockBattery:
    def __init__(self, percent: float = 76.0) -> None:
        self.percent = percent

    def status(self) -> BatteryStatus:
        return BatteryStatus(percent=self.percent, volts=3.6 + self.percent / 400, low=self.percent < 10)
