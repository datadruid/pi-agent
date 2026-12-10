"""Hardware layer. Every device has a real (Pi) and a mock implementation with
the same methods, so the agent runs on a laptop, a Pi 4 bench, or the Zero."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from .audio import Audio
from .battery import Battery, MockBattery
from .haptics import Haptics, MockHaptics, Pattern
from .music import Music


@dataclass
class Devices:
    haptics: Haptics | MockHaptics
    battery: Battery | MockBattery
    audio: Audio
    music: Music | None = None  # Spotify via ncspot, when PI_AGENT_MUSIC=ncspot


def build_devices(kind: str, audio_device: str = "default", piper_voice: str = "", mic_device: str = "") -> Devices:
    audio = Audio(device=audio_device, piper_voice=piper_voice, mock=(kind != "pi"), mic_device=mic_device)
    if kind == "pi":
        # On the bench, parts arrive one at a time: use a mock for any I2C part
        # that isn't wired yet instead of refusing to start.
        try:
            haptics = Haptics()
        except Exception as exc:
            logging.getLogger(__name__).warning("haptic driver not found (%s); using a mock", exc)
            haptics = MockHaptics()
        try:
            battery = Battery()
            battery.status()
        except Exception as exc:
            logging.getLogger(__name__).warning("fuel gauge not found (%s); using a mock", exc)
            battery = MockBattery()
        return Devices(haptics=haptics, battery=battery, audio=audio)
    return Devices(haptics=MockHaptics(), battery=MockBattery(), audio=audio)


__all__ = ["Devices", "build_devices", "Pattern"]
