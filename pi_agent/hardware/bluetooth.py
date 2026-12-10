"""Bluetooth headphones and speakers, through BlueZ's bluetoothctl.

PipeWire (with its Bluetooth plugin) turns a connected device into a sound
output and makes it the default, so the agent's voice (aplay -D default) and
ncspot (PulseAudio backend) both follow it. The touchscreen's Bluetooth screen
uses this to find, pair and connect devices; nothing needs a keyboard.
"""

from __future__ import annotations

import logging
import re
import shutil
import subprocess
from dataclasses import dataclass

log = logging.getLogger(__name__)
MAC = re.compile(r"^Device ([0-9A-F]{2}(?::[0-9A-F]{2}){5}) (.*)$", re.I)


@dataclass
class BtDevice:
    mac: str
    name: str
    paired: bool = False
    connected: bool = False
    audio: bool = True  # unknown devices count as audio until info says otherwise

    @property
    def state(self) -> str:
        return "connected" if self.connected else ("paired" if self.paired else "new")


class Bluetooth:
    def __init__(self, run=None) -> None:
        self._run = run or self._bluetoothctl

    @staticmethod
    def available() -> bool:
        return shutil.which("bluetoothctl") is not None

    @staticmethod
    def _bluetoothctl(args: list[str], timeout: float = 15.0) -> str:
        out = subprocess.run(["bluetoothctl", *args], capture_output=True, text=True, timeout=timeout + 5)
        return out.stdout + out.stderr

    def power_on(self) -> bool:
        return "succeeded" in self._run(["power", "on"]) or "Powered: yes" in self._run(["show"])

    def scan(self, seconds: int = 8) -> None:
        """Look for devices in pairing mode (blocks for `seconds`)."""
        self._run(["--timeout", str(seconds), "scan", "on"], timeout=seconds)

    def _list(self, *filt: str) -> dict[str, str]:
        found = {}
        for line in self._run(["devices", *filt]).splitlines():
            m = MAC.match(line.strip())
            if m:
                found[m.group(1).upper()] = m.group(2).strip()
        return found

    def info(self, mac: str) -> BtDevice:
        text = self._run(["info", mac])
        name = re.search(r"^\s*(?:Alias|Name): (.+)$", text, re.M)
        icon = re.search(r"^\s*Icon: (.+)$", text, re.M)
        audio = icon is None or icon.group(1).startswith("audio") or "Audio Sink" in text
        return BtDevice(mac, name.group(1).strip() if name else mac, "Paired: yes" in text,
                        "Connected: yes" in text, audio)

    def devices(self) -> list[BtDevice]:
        """Known and nearby devices: connected first, then paired, then new; audio ones only."""
        out = []
        for mac, name in self._list().items():
            d = self.info(mac)
            if not d.audio:
                continue
            if d.name == mac and name and name.replace("-", ":").upper() != mac:
                d.name = name
            if d.name.replace("-", ":").upper() == mac and not d.paired:
                continue  # nameless strangers clutter the list
            out.append(d)
        order = {"connected": 0, "paired": 1, "new": 2}
        return sorted(out, key=lambda d: (order[d.state], d.name.lower()))

    def connect(self, mac: str) -> str:
        """Pair (if needed), trust (so it reconnects at boot) and connect."""
        d = self.info(mac)
        if not d.paired:
            out = self._run(["--agent", "NoInputNoOutput", "pair", mac], timeout=25)
            if "Pairing successful" not in out and "AlreadyExists" not in out:
                log.warning("pairing %s failed: %s", mac, out.strip()[-200:])
                return f"Couldn't pair with {d.name}. Put it in pairing mode and try again."
        self._run(["trust", mac])
        out = self._run(["connect", mac], timeout=20)
        if "Connection successful" in out or self.info(mac).connected:
            return f"Connected to {d.name}."
        log.warning("connecting %s failed: %s", mac, out.strip()[-200:])
        return f"Couldn't connect to {d.name}. Is it switched on and nearby?"

    def disconnect(self, mac: str) -> str:
        self._run(["disconnect", mac])
        return "Disconnected."

    def forget(self, mac: str) -> str:
        self._run(["remove", mac])
        return "Forgotten."
