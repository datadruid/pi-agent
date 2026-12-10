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

import datetime as dt
import json
import logging
import os
import re
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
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


NCSPOT_WEB_CLIENT_ID = "d420a117a32841c2b3474932e49fb54b"  # ncspot's own Web API app (PKCE, no secret)
API = "https://api.spotify.com/v1"
TOKEN_URL = "https://accounts.spotify.com/api/token"
KINDS = ("any", "artist", "album", "track", "playlist")


def default_token_file() -> Path:
    cache = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    return Path(cache) / "ncspot" / "rspotify_token.json"


def _parse_time(text: str) -> dt.datetime:
    text = re.sub(r"(\.\d{6})\d+", r"\1", text.replace("Z", "+00:00"))  # nanoseconds -> micro
    return dt.datetime.fromisoformat(text)


@dataclass
class Item:
    kind: str
    name: str
    uri: str
    by: str = ""

    def describe(self) -> str:
        label = {"artist": "", "album": "the album ", "track": "", "playlist": "the playlist "}[self.kind]
        return f"{label}{self.name}" + (f" by {self.by}" if self.by and self.kind != "playlist" else "")


class SpotifyWeb:
    """Spotify Web API lookups with the sign-in ncspot already holds.

    ncspot keeps the token in ~/.cache/ncspot/rspotify_token.json and refreshes it
    itself; if it has expired we refresh it the same way and write it back, so
    ncspot and the agent keep sharing one sign-in. The token is never logged."""

    def __init__(self, token_file: str | os.PathLike | None = None, timeout: float = 8.0) -> None:
        self.token_file = Path(token_file) if token_file else default_token_file()
        self.timeout = timeout
        self._lock = threading.Lock()

    def available(self) -> bool:
        return self.token_file.exists()

    def _token(self) -> str:
        with self._lock:
            data = json.loads(self.token_file.read_text())
            expires = data.get("expires_at")
            fresh = expires and _parse_time(expires) > dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=60)
            if fresh or not data.get("refresh_token"):
                return data["access_token"]
            body = urllib.parse.urlencode({"grant_type": "refresh_token", "refresh_token": data["refresh_token"],
                                           "client_id": NCSPOT_WEB_CLIENT_ID}).encode()
            req = urllib.request.Request(TOKEN_URL, body, {"Content-Type": "application/x-www-form-urlencoded"})
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                new = json.load(r)
            data["access_token"] = new["access_token"]
            data["refresh_token"] = new.get("refresh_token") or data["refresh_token"]
            secs = int(new.get("expires_in", 3600))
            data["expires_in"] = secs
            data["expires_at"] = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=secs)) \
                .isoformat().replace("+00:00", "Z")
            tmp = self.token_file.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, indent=2))
            os.chmod(tmp, 0o600)
            tmp.replace(self.token_file)
            log.info("refreshed the Spotify token")
            return data["access_token"]

    def get(self, path: str, **params) -> dict:
        url = f"{API}{path}" + (f"?{urllib.parse.urlencode(params)}" if params else "")
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {self._token()}"})
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            return json.load(r)

    def my_playlists(self, limit: int = 50) -> list[Item]:
        items = self.get("/me/playlists", limit=limit).get("items") or []
        return [Item("playlist", p["name"], p["uri"], (p.get("owner") or {}).get("display_name", ""))
                for p in items if p]

    def find(self, query: str, kind: str = "any") -> Item | None:
        """The best match: the person's own playlists first, then Spotify search."""
        q = query.strip()
        if not q:
            return None
        if kind in ("any", "playlist"):
            low = q.lower().removesuffix(" playlist").strip()
            mine = self.my_playlists()
            for p in mine:
                if p.name.lower() == low:
                    return p
            for p in mine:
                if low in p.name.lower():
                    return p
        types = "artist,album,track,playlist" if kind == "any" else kind
        res = self.get("/search", q=q, type=types, limit=5)
        found: dict[str, list[Item]] = {}
        for t in ("artist", "album", "track", "playlist"):
            for x in (res.get(f"{t}s") or {}).get("items") or []:
                if not x:
                    continue
                by = ", ".join(a["name"] for a in x.get("artists") or [])
                if t == "playlist":
                    by = (x.get("owner") or {}).get("display_name", "")
                found.setdefault(t, []).append(Item(t, x["name"], x["uri"], by))
        if kind != "any":
            return (found.get(kind) or [None])[0]
        low = q.lower()
        for t in ("artist", "album", "track", "playlist"):  # an exact name wins, artists first
            for it in found.get(t, []):
                if it.name.lower() == low:
                    return it
        for t in ("track", "artist", "album", "playlist"):  # else Spotify's top hit
            if found.get(t):
                return found[t][0]
        return None


def mpris_open(uri: str, timeout: float = 10.0) -> None:
    """Ask the running ncspot (MPRIS, session D-Bus) to play a Spotify URI."""
    names = subprocess.run(["busctl", "--user", "--list", "--no-pager", "list"], capture_output=True,
                           text=True, timeout=timeout).stdout
    name = next((line.split()[0] for line in names.splitlines()
                 if line.startswith("org.mpris.MediaPlayer2.ncspot")), None)
    if name is None:
        raise RuntimeError("ncspot isn't on the session bus (MPRIS)")
    subprocess.run(["busctl", "--user", "call", name, "/org/mpris/MediaPlayer2",
                    "org.mpris.MediaPlayer2.Player", "OpenUri", "s", uri],
                   check=True, capture_output=True, timeout=timeout)


class Music:
    """What the agent and the UI use: friendly actions plus pause-while-talking."""

    ACTIONS = ("now_playing", "play", "pause", "next", "previous", "louder", "quieter", "shuffle")
    STEP = 10  # volume percent per louder/quieter
    START_WAIT = 6.0  # seconds to see playback start after opening something

    def __init__(self, player: Ncspot | None = None, web: SpotifyWeb | None = None, opener=None) -> None:
        self.player = player or Ncspot()
        self.web = web or SpotifyWeb()
        self._open = opener or mpris_open
        self._held = False
        self._resume = False  # play again when the hold ends
        self._deferred: list = []  # commands, or ("open", uri)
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
                    if isinstance(cmd, tuple):
                        self._open(cmd[1])
                    else:
                        self.player.send(cmd)
                if self._resume and not deferred:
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

    def play(self, query: str, kind: str = "any") -> str:
        """Find something on Spotify by name and start it (after the reply, mid-turn)."""
        if not self.player.available():
            return "The music player isn't running (ncspot)."
        if not self.web.available():
            return "Spotify search isn't signed in on this device."
        item = self.web.find(query, kind if kind in KINDS else "any")
        if item is None:
            return f"Couldn't find {query!r} on Spotify."
        return self.play_uri(item.uri, item.describe())

    def play_uri(self, uri: str, label: str = "") -> str:
        with self._lock:
            if self._held:  # mid-turn: start once the reply has been spoken
                self._deferred = [("open", uri)]
                self._resume = True
                return f"Will play {label or uri} after this reply."
        self._open(uri)
        return self._check_started(label or uri)

    def _check_started(self, label: str, wait: float | None = None) -> str:
        """Spotify sometimes refuses a track's key (librespot "audio key error"); say so."""
        deadline = time.monotonic() + (self.START_WAIT if wait is None else wait)
        while True:
            now = self.now()
            if now.playing:
                return f"Playing {label}."
            if time.monotonic() >= deadline:
                return (f"Found {label}, but Spotify wouldn't start it just now "
                        "(a known Spotify problem with this player). Try again in a little while.")
            time.sleep(0.5)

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
