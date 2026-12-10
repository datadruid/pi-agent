"""Spotify through ncspot, controlled over its IPC socket.

ncspot (github.com/hrkfdn/ncspot) runs in the background as its own service and
plays through ALSA. Its socket takes the same commands as its `:` prompt
(playpause, next, previous, volup, voldown, ...) and answers each change with
a JSON status line: {"mode": {"Playing": {...}}, "playable": {...}}.

While the agent listens or speaks, `hold()` pauses the music and `release()`
brings it back, so the mic doesn't hear it and the voice isn't talked over.
Commands that would start audio during a hold wait for the release.
"""

from __future__ import annotations

import json
import logging
import os
import socket
import threading
import time
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)


def default_socket() -> Path:
    runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    return Path(runtime) / "ncspot" / "ncspot.sock"


@dataclass
class NowPlaying:
    state: str = "stopped"  # playing | paused | stopped | finished
    title: str = ""
    artist: str = ""
    album: str = ""

    @property
    def playing(self) -> bool:
        return self.state == "playing"

    def describe(self) -> str:
        if not self.title:
            return "Nothing is playing."
        what = f"{self.title} by {self.artist}" if self.artist else self.title
        if self.album:
            what += f" (from {self.album})"
        return f"{self.state.capitalize()}: {what}."

    @classmethod
    def parse(cls, line: str) -> "NowPlaying":
        data = json.loads(line)
        mode = data.get("mode")
        state = (next(iter(mode)) if isinstance(mode, dict) else str(mode or "stopped")).lower()
        p = data.get("playable") or {}
        return cls(state=state, title=p.get("title", ""),
                   artist=", ".join(p.get("artists") or []), album=p.get("album", ""))


class Ncspot:
    """A short connection per command: connect, read the current status, send, read the change."""

    def __init__(self, path: str | os.PathLike | None = None, timeout: float = 1.5) -> None:
        self.path = Path(path) if path else default_socket()
        self.timeout = timeout
        self._lock = threading.Lock()

    def available(self) -> bool:
        return self.path.exists()

    def _talk(self, command: str | None) -> NowPlaying:
        with self._lock, socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(self.timeout)
            sock.connect(str(self.path))
            f = sock.makefile("rwb")
            current = NowPlaying.parse(f.readline().decode())  # sent on connect
            if command is None:
                return current
            f.write(command.encode() + b"\n")
            f.flush()
            try:  # status changes are pushed; some commands (volume) push nothing
                sock.settimeout(0.6)
                line = f.readline().decode()
                return NowPlaying.parse(line) if line else current
            except (socket.timeout, OSError, ValueError):
                return current

    def status(self) -> NowPlaying:
        return self._talk(None)

    def send(self, command: str) -> NowPlaying:
        log.info("ncspot: %s", command)
        return self._talk(command)


class Music:
    """What the agent and the UI use: friendly actions plus pause-while-talking."""

    ACTIONS = ("now_playing", "play", "pause", "next", "previous", "louder", "quieter", "shuffle")
    STEP = 10  # volume percent per louder/quieter

    def __init__(self, player: Ncspot | None = None) -> None:
        self.player = player or Ncspot()
        self._held = False
        self._resume = False  # play again when the hold ends
        self._deferred: list[str] = []
        self._lock = threading.Lock()

    def available(self) -> bool:
        return self.player.available()

    def now(self) -> NowPlaying:
        try:
            return self.player.status()
        except OSError:
            return NowPlaying()

    # -- around a turn ----------------------------------------------------------
    def hold(self) -> None:
        """Talk key down: pause the music if it's playing (only the first hold counts)."""
        with self._lock:
            if self._held:
                return
            self._held = True
            self._deferred = []
            try:
                self._resume = self.player.available() and self.player.status().playing
                if self._resume:
                    self.player.send("playpause")
            except OSError as exc:
                log.warning("ncspot unreachable: %s", exc)
                self._resume = False

    def release(self) -> None:
        """The agent finished speaking: carry on as the turn left it."""
        with self._lock:
            if not self._held:
                return
            self._held = False
            deferred, self._deferred = self._deferred, []
            try:
                for cmd in deferred:
                    self.player.send(cmd)
                if self._resume and not any(c in ("next", "previous") for c in deferred):
                    if not self.player.status().playing:
                        self.player.send("playpause")
            except OSError as exc:
                log.warning("ncspot unreachable: %s", exc)

    # -- actions (agent tool and touch controls) ----------------------------------
    def do(self, action: str) -> str:
        if action not in self.ACTIONS:
            raise ValueError(f"unknown music action {action!r}")
        if not self.player.available():
            return "The music player isn't running (ncspot)."
        if action == "now_playing":
            return self.player.status().describe()
        if action in ("louder", "quieter"):
            self.player.send(f"{'volup' if action == 'louder' else 'voldown'} {self.STEP}")
            return f"Music {action}."
        if action == "shuffle":
            self.player.send("shuffle")
            return "Shuffle toggled."
        with self._lock:
            if self._held:  # mid-turn: the change happens once the agent stops talking
                if action == "pause":
                    self._resume = False
                    self._deferred = []
                    return "Music will stay paused."
                if action == "play":
                    self._resume = True
                    return "Music will start after this reply."
                self._deferred.append(action)
                self._resume = True
                return f"Will skip to the {action} track after this reply."
        now = self.player.status()
        if action == "pause":
            if now.playing:
                self.player.send("playpause")
            return "Paused."
        if action == "play":
            if not now.playing:
                now = self.player.send("playpause")
            return now.describe() if now.title else "Nothing queued to play. Pick something in ncspot first."
        return self.player.send(action).describe()

    def toggle(self) -> None:
        self.do("pause" if self.now().playing else "play")


def watch(music: Music, on_change, period: float = 2.0) -> threading.Thread:
    """Poll ncspot and report (title, artist, playing) changes, e.g. to the screen."""
    def run() -> None:
        last = None
        while True:
            now = music.now() if music.available() else NowPlaying()
            key = (now.title, now.artist, now.playing)
            if key != last:
                last = key
                try:
                    on_change(*key)
                except Exception:
                    log.exception("now-playing update failed")
            time.sleep(period)

    th = threading.Thread(target=run, name="music-watch", daemon=True)
    th.start()
    return th
