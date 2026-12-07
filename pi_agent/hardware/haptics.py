"""DRV2605L haptic driver on I2C (address 0x5A)."""

from __future__ import annotations

import enum
import logging
import time

log = logging.getLogger(__name__)

ADDR = 0x5A
REG_MODE = 0x01
REG_LIBRARY = 0x03
REG_WAVESEQ1 = 0x04
REG_GO = 0x0C
REG_FEEDBACK = 0x1A


class Pattern(str, enum.Enum):
    """Named feedback patterns. Values are DRV2605 library effect ids."""

    TICK = "tick"            # listening started
    DOUBLE = "double"        # agent is answering
    BUZZ = "buzz"            # error
    LOW_BATTERY = "low_battery"
    CONFIRM = "confirm"

    @property
    def effects(self) -> list[int]:
        return {
            Pattern.TICK: [1],              # strong click
            Pattern.DOUBLE: [10],           # double click
            Pattern.BUZZ: [47],             # buzz 100%
            Pattern.LOW_BATTERY: [12, 12],  # triple click, twice
            Pattern.CONFIRM: [24],          # sharp tick
        }[self]


class Haptics:
    def __init__(self, bus: int = 1, lra: bool = True) -> None:
        from smbus2 import SMBus  # imported here so mock mode needs no smbus2

        self._bus = SMBus(bus)
        self._bus.write_byte_data(ADDR, REG_MODE, 0x00)  # out of standby, internal trigger
        if lra:
            fb = self._bus.read_byte_data(ADDR, REG_FEEDBACK)
            self._bus.write_byte_data(ADDR, REG_FEEDBACK, fb | 0x80)
            self._bus.write_byte_data(ADDR, REG_LIBRARY, 6)  # LRA library
        else:
            self._bus.write_byte_data(ADDR, REG_LIBRARY, 1)  # ERM library A

    def play(self, pattern: Pattern) -> None:
        effects = pattern.effects[:7]
        for i, effect in enumerate(effects):
            self._bus.write_byte_data(ADDR, REG_WAVESEQ1 + i, effect)
        self._bus.write_byte_data(ADDR, REG_WAVESEQ1 + len(effects), 0)  # end of sequence
        self._bus.write_byte_data(ADDR, REG_GO, 1)
        # Don't block on the motor: GO clears itself when the sequence ends.
        time.sleep(0.01)


class MockHaptics:
    def __init__(self) -> None:
        self.played: list[Pattern] = []

    def play(self, pattern: Pattern) -> None:
        self.played.append(pattern)
        log.info("haptic: %s", pattern.value)
