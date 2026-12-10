"""Tools the agent can call on the device itself."""

from __future__ import annotations

import datetime as dt
import shutil
import subprocess
from typing import Any, Callable

from .hardware import Devices, Pattern


def _schema(properties: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {"type": "object", "properties": properties, "required": required, "additionalProperties": False}


class DeviceTools:
    """Tool definitions for the API, plus the code that runs them."""

    def __init__(self, devices: Devices) -> None:
        self.devices = devices
        self._handlers: dict[str, Callable[[dict[str, Any]], str]] = {
            "get_battery": self._get_battery,
            "vibrate": self._vibrate,
            "get_time": self._get_time,
            "set_volume": self._set_volume,
            "music": self._music,
            "play_music": self._play_music,
        }

    # Keep this list in a fixed order so the prompt cache prefix stays stable.
    @property
    def definitions(self) -> list[dict[str, Any]]:
        defs = self._base_definitions()
        if self.devices.music is not None:
            defs.append({
                "name": "music",
                "description": "Control Spotify music on this device: what's playing, play or resume, pause, "
                               "skip to the next or previous track, louder or quieter music, toggle shuffle. "
                               "Music pauses by itself while the person talks and while you speak.",
                "input_schema": _schema(
                    {"action": {"type": "string", "enum": list(self.devices.music.ACTIONS)}}, ["action"]
                ),
                "strict": True,
            })
            defs.append({
                "name": "play_music",
                "description": "Find music on Spotify by name and start playing it: an artist, album, song, or "
                               "playlist (the person's own playlists are matched first). Use kind 'any' unless "
                               "they said which. Liked Songs can't be started this way yet.",
                "input_schema": _schema({
                    "query": {"type": "string", "description": "What to play, e.g. 'Jungle' or 'Detectorists'"},
                    "kind": {"type": "string", "enum": ["any", "artist", "album", "track", "playlist"]},
                }, ["query", "kind"]),
                "strict": True,
            })
        return defs

    def _base_definitions(self) -> list[dict[str, Any]]:
        return [
            {
                "name": "get_battery",
                "description": "Battery charge percent and voltage of this device.",
                "input_schema": _schema({}, []),
                "strict": True,
            },
            {
                "name": "vibrate",
                "description": "Play a haptic pattern on the device, e.g. to confirm an action silently.",
                "input_schema": _schema(
                    {"pattern": {"type": "string", "enum": [p.value for p in Pattern]}}, ["pattern"]
                ),
                "strict": True,
            },
            {
                "name": "get_time",
                "description": "Current local date and time on the device.",
                "input_schema": _schema({}, []),
                "strict": True,
            },
            {
                "name": "set_volume",
                "description": "Set speaker volume, 0 to 100 percent.",
                "input_schema": _schema(
                    {"percent": {"type": "integer", "minimum": 0, "maximum": 100}}, ["percent"]
                ),
                "strict": True,
            },
        ]

    def run(self, name: str, args: dict[str, Any]) -> tuple[str, bool]:
        """Run a tool. Returns (result text, is_error)."""
        handler = self._handlers.get(name)
        if handler is None:
            return f"Unknown tool: {name}", True
        try:
            return handler(args), False
        except Exception as exc:  # report to the model instead of crashing the loop
            return f"{type(exc).__name__}: {exc}", True

    def _get_battery(self, _: dict[str, Any]) -> str:
        return self.devices.battery.status().describe()

    def _vibrate(self, args: dict[str, Any]) -> str:
        self.devices.haptics.play(Pattern(args["pattern"]))
        return "ok"

    def _get_time(self, _: dict[str, Any]) -> str:
        return dt.datetime.now().astimezone().strftime("%A %d %B %Y, %H:%M %Z")

    def _set_volume(self, args: dict[str, Any]) -> str:
        percent = int(args["percent"])
        if self.devices.audio.mock or not shutil.which("amixer"):
            return f"volume set to {percent}% (simulated)"
        # Softvol control name depends on the overlay; adjust after `amixer scontrols`.
        subprocess.run(["amixer", "-q", "sset", "Master", f"{percent}%"], check=True)
        return f"volume set to {percent}%"

    def _music(self, args: dict[str, Any]) -> str:
        if self.devices.music is None:
            return "Music isn't set up on this device."
        return self.devices.music.do(args["action"])

    def _play_music(self, args: dict[str, Any]) -> str:
        if self.devices.music is None:
            return "Music isn't set up on this device."
        return self.devices.music.play(args["query"], args.get("kind", "any"))
