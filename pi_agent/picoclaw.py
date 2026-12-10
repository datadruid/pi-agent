"""PicoClaw as the device's brain (PI_AGENT_BRAIN=picoclaw).

pi-agent stays the face, ears and voice (screen, touch, speech in and out);
each request goes to PicoClaw (github.com/sipeed/picoclaw), which has web
search, web pages, weather, reminders, memory and skills. One session key is
kept for the device, so the conversation carries on; New chat starts a new one.

This first version runs `picoclaw agent -m ... -s <session>` per turn and reads
the reply from stdout. With --debug, PicoClaw's log is interleaved on stdout;
its "Tool call: name(...)" lines are shown on the Thinking screen as they happen.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import threading
import time
from typing import Any, Callable

log = logging.getLogger(__name__)

VOICE_STYLE = (
    "[Spoken on a small voice device: answer in one to three short plain sentences, "
    "no markdown, lists, emoji, links or code, since it is read aloud.] "
)
ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
LOBSTER = "\U0001f99e"  # PicoClaw prints its reply after this mark
# debug log (zerolog console): `19:01:02 INF agent loop.go:12 > Tool call: web_fetch({...}) ... tool=web_fetch`
LOG_LINE = re.compile(r"^\d\d:\d\d:\d\d [A-Z]{3} ")
TOOL_LINE = re.compile(r"> Tool call: ([A-Za-z0-9_.\-]+)\(")


def clean_reply(stdout: str) -> str:
    """The reply without PicoClaw's banner, colours or lobster mark."""
    text = "\n".join(line for line in ANSI.sub("", stdout).splitlines() if not LOG_LINE.match(line))
    if LOBSTER in text:
        text = text.rsplit(LOBSTER, 1)[1]
    else:  # no mark: drop banner-ish lines (box drawing, version lines) at the top
        lines = text.splitlines()
        while lines and (not lines[0].strip() or re.match(r"^[\s\W_]*$|^\s*picoclaw\b", lines[0], re.I)):
            lines.pop(0)
        text = "\n".join(lines)
    return text.strip()


class PicoClawBrain:
    """Same surface as Agent where the front end needs it: ask(), reset(), tools."""

    def __init__(self, tools: Any, binary: str = "", session_prefix: str = "pi:device",
                 timeout: float = 120.0, voice_style: bool = True) -> None:
        self.tools = tools  # DeviceTools: the front end still uses its devices (audio, haptics)
        self.binary = binary or shutil.which("picoclaw") or os.path.expanduser("~/.local/bin/picoclaw")
        self.session_prefix = session_prefix
        self.timeout = timeout
        self.voice_style = voice_style
        self._n = int(time.time())
        self.session = f"{session_prefix}:{self._n}"
        self.model = "picoclaw"

    def available(self) -> bool:
        return os.path.isfile(self.binary) and os.access(self.binary, os.X_OK)

    def reset(self) -> None:
        self._n += 1
        self.session = f"{self.session_prefix}:{self._n}"
        log.info("picoclaw: new session %s", self.session)

    def ask(self, text: str, on_tool: Callable[[str, dict[str, Any]], None] | None = None) -> str:
        message = (VOICE_STYLE if self.voice_style else "") + text
        cmd = [self.binary, "--no-color", "agent", "-s", self.session, "-m", message]
        if on_tool is not None:
            cmd.insert(3, "--debug")
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                env={**os.environ, "NO_COLOR": "1"})
        seen: list[str] = []
        chunks: list[str] = []
        killed = threading.Event()

        def kill() -> None:
            killed.set()
            proc.kill()

        timer = threading.Timer(self.timeout, kill)
        timer.start()
        try:
            for line in proc.stdout:
                chunks.append(line)
                m = TOOL_LINE.search(ANSI.sub("", line))
                if m and on_tool is not None:
                    seen.append(m.group(1))
                    try:
                        on_tool(m.group(1), {})
                    except Exception:
                        log.exception("tool display failed")
            proc.wait()
        finally:
            timer.cancel()
        if killed.is_set():
            raise TimeoutError("PicoClaw took too long")
        out = "".join(chunks)
        reply = clean_reply(out)
        if proc.returncode != 0 or not reply:
            log.warning("picoclaw exited %s; stdout tail %r", proc.returncode, out[-300:])
            raise RuntimeError("PicoClaw didn't answer")
        log.info("picoclaw tools used: %s", ", ".join(seen) or "none")
        return reply
