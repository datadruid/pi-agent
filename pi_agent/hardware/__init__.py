"""Hardware layer. Every device has a real (Pi) and a mock implementation with
the same methods, so the agent runs on a laptop, a Pi 4 bench, or the Zero."""

from __future__ import annotations

from dataclasses import dataclass

from .audio import Audio
from .battery import Battery, MockBattery
from .haptics import Haptics, MockHaptics, Pattern


@dataclass
class Devices:
    haptics: Haptics | MockHaptics
    battery: Battery | MockBattery
    audio: Audio


def build_devices(kind: str, audio_device: str = "default", piper_voice: str = "") -> Devices:
    audio = Audio(device=audio_device, piper_voice=piper_voice, mock=(kind != "pi"))
    if kind == "pi":
        return Devices(haptics=Haptics(), battery=Battery(), audio=audio)
    return Devices(haptics=MockHaptics(), battery=MockBattery(), audio=audio)


__all__ = ["Devices", "build_devices", "Pattern"]
